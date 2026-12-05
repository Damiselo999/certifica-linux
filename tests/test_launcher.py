import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("launcher", ROOT / "lib/certifica_linux.py")
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)


class LauncherTests(unittest.TestCase):
    def test_help_runs_through_sh(self):
        result = subprocess.run(["sh", str(ROOT / "certifica.sh"), "--help"],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--recuperar", result.stdout)

    def test_wrong_java_fails_before_opening_certifica(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            (home / "bin").mkdir()
            java = home / "bin/java"
            java.write_text('#!/bin/sh\necho \'openjdk version "23.0.1"\' >&2\n')
            java.chmod(0o755)
            with self.assertRaisesRegex(RuntimeError, "requiere Java 8"):
                app.verify_java(home)

    def test_diagnostic_does_not_download_or_print_tax_data(self):
        with patch.object(app, "read_url", side_effect=AssertionError("network")), \
                patch("sys.stdout", new_callable=io.StringIO) as output:
            self.assertEqual(app.main(["--diagnostico"]), 0)
        self.assertIn("Sistema:", output.getvalue())
        self.assertNotIn("RFC", output.getvalue())

    def test_requires_graphical_session_before_downloading(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(app, "read_url") as network:
            with self.assertRaisesRegex(RuntimeError, "sesión gráfica"):
                app.main([])
            network.assert_not_called()

    def test_checksum_mismatch_rejects_runtime(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "archive"
            file.write_bytes(b"damaged archive")
            with self.assertRaisesRegex(RuntimeError, "SHA-256"):
                app.check_digest(file, "0" * 64)

    def archive(self, folder, name, link=None):
        file = Path(folder) / "archive.tar.gz"
        with tarfile.open(file, "w:gz") as tar:
            entry = tarfile.TarInfo(name)
            if link:
                entry.type = tarfile.SYMTYPE
                entry.linkname = link
                tar.addfile(entry)
            else:
                entry.size = 2
                tar.addfile(entry, io.BytesIO(b"ok"))
        return file

    def test_archive_path_traversal_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            archive = self.archive(folder, "../outside")
            with self.assertRaisesRegex(RuntimeError, "ruta no segura"):
                app.extract_jre(archive, Path(folder) / "unpacked")
            self.assertFalse((Path(folder) / "outside").exists())

    def test_archive_external_symlink_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            archive = self.archive(folder, "jre/link", "../../outside")
            with self.assertRaisesRegex(RuntimeError, "enlace no seguro"):
                app.extract_jre(archive, Path(folder) / "unpacked")

    def test_archive_regular_file_is_extracted(self):
        with tempfile.TemporaryDirectory() as folder:
            archive = self.archive(folder, "jre/release")
            extracted = app.extract_jre(archive, Path(folder) / "unpacked")
            self.assertEqual((extracted / "release").read_text(), "ok")

    def test_recovery_matches_only_exact_title_and_process(self):
        windows = ("0x02000007 0 123 leon Solicitud de Certificado de Sello Digital (CSD)\n"
                   "0x020001b7 0 123 leon Números aleatorios\n"
                   "0x03000001 0 999 leon Números aleatorios\n"
                   "0x03000002 0 123 leon Números aleatorios — documento\n")
        self.assertEqual(app.matching_dialogs(windows, 123), ["0x020001b7"])

    def test_recovery_cancel_does_not_close_any_window(self):
        windows = subprocess.CompletedProcess([], 0, "0x020001b7 0 123 leon Números aleatorios\n", "")
        with patch.object(app.shutil, "which", return_value="/usr/bin/wmctrl"), \
                patch.dict(os.environ, {"DISPLAY": ":1"}), \
                patch.object(app, "live_session", return_value=123), \
                patch.object(app.subprocess, "run", return_value=windows) as run, \
                patch("builtins.input", return_value="n"):
            app.recover(Path("unused"))
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args[0], ["wmctrl", "-lp"])

    def test_recovery_closes_only_selected_dialog(self):
        windows = subprocess.CompletedProcess([], 0, "0x020001b7 0 123 leon Números aleatorios\n", "")
        with patch.object(app.shutil, "which", return_value="/usr/bin/wmctrl"), \
                patch.dict(os.environ, {"DISPLAY": ":1"}), \
                patch.object(app, "live_session", return_value=123), \
                patch.object(app.subprocess, "run", return_value=windows) as run, \
                patch("builtins.input", return_value="s"):
            app.recover(Path("unused"))
        self.assertEqual(run.call_count, 3)
        self.assertEqual(run.call_args.args[0], ["wmctrl", "-ic", "0x020001b7"])

    def test_stale_pid_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder)
            (state / "session.json").write_text(json.dumps({"pid": 123, "start": "old"}))
            with patch.object(app, "process_start", return_value="new"):
                with self.assertRaisesRegex(RuntimeError, "ya no corresponde"):
                    app.live_session(state)

    def test_unofficial_java_download_is_rejected(self):
        asset = {"binary": {"architecture": "x64", "os": "linux", "image_type": "jre",
                            "jvm_impl": "hotspot", "package": {
                                "checksum": "0" * 64, "link": "https://example.com/java.tar.gz"}}}
        with self.assertRaisesRegex(RuntimeError, "no pertenece a Temurin"):
            app.select_package([asset])


if __name__ == "__main__":
    unittest.main()
