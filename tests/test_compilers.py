"""Unit tests for clause.compilers."""

from __future__ import annotations

import subprocess
import unittest
from unittest.mock import patch

from clause.compilers import (
    BaseCompiler,
    GccCompiler,
    LlvmCompiler,
    detect_libraries,
    get_compiler,
)


class TestCompilers(unittest.TestCase):
    def test_detect_libraries(self) -> None:
        src = '#include <stdio.h>\n#include <SDL2/SDL.h>\n#include <openssl/sha.h>\n'
        libs = detect_libraries(src)
        self.assertEqual(libs, ["-lSDL2", "-lssl", "-lcrypto"])

    def test_compiler_registry_and_prompts(self) -> None:
        gcc = get_compiler("gcc")
        llvm = get_compiler("llvm")
        self.assertIsInstance(gcc, BaseCompiler)
        self.assertIsInstance(gcc, GccCompiler)
        self.assertIsInstance(llvm, LlvmCompiler)
        self.assertEqual(gcc.source_extension, ".c")
        self.assertEqual(llvm.source_extension, ".ll")
        self.assertIn("C11", gcc.get_prompts().system)
        self.assertIn("LLVM IR", llvm.get_prompts().system)

    def test_gcc_build_command(self) -> None:
        gcc = GccCompiler()
        with patch.object(gcc, "locate_toolchain", return_value="gcc"):
            cmd = gcc.build_command("in.c", "out", '#include <zlib.h>\n', "-O0")
        self.assertEqual(cmd[0], "gcc")
        self.assertIn("-O0", cmd)
        self.assertIn("-lz", cmd)

    def test_llvm_uses_clang_when_available(self) -> None:
        llvm = LlvmCompiler()
        fake_proc = subprocess.CompletedProcess(args=["clang"], returncode=0, stdout="", stderr="")
        with (
            patch("clause.compilers.find_executable", side_effect=lambda name: "/usr/bin/clang" if name == "clang" else None),
            patch.object(llvm, "_run_subprocess", return_value=fake_proc) as run_mock,
        ):
            res = llvm.compile("define i32 @main() { ret i32 0 }", "prog")
        self.assertTrue(res.success)
        called_cmd = run_mock.call_args[0][0]
        self.assertEqual(called_cmd[:3], ["/usr/bin/clang", "-x", "ir"])

    def test_llvm_missing_toolchain_error(self) -> None:
        llvm = LlvmCompiler()
        with patch("clause.compilers.find_executable", return_value=None):
            res = llvm.compile("define i32 @main() { ret i32 0 }", "prog")
        self.assertFalse(res.success)
        self.assertIn("LLVM toolchain not found", res.errors)


if __name__ == "__main__":
    unittest.main()
