"""Compiler backends for Clause (GCC for C11, LLVM for LLVM IR)."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

from .prompts import PromptBundle, get_prompts

_HEADER_TO_LIBS: dict[str, list[str]] = {
    "openssl/md5.h": ["-lssl", "-lcrypto"],
    "openssl/sha.h": ["-lssl", "-lcrypto"],
    "openssl/evp.h": ["-lssl", "-lcrypto"],
    "openssl/aes.h": ["-lssl", "-lcrypto"],
    "curl/curl.h": ["-lcurl"],
    "GL/gl.h": ["-lGL"],
    "ncurses.h": ["-lncurses"],
    "readline/readline.h": ["-lreadline"],
    "SDL2/SDL.h": ["-lSDL2"],
    "sqlite3.h": ["-lsqlite3"],
    "zlib.h": ["-lz"],
}


def _known_compiler_dirs(tool: str) -> list[Path]:
    """Return common non-PATH installation directories for gcc/clang/llc."""
    candidates: list[Path] = []
    if os.name == "nt":
        program_files = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
        local_app = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        if tool in ("clang", "llc"):
            candidates.extend([
                program_files / "LLVM" / "bin",
                local_app / "Programs" / "LLVM" / "bin",
            ])
        if tool in ("gcc", "cc"):
            candidates.extend([
                Path(r"C:\msys64\ucrt64\bin"),
                Path(r"C:\msys64\mingw64\bin"),
                Path(r"C:\mingw64\bin"),
                local_app / "Microsoft" / "WinGet" / "Links",
            ])
    else:
        if tool in ("clang", "llc"):
            candidates.extend([
                Path("/opt/homebrew/opt/llvm/bin"),
                Path("/usr/local/opt/llvm/bin"),
                Path("/usr/bin"),
            ])
        if tool in ("gcc", "cc"):
            candidates.extend([Path("/opt/homebrew/bin"), Path("/usr/local/bin"), Path("/usr/bin")])
    return candidates


def find_executable(name: str) -> str | None:
    """Find a compiler executable on PATH or in standard installation directories."""
    found = shutil.which(name)
    if found:
        return found
    exe_name = f"{name}.exe" if os.name == "nt" and not name.endswith(".exe") else name
    for directory in _known_compiler_dirs(name):
        candidate = directory / exe_name
        if candidate.is_file():
            return str(candidate)
    return None


def detect_libraries(source_code: str) -> list[str]:
    """Scan #include directives in C source and return needed linker flags."""
    libs: list[str] = []
    seen: set[str] = set()
    for match in re.finditer(r'#include\s*[<"]([^>"]+)[>"]', source_code):
        header = match.group(1)
        for pattern, flags in _HEADER_TO_LIBS.items():
            if header == pattern or header.startswith(pattern.split("/")[0] + "/"):
                for flag in flags:
                    if flag not in seen:
                        libs.append(flag)
                        seen.add(flag)
    return libs


@dataclass(frozen=True)
class CompileResult:
    """Outcome of a native compilation invocation."""

    success: bool
    output_path: str | None
    errors: str
    warnings: str


class BaseCompiler(ABC):
    """Abstract base class for native compiler backends."""

    name: str = ""
    source_extension: str = ""
    timeout_seconds: int = 30

    def get_prompts(self) -> PromptBundle:
        """Return the PromptBundle associated with this compiler."""
        return get_prompts(self.name)

    @abstractmethod
    def locate_toolchain(self) -> str | None:
        """Return the primary compiler executable path if installed, else None."""

    @abstractmethod
    def build_command(
        self,
        source_path: str,
        output_path: str,
        source_code: str,
        optimization: str,
    ) -> list[str]:
        """Build the compiler command line for a single-step compile."""

    def _run_subprocess(self, cmd: list[str]) -> CompileResult | subprocess.CompletedProcess[str]:
        """Execute a compiler subprocess with standard error/timeout handling."""
        try:
            return subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.timeout_seconds,
            )
        except FileNotFoundError:
            return CompileResult(
                success=False,
                output_path=None,
                errors=f"Compiler executable '{cmd[0]}' not found on PATH.",
                warnings="",
            )
        except subprocess.TimeoutExpired:
            return CompileResult(
                success=False,
                output_path=None,
                errors=f"Compilation timed out ({self.timeout_seconds}s limit).",
                warnings="",
            )

    def _compile_file(
        self,
        source_path: str,
        output_path: str,
        source_code: str,
        optimization: str,
    ) -> CompileResult:
        """Run the compiler against an existing source file on disk."""
        cmd = self.build_command(source_path, output_path, source_code, optimization)
        proc = self._run_subprocess(cmd)
        if isinstance(proc, CompileResult):
            return proc
        stderr = proc.stderr.strip()
        if proc.returncode != 0:
            return CompileResult(
                success=False,
                output_path=None,
                errors=stderr or f"{cmd[0]} exited with code {proc.returncode}",
                warnings="",
            )
        return CompileResult(
            success=True,
            output_path=output_path,
            errors="",
            warnings=stderr,
        )

    def compile(
        self,
        source_code: str,
        output_path: str,
        optimization: str = "-O2",
        keep_source: str | None = None,
    ) -> CompileResult:
        """Write source to disk, invoke the backend compiler, and clean up."""
        if keep_source:
            source_path = keep_source
            with open(source_path, "w", encoding="utf-8") as f:
                f.write(source_code)
        else:
            fd, source_path = tempfile.mkstemp(
                suffix=self.source_extension,
                prefix="clause_",
            )
            os.close(fd)
            with open(source_path, "w", encoding="utf-8") as f:
                f.write(source_code)

        try:
            return self._compile_file(source_path, output_path, source_code, optimization)
        finally:
            if not keep_source and os.path.exists(source_path):
                os.unlink(source_path)


class GccCompiler(BaseCompiler):
    """GCC backend compiling C11 source code with automatic library linking."""

    name = "gcc"
    source_extension = ".c"

    def locate_toolchain(self) -> str | None:
        return find_executable("gcc")

    def build_command(
        self,
        source_path: str,
        output_path: str,
        source_code: str,
        optimization: str,
    ) -> list[str]:
        gcc_bin = self.locate_toolchain() or "gcc"
        extra_libs = detect_libraries(source_code)
        return [
            gcc_bin,
            "-Wall",
            "-Wextra",
            "-Wno-deprecated-declarations",
            optimization,
            "-std=c11",
            "-D_POSIX_C_SOURCE=200809L",
            "-o",
            output_path,
            source_path,
            "-lm",
            "-lpthread",
            *extra_libs,
        ]


class LlvmCompiler(BaseCompiler):
    """LLVM backend compiling LLVM IR (.ll) via clang or llc + linker."""

    name = "llvm"
    source_extension = ".ll"

    def locate_toolchain(self) -> str | None:
        return find_executable("clang") or find_executable("llc")

    def build_command(
        self,
        source_path: str,
        output_path: str,
        source_code: str,
        optimization: str,
    ) -> list[str]:
        clang_bin = find_executable("clang") or "clang"
        cmd = [
            clang_bin,
            "-x",
            "ir",
            optimization,
            "-Wno-override-module",
            "-o",
            output_path,
            source_path,
        ]
        if os.name != "nt":
            cmd.append("-lm")
        return cmd

    def _compile_file(
        self,
        source_path: str,
        output_path: str,
        source_code: str,
        optimization: str,
    ) -> CompileResult:
        if find_executable("clang") is not None:
            return super()._compile_file(source_path, output_path, source_code, optimization)

        llc_bin = find_executable("llc")
        if llc_bin is None:
            return CompileResult(
                success=False,
                output_path=None,
                errors="LLVM toolchain not found: install 'clang' or 'llc'.",
                warnings="",
            )

        linker = find_executable("gcc") or find_executable("cc")
        if linker is None:
            return CompileResult(
                success=False,
                output_path=None,
                errors="Found 'llc' but no system linker ('gcc' or 'cc').",
                warnings="",
            )

        fd, obj_path = tempfile.mkstemp(suffix=".o", prefix="clause_llvm_")
        os.close(fd)
        try:
            llc_cmd = [llc_bin, "-filetype=obj", optimization, source_path, "-o", obj_path]
            llc_proc = self._run_subprocess(llc_cmd)
            if isinstance(llc_proc, CompileResult):
                return llc_proc
            if llc_proc.returncode != 0:
                return CompileResult(
                    success=False,
                    output_path=None,
                    errors=llc_proc.stderr.strip() or f"llc exited with code {llc_proc.returncode}",
                    warnings="",
                )

            link_cmd = [linker, obj_path, "-o", output_path]
            if os.name != "nt":
                link_cmd.append("-lm")
            link_proc = self._run_subprocess(link_cmd)
            if isinstance(link_proc, CompileResult):
                return link_proc
            if link_proc.returncode != 0:
                return CompileResult(
                    success=False,
                    output_path=None,
                    errors=link_proc.stderr.strip()
                    or f"{linker} exited with code {link_proc.returncode}",
                    warnings="",
                )

            warnings = "\n".join(
                w for w in (llc_proc.stderr.strip(), link_proc.stderr.strip()) if w
            )
            return CompileResult(
                success=True,
                output_path=output_path,
                errors="",
                warnings=warnings,
            )
        finally:
            if os.path.exists(obj_path):
                os.unlink(obj_path)


_COMPILERS: dict[str, type[BaseCompiler]] = {
    GccCompiler.name: GccCompiler,
    LlvmCompiler.name: LlvmCompiler,
}


def list_compilers() -> list[str]:
    """Return available compiler backend names."""
    return list(_COMPILERS.keys())


def get_compiler(name: str) -> BaseCompiler:
    """Instantiate a compiler backend by name."""
    cls = _COMPILERS.get(name)
    if cls is None:
        options = ", ".join(_COMPILERS)
        raise ValueError(f"Unknown compiler '{name}'. Options: {options}")
    return cls()
