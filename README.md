# Certifica para Linux

Abre **Certifica del SAT** con un solo `.sh`, usando Java 8 en una carpeta propia.
Incluye una recuperación para el diálogo invisible de **«Números aleatorios»** que
puede dejar bloqueado el paso **«Firmar y Guardar»** en Linux.

Proyecto comunitario; no es un producto oficial del SAT. El lanzador no modifica
Certifica ni el Java del sistema. Certifica y Eclipse Temurin se obtienen de sus
fuentes oficiales y conservan sus respectivas licencias; no se redistribuyen aquí.

## Ejecutar

Necesitas Linux **x86_64 con glibc**, Python **3.8 o posterior**, conexión a internet
para la primera preparación y una sesión gráfica **X11 o XWayland**.

```sh
git clone https://github.com/Damiselo999/certifica-linux.git
cd certifica-linux
sh certifica.sh
```

La primera ejecución descarga un JRE **Eclipse Temurin 8**, comprueba su SHA-256 con
los metadatos de Adoptium y descarga Certifica desde el SAT si no lo encuentra.
Las siguientes ejecuciones reutilizan ambos archivos y pueden funcionar sin red
para las operaciones locales. Los trámites en los portales del SAT requieren red.

Si ya tienes el JAR oficial, puedes indicarlo:

```sh
sh certifica.sh --jar "$HOME/Descargas/Certifica.jar"
```

No hace falta `sudo`, instalar Java globalmente ni cambiar `update-alternatives`.
El lanzador usa Python estándar; no requiere `pip`, Docker ni Wine.

## Si «Firmar y Guardar» se queda gris

1. Durante **Generar claves**, mueve el mouse hasta que Certifica avance al paso
   **Firmar y Guardar**. Permite que termine la generación.
2. Si ese formulario no acepta clics ni escritura, deja Certifica abierto.
3. En otra terminal, dentro del repositorio, ejecuta:

   ```sh
   sh certifica.sh --recuperar
   ```

4. Confirma con `s` únicamente si ya ves **Firmar y Guardar**.

La recuperación requiere `wmctrl`, que puedes instalar con el gestor de paquetes
de tu distribución. Por ejemplo, en Debian/Ubuntu/Kali:

```sh
sudo apt install wmctrl
```

Se comprueba el PID, su instante de inicio y el comando de la sesión lanzada por
este script. Solo se solicita el cierre de su diálogo **Números aleatorios**; no
se envía una señal para terminar Java ni se cierran otros programas. Si hay cero
o varios diálogos candidatos, el script se detiene y no cambia ventanas.

**No uses la recuperación mientras aún estás generando claves.** No automatiza el
movimiento del mouse, no crea entropía artificial y no sustituye la generación
criptográfica de Certifica. En Wayland nativo la recuperación no está disponible;
usa una sesión X11 o comprueba que Java se esté ejecutando mediante XWayland.

## Opciones

```sh
sh certifica.sh --help
sh certifica.sh --diagnostico
sh certifica.sh --preparar
sh certifica.sh --java-home /ruta/a/un/jre8 --jar /ruta/Certifica.jar
sh certifica.sh --carpeta /ruta/a/mis/tramites
```

`--preparar` descarga y verifica sin abrir ventanas. `--diagnostico` muestra solo
requisitos y estado de la sesión, sin leer certificados ni claves privadas.
`--carpeta` establece la carpeta inicial de trabajo, que debe existir. Certifica
puede pedirte elegir otra ubicación al guardar; verifica la ruta en la aplicación.

El lanzador ignora `_JAVA_OPTIONS`, `JAVA_TOOL_OPTIONS`, `JDK_JAVA_OPTIONS` y
`CLASSPATH` heredados para que no interfieran con el Java usado por Certifica.

## Dónde guarda sus archivos

| Contenido | Ubicación por defecto |
| --- | --- |
| Java 8 y JAR | `~/.local/share/certifica-linux/` |
| Carpeta inicial de trámites | `~/.local/share/certifica-linux/tramites/` |
| Estado de la sesión | `~/.local/state/certifica-linux/` |

Respeta `XDG_DATA_HOME` y `XDG_STATE_HOME` cuando contienen rutas absolutas. Crea
sus carpetas con permisos privados. No guarda contraseñas ni sube archivos al SAT,
a GitHub ni a otro servicio. La aplicación oficial puede imprimir datos fiscales
en la terminal; revísalos y ocúltalos antes de compartir capturas o reportes.

Conserva tus `.key`, `.cer`, `.sdg` y contraseñas fuera del repositorio. `.gitignore`
excluye esas extensiones, las descargas y registros para evitar subidas accidentales.
No uses `git add -f` para incluirlos.

Para actualizar Java 8, cierra Certifica, mueve la carpeta `java8` fuera de la ruta
de datos y ejecuta `sh certifica.sh --preparar` de nuevo. Descargará la versión
estable de Temurin 8 disponible en ese momento. Actualiza el JAR desde el SAT
cuando corresponda; puedes seleccionarlo con `--jar`.

## Por qué Java 8

Certifica usa `com.sun.awt.AWTUtilities$Translucency`. Esa API fue
[eliminada en Java 11](https://www.oracle.com/java/technologies/javase/11-relnote-issues.html).
Con Java reciente puede fallar al abrir o al generar claves, incluso si se usa
`--add-opens`. El lanzador comprueba tanto Java 8 como la presencia de esa clase.

## Alcance y pruebas

La solución base (Java 8 y cierre del diálogo) se comprobó manualmente durante un
trámite real en Linux x86_64 con Temurin 8u514: arranque, generación de claves,
recuperación del diálogo y guardado de `.key`/`.sdg`. No se volvió a realizar un
trámite fiscal para probar el script. La descarga y preparación del lanzador se
verifican por separado. Incluye pruebas
sin red para integridad de descargas, extracción, selección de ventanas y
cancelación de la recuperación. Los portales del SAT y la aprobación de solicitudes
no forman parte del lanzador.

ARM, Linux de 32 bits, Alpine/musl y otras distribuciones/sesiones gráficas no se
han validado. La recuperación necesita que la sesión se haya abierto con este
lanzador; no administra instancias abiertas por otros métodos.

```sh
sh -n certifica.sh
python3 -m unittest discover -s tests -v
```

Para reportar un problema, incluye la distribución, tipo de sesión gráfica,
salida de `--diagnostico` y un error sin datos personales. No adjuntes claves,
contraseñas ni certificados fiscales.

## Fuentes oficiales

- [Descarga de Certifica del SAT](https://portalsat.plataforma.sat.gob.mx/certifica/)
- [CertiSAT Web para enviar solicitudes](https://portalsat.plataforma.sat.gob.mx/certisat/)
- [API de Eclipse Adoptium](https://adoptium.net/installation/ci-scripts)

Licencia MIT para el código de este repositorio.
