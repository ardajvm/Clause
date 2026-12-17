"""Unit tests for clause.cli."""

from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, patch

from clause.cli import main


class TestCli(unittest.TestCase):
    def test_config_init_set_show(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = str(Path(tmp) / "config.toml")
            self.assertEqual(main(["config", "--config", cfg, "init"]), 0)
            self.assertEqual(
                main(["config", "--config", cfg, "set", "default_compiler", "llvm"]),
                0,
            )
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["config", "--config", cfg, "show"])
            self.assertEqual(rc, 0)
            self.assertIn('default_compiler = "llvm"', buf.getvalue())

    def test_emit_command(self) -> None:
        buf = io.StringIO()
        with (
            patch("clause.cli.emit_program", return_value="int main(void){return 0;}") as emit_mock,
            redirect_stdout(buf),
        ):
            rc = main(["emit", "-c", "return 0", "-C", "gcc", "-r", "groq"])
        self.assertEqual(rc, 0)
        self.assertIn("int main", buf.getvalue())
        cfg = emit_mock.call_args[0][0]
        self.assertEqual(cfg.compiler, "gcc")
        self.assertEqual(cfg.router, "groq")

    def test_run_forwards_prog_args_after_separator(self) -> None:
        proc = MagicMock(returncode=0)
        with (
            patch("clause.cli.compile_program", return_value="/tmp/program") as compile_mock,
            patch("clause.cli.subprocess.run", return_value=proc) as run_mock,
        ):
            rc = main(["run", "-c", "echo args", "-C", "llvm", "--", "--flag", "val"])
        self.assertEqual(rc, 0)
        self.assertEqual(compile_mock.call_args[0][0].compiler, "llvm")
        self.assertEqual(run_mock.call_args[0][0], ["/tmp/program", "--flag", "val"])

    def test_config_masks_api_key_and_supports_doctor(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = str(Path(tmp) / "config.toml")
            main(["config", "--config", cfg, "init"])
            main(["config", "--config", cfg, "set", "routers.groq.api_key", "gsk_1234567890abcd"])

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["config", "--config", cfg, "show"])
            self.assertEqual(rc, 0)
            self.assertIn("gsk_...abcd", buf.getvalue())
            self.assertNotIn("gsk_1234567890abcd", buf.getvalue())

            doc_buf = io.StringIO()
            with redirect_stdout(doc_buf):
                rc_doc = main(["doctor", "--config", cfg])
            self.assertEqual(rc_doc, 0)
            self.assertIn("Compilers:", doc_buf.getvalue())


if __name__ == "__main__":
    unittest.main()
