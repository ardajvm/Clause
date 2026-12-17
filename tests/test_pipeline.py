"""Unit tests for clause.pipeline."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from clause.compilers import CompileResult
from clause.config import ResolvedConfig
from clause.pipeline import compile_program, emit_program, read_source


class TestPipeline(unittest.TestCase):
    def _make_config(self, compiler: str = "gcc", max_retries: int = 2) -> ResolvedConfig:
        return ResolvedConfig(
            router="groq",
            compiler=compiler,
            model="llama-3.3-70b-versatile",
            sidecar_model="llama-3.1-8b-instant",
            api_key="test-key",
            optimization="-O2",
            max_retries=max_retries,
            timeout=30,
            temperature=0.0,
            effort=None,
            config_path=Path("config.toml"),
            project_config_path=None,
        )

    def test_read_source_validation(self) -> None:
        with self.assertRaises(ValueError):
            read_source(None, None)
        with self.assertRaises(ValueError):
            read_source(None, "   ")
        with self.assertRaises(FileNotFoundError):
            read_source("does_not_exist_12345.txt", None)
        self.assertEqual(read_source(None, "  hello  "), "hello")

    def test_emit_program_passes_compiler_prompt(self) -> None:
        provider = MagicMock()
        provider.generate_code.return_value = "define i32 @main() { ret i32 0 }"
        cfg = self._make_config(compiler="llvm")

        with patch("clause.pipeline.get_provider", return_value=provider):
            out = emit_program(cfg, source_text="return 0")

        self.assertIn("@main", out)
        system_prompt = provider.generate_code.call_args[0][1]
        self.assertIn("LLVM IR", system_prompt)

    def test_compile_program_self_repair_success(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_bin = os.path.join(tmp, "app.exe" if os.name == "nt" else "app")
            provider = MagicMock()
            provider.name = "groq"
            provider.model = "llama-3.3-70b-versatile"
            provider.generate_code.return_value = "broken code"
            provider.repair_code.return_value = "fixed code"

            compiler = MagicMock()
            compiler.name = "gcc"
            compiler.source_extension = ".c"
            compiler.get_prompts.return_value = MagicMock(system="SYS", repair="REP {errors} {source}")

            def fake_compile(_src, path, **_kwargs):  # noqa: ANN001
                if fake_compile.calls == 0:
                    fake_compile.calls += 1
                    return CompileResult(False, None, "syntax error", "")
                with open(path, "wb") as f:
                    f.write(b"MZ")
                return CompileResult(True, path, "", "")

            fake_compile.calls = 0
            compiler.compile.side_effect = fake_compile

            cfg = self._make_config(compiler="gcc", max_retries=2)
            with (
                patch("clause.pipeline.get_provider", return_value=provider),
                patch("clause.pipeline.get_compiler", return_value=compiler),
            ):
                result_path = compile_program(cfg, source_text="hello", output_path=out_bin)

            self.assertEqual(result_path, out_bin)
            provider.repair_code.assert_called_once()

    def test_compile_program_exhausts_retries(self) -> None:
        provider = MagicMock()
        provider.name = "groq"
        provider.model = "m"
        provider.generate_code.return_value = "bad"
        provider.repair_code.return_value = "still bad"

        compiler = MagicMock()
        compiler.name = "gcc"
        compiler.source_extension = ".c"
        compiler.get_prompts.return_value = MagicMock(system="SYS", repair="REP {errors} {source}")
        compiler.compile.return_value = CompileResult(False, None, "fatal error", "")

        cfg = self._make_config(max_retries=1)
        with (
            patch("clause.pipeline.get_provider", return_value=provider),
            patch("clause.pipeline.get_compiler", return_value=compiler),
            self.assertRaises(RuntimeError),
        ):
            compile_program(cfg, source_text="hello", output_path="out_bin")


if __name__ == "__main__":
    unittest.main()
