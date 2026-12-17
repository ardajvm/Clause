"""Integration tests for Clause (real local compilers + opt-in live router)."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest

from clause.compilers import GccCompiler, LlvmCompiler, find_executable


class TestCompilerIntegration(unittest.TestCase):
    @unittest.skipUnless(find_executable("clang") is not None, "clang not installed")
    def test_llvm_compiles_and_runs_real_ir(self) -> None:
        llvm = LlvmCompiler()
        ir = (
            "define i32 @main() {\n"
            "  %prod = mul i32 6, 7\n"
            "  ret i32 %prod\n"
            "}\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            out_bin = os.path.join(tmp, "ir_test.exe" if os.name == "nt" else "ir_test")
            res = llvm.compile(ir, out_bin)
            self.assertTrue(res.success, msg=res.errors)
            proc = subprocess.run([out_bin], check=False)
            self.assertEqual(proc.returncode, 42)

    @unittest.skipUnless(find_executable("gcc") is not None, "gcc not installed")
    def test_gcc_compiles_and_runs_real_c(self) -> None:
        gcc = GccCompiler()
        c_code = "int main(void) { return 42; }\n"
        with tempfile.TemporaryDirectory() as tmp:
            out_bin = os.path.join(tmp, "c_test.exe" if os.name == "nt" else "c_test")
            res = gcc.compile(c_code, out_bin)
            self.assertTrue(res.success, msg=res.errors)
            proc = subprocess.run([out_bin], check=False)
            self.assertEqual(proc.returncode, 42)


if __name__ == "__main__":
    unittest.main()
