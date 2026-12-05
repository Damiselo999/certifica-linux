#!/usr/bin/env python3
"""Lanzador comunitario de Certifica. Solo usa la biblioteca estándar de Python."""

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import unicodedata
from urllib.parse import urlparse
from urllib.request import Request, urlopen
import zipfile

ROOT = Path(__file__).resolve().parent.parent
SAT_URL = "https://portalsat.plataforma.sat.gob.mx/certifica/imagenes/64/Certifica.jar"
API_URL = ("https://api.adoptium.net/v3/assets/latest/8/hotspot"
           "?architecture=x64&image_type=jre&os=linux&vendor=eclipse")


def private_dir(path):
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.chmod(0o700)
    return path


def paths():
    home = Path.home()
    data = Path(os.environ.get("XDG_DATA_HOME") or home / ".local/share")
    state = Path(os.environ.get("XDG_STATE_HOME") or home / ".local/state")
    if not data.is_absolute() or not state.is_absolute():
        raise RuntimeError("XDG_DATA_HOME y XDG_STATE_HOME deben ser rutas absolutas.")
    return data / "certifica-linux", state / "certifica-linux"


def read_url(url, target=None, limit=200 * 1024 * 1024):
    if urlparse(url).scheme != "https":
        raise RuntimeError("Se rechazó una descarga sin HTTPS.")
    request = Request(url, headers={"User-Agent": "certifica-linux/1.0"})
    with urlopen(request, timeout=45) as response:
        if urlparse(response.geturl()).scheme != "https":
            raise RuntimeError("La descarga redirigió a una conexión sin HTTPS.")
        total = 0
        chunks = []
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > limit:
                raise RuntimeError("La descarga supera el tamaño permitido.")
            if target is None:
                chunks.append(chunk)
            else:
                target.write(chunk)
        return b"".join(chunks) if target is None else None


def select_package(assets):
    for asset in assets:
        binary = asset.get("binary", {})
        if (binary.get("architecture") == "x64" and binary.get("os") == "linux"
                and binary.get("image_type") == "jre"
                and binary.get("jvm_impl") == "hotspot"):
            package = binary["package"]
            if not re.fullmatch(r"[0-9a-fA-F]{64}", package["checksum"]):
                raise RuntimeError("Adoptium no devolvió una suma SHA-256 válida.")
            url = urlparse(package["link"])
            if (url.scheme != "https" or url.netloc != "github.com"
                    or not url.path.startswith("/adoptium/temurin8-binaries/releases/download/")):
                raise RuntimeError("La descarga de Java no pertenece a Temurin 8.")
            return package
    raise RuntimeError("No se encontró un JRE Temurin 8 para Linux x86_64.")


def check_digest(archive, expected):
    digest = hashlib.sha256()
    with archive.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != expected.lower():
        raise RuntimeError("La verificación SHA-256 de Java falló. No se ejecutará.")


def extract_jre(archive, destination):
    # Rechaza rutas absolutas, escapes, dispositivos y enlaces fuera del JRE.
    with tarfile.open(archive, "r:gz") as tar:
        members = tar.getmembers()
        if not members or sum(m.size for m in members) > 600 * 1024 * 1024:
            raise RuntimeError("El archivo de Java está vacío o es demasiado grande.")
        base = destination.resolve()
        roots = set()
        for member in members:
            parts = Path(member.name).parts
            if not parts or Path(member.name).is_absolute() or ".." in parts:
                raise RuntimeError("El archivo de Java contiene una ruta no segura.")
            roots.add(parts[0])
            if not (member.isdir() or member.isfile() or member.issym() or member.islnk()):
                raise RuntimeError("El archivo de Java contiene un tipo de archivo no permitido.")
            if member.mode & 0o6000:
                raise RuntimeError("El archivo de Java contiene permisos no permitidos.")
            if member.issym() or member.islnk():
                link = Path(member.linkname)
                parent = Path(member.name).parent if member.issym() else Path()
                resolved = (base / parent / link).resolve()
                if link.is_absolute() or base not in resolved.parents:
                    raise RuntimeError("El archivo de Java contiene un enlace no seguro.")
        if len(roots) != 1:
            raise RuntimeError("El archivo de Java debe tener una sola carpeta raíz.")
        # Segunda revisión tras resolver enlaces ya extraídos, antes de cada entrada.
        for member in members:
            resolved = (base / member.name).resolve()
            if base not in resolved.parents:
                raise RuntimeError("La extracción de Java saldría de su carpeta.")
            if hasattr(tarfile, "data_filter"):
                tar.extract(member, path=destination, filter="data")
            else:
                tar.extract(member, path=destination, set_attrs=True)
        return destination / roots.pop()


def verify_java(home):
    java = home / "bin/java"
    if not java.is_file():
        raise RuntimeError("No se encontró bin/java en la carpeta indicada.")
    version = subprocess.run([str(java), "-version"], capture_output=True, text=True,
                             timeout=15, check=True)
    if not re.search(r'version "1\.8\.', version.stderr + version.stdout):
        raise RuntimeError("Certifica requiere Java 8; la carpeta indicada tiene otra versión.")
    with zipfile.ZipFile(home / "lib/rt.jar") as jar:
        if "com/sun/awt/AWTUtilities$Translucency.class" not in jar.namelist():
            raise RuntimeError("Este Java 8 no incluye AWTUtilities, que Certifica necesita.")
    return java.resolve()


def install_java(data):
    home = data / "java8"
    if home.exists():
        return verify_java(home)
    print("Consultando Eclipse Adoptium para descargar Java 8…", flush=True)
    package = select_package(json.loads(read_url(API_URL, limit=2 * 1024 * 1024)))
    with tempfile.TemporaryDirectory(prefix="java8-", dir=data) as temp:
        temp = Path(temp)
        archive = temp / "java.tar.gz"
        with archive.open("wb") as target:
            read_url(package["link"], target)
        check_digest(archive, package["checksum"])
        extracted = extract_jre(archive, temp / "unpacked")
        verify_java(extracted)
        extracted.rename(home)
    print("Java 8 preparado y verificado con SHA-256.", flush=True)
    return verify_java(home)


def validate_jar(path):
    with zipfile.ZipFile(path) as jar:
        if "mx/sat/gob/SolcediV2.class" not in jar.namelist():
            raise RuntimeError("El JAR no contiene la aplicación Certifica esperada.")
    return path.resolve()


def find_jar(explicit, data):
    if explicit:
        return validate_jar(Path(explicit).expanduser())
    candidates = [ROOT / "Certifica.jar", data / "Certifica.jar",
                  Path.home() / "Descargas/Certifica.jar",
                  Path.home() / "Downloads/Certifica.jar"]
    if shutil.which("xdg-user-dir"):
        result = subprocess.run(["xdg-user-dir", "DOWNLOAD"], capture_output=True,
                                text=True, timeout=5)
        if result.returncode == 0 and result.stdout.strip():
            candidates.append(Path(result.stdout.strip()) / "Certifica.jar")
    for candidate in candidates:
        if candidate.is_file():
            return validate_jar(candidate)
    print("Descargando Certifica de la página oficial del SAT…", flush=True)
    with tempfile.TemporaryDirectory(prefix="sat-", dir=data) as temp:
        candidate = Path(temp) / "Certifica.jar"
        with candidate.open("wb") as target:
            read_url(SAT_URL, target, limit=50 * 1024 * 1024)
        validate_jar(candidate)
        candidate.rename(data / "Certifica.jar")
    return (data / "Certifica.jar").resolve()


def process_start(pid):
    # Campo 22; el nombre entre paréntesis puede contener espacios.
    text = Path("/proc/{}/stat".format(pid)).read_text()
    return text.rsplit(")", 1)[1].split()[19]


def live_session(state):
    info = json.loads((state / "session.json").read_text())
    pid = int(info["pid"])
    if pid <= 1 or process_start(pid) != info["start"]:
        raise RuntimeError("La sesión guardada ya no corresponde al proceso abierto.")
    args = Path("/proc/{}/cmdline".format(pid)).read_bytes().split(b"\0")
    expected = [os.fsencode(info["java"]), b"-jar", os.fsencode(info["jar"])]
    if args[:3] != expected:
        raise RuntimeError("El proceso no coincide con la sesión de Certifica.")
    return pid


def matching_dialogs(output, pid):
    matches = []
    for line in output.splitlines():
        fields = line.split(None, 4)  # wmctrl -lp: id, escritorio, PID, host, título
        if len(fields) != 5 or not fields[2].isdigit() or int(fields[2]) != pid:
            continue
        title = "".join(c for c in unicodedata.normalize("NFD", fields[4].casefold())
                        if unicodedata.category(c) != "Mn").strip()
        if title == "numeros aleatorios" and re.fullmatch(r"0x[0-9a-fA-F]+", fields[0]):
            matches.append(fields[0])
    return matches


def recover(state):
    if not shutil.which("wmctrl") or not os.environ.get("DISPLAY"):
        raise RuntimeError("La recuperación requiere wmctrl y una sesión X11/XWayland (DISPLAY).")
    pid = live_session(state)
    windows = subprocess.run(["wmctrl", "-lp"], capture_output=True, text=True,
                             timeout=5, check=True)
    matches = matching_dialogs(windows.stdout, pid)
    if len(matches) != 1:
        raise RuntimeError("No hay un único diálogo «Números aleatorios» de esta sesión.")
    print("Úsalo SOLO si ya terminó Generar claves y ves Firmar y Guardar bloqueado.")
    if input("¿Ya llegaste a Firmar y Guardar? [s/N] ").strip().casefold() not in ("s", "si", "sí"):
        print("No se cambió ninguna ventana.")
        return
    if live_session(state) != pid:
        raise RuntimeError("La sesión cambió durante la recuperación.")
    # Revalida título, PID e ID tras la confirmación; no cierra la ventana principal.
    windows = subprocess.run(["wmctrl", "-lp"], capture_output=True, text=True,
                             timeout=5, check=True)
    if matching_dialogs(windows.stdout, pid) != matches:
        raise RuntimeError("Las ventanas cambiaron. Ejecuta la recuperación de nuevo.")
    subprocess.run(["wmctrl", "-ic", matches[0]], timeout=5, check=True)
    print("Se solicitó cerrar el diálogo de números aleatorios. Vuelve a Certifica.")


def diagnose(data, state):
    print("Sistema: {} / {}".format(platform.system(), platform.machine()))
    print("Sesión gráfica: {}".format(os.environ.get("XDG_SESSION_TYPE", "desconocida")))
    print("DISPLAY: {}".format("disponible" if os.environ.get("DISPLAY") else "ausente"))
    print("wmctrl: {}".format("disponible" if shutil.which("wmctrl") else "ausente"))
    print("Java 8 propio: {}".format("preparado" if (data / "java8/bin/java").is_file() else "pendiente"))
    try:
        live_session(state)
        print("Sesión de Certifica: en ejecución")
    except (OSError, ValueError, KeyError, RuntimeError):
        print("Sesión de Certifica: sin sesión activa del lanzador")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Abre Certifica del SAT con Java 8 aislado.")
    parser.add_argument("--jar", metavar="ARCHIVO", help="Certifica.jar oficial ya descargado")
    parser.add_argument("--java-home", metavar="CARPETA", help="usar un Java 8 existente")
    parser.add_argument("--carpeta", metavar="CARPETA", help="carpeta inicial para los trámites")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--preparar", action="store_true", help="descargar/verificar sin abrir ventanas")
    modes.add_argument("--recuperar", action="store_true", help="desbloquear Firmar y Guardar en X11")
    modes.add_argument("--diagnostico", action="store_true", help="revisar requisitos sin datos fiscales")
    args = parser.parse_args(argv)
    if platform.system() != "Linux":
        raise RuntimeError("Este lanzador está diseñado para Linux.")
    data, state = paths()
    if args.diagnostico:
        diagnose(data, state)
        return 0
    if args.recuperar:
        recover(state)
        return 0
    if platform.machine().lower() not in ("x86_64", "amd64"):
        raise RuntimeError("Esta versión admite Linux x86_64. ARM y 32 bits no están probados.")
    if not args.preparar and not os.environ.get("DISPLAY"):
        raise RuntimeError("Abre una sesión gráfica X11/XWayland antes de ejecutar Certifica.")
    private_dir(data)
    private_dir(state)
    with (state / "session.lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("Ya hay una sesión del lanzador. Usa --recuperar si está bloqueada.")
        java = verify_java(Path(args.java_home).expanduser().resolve()) if args.java_home else install_java(data)
        jar = find_jar(args.jar, data)
        if args.preparar:
            print("Listo. Ejecuta ./certifica.sh para abrir Certifica.")
            return 0
        folder = Path(args.carpeta).expanduser().resolve() if args.carpeta else private_dir(data / "tramites")
        if not folder.is_dir():
            raise RuntimeError("La carpeta de trámites no existe.")
        env = os.environ.copy()
        # Evita opciones heredadas que cambien Java, carguen agentes o rompan Swing.
        for key in ("_JAVA_OPTIONS", "JAVA_TOOL_OPTIONS", "JDK_JAVA_OPTIONS", "CLASSPATH"):
            env.pop(key, None)
        print("Abriendo Certifica con Java 8. Déjalo abierto mientras haces el trámite.", flush=True)
        print("Si Firmar y Guardar queda bloqueado: ./certifica.sh --recuperar", flush=True)
        with subprocess.Popen([str(java), "-jar", str(jar)], cwd=folder, env=env) as child:
            session = state / "session.json"
            try:
                info = {"pid": child.pid, "start": process_start(child.pid),
                        "java": str(java), "jar": str(jar)}
                session.write_text(json.dumps(info))
                session.chmod(0o600)
                try:
                    return child.wait()
                except KeyboardInterrupt:
                    if child.poll() is None:
                        child.send_signal(signal.SIGINT)
                    return child.wait()
            finally:
                session.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError,
            zipfile.BadZipFile, tarfile.TarError) as error:
        print("Error: {}".format(error), file=sys.stderr)
        print("Consulta README.md o ejecuta ./certifica.sh --diagnostico.", file=sys.stderr)
        sys.exit(1)
