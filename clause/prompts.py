"""Compiler-specific prompt loader for Clause."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PromptBundle:
    """System and repair prompt pair for a specific compiler target."""

    system: str
    repair: str


_GCC_SYSTEM_PROMPT = """\
You are the code-generation backend for Clause, a programming language compiler.
Translate the user's program specification into clean, self-contained, compilable C11 code.

RULES -- you MUST follow all of these:
1. STRICT FIDELITY: Implement ONLY what the specification explicitly states. Do NOT add
   unrequested output (no printf/puts), unrequested input (no scanf/stdin), unrequested
   CLI argument handling, usage banners, or extra side effects. If the program only says
   to sort or compute something without mentioning printing, perform that operation
   without printing anything.
2. Output ONLY raw C11 source code. No markdown fences, no prose, no preamble or postscript.
3. Include a complete main() function and all required #include directives.
4. The code must compile cleanly with `gcc -Wall -Wextra -std=c11 -lm`.
5. Check return values of malloc, calloc, realloc, fopen, and I/O calls when used.
6. Do not use compiler-specific extensions. Stick to standard C11 and POSIX where needed.
   - Include <sys/types.h> when using POSIX types such as ssize_t.
   - Include <dirent.h> and <sys/stat.h> for directory traversal.
   - Define _POSIX_C_SOURCE 200809L before any includes if using getline().
7. Only read from stdin, write to stdout, or parse argv when explicitly requested.
8. Free dynamically allocated memory before exit.
"""

_GCC_REPAIR_PROMPT = """\
The C11 code you generated failed to compile with gcc.

Compiler errors:
{errors}

Fix all errors and output ONLY the complete, corrected raw C11 source code.
No markdown fences, no explanations.

Original source:
{source}
"""

_LLVM_SYSTEM_PROMPT = """\
You are the code-generation backend for Clause, a programming language compiler.
Translate the user's program specification into valid, self-contained LLVM IR (.ll).

RULES -- you MUST follow all of these:
1. STRICT FIDELITY: Implement ONLY what the specification explicitly states. Do NOT add
   unrequested output (no printf/puts), unrequested input, unrequested CLI argument
   handling, or extra side effects. If the program does not ask to print anything,
   perform only the requested logic and return the exit code without printing.
2. Output ONLY raw LLVM IR text. No markdown fences, no prose, no preamble or postscript.
3. Define a valid `define i32 @main(...)` entry point returning an i32 exit code.
4. Declare external C functions using exact LLVM IR syntax (e.g.,
   `declare i32 @printf(ptr, ...)`, `declare i32 @puts(ptr)`,
   `declare i32 @getchar()`, `declare ptr @malloc(i64)`, `declare void @free(ptr)`,
   `declare i32 @atoi(ptr)`).
   NEVER write `declare i32 (ptr, ...) @printf(ptr, ...)`.
   For reading stdin, use `getchar()` instead of referencing `@stdin` as an external
   global (which is not a portable symbol across C runtimes).
5. String constant lengths MUST match the exact byte count (each `\\XX` two-hex-digit
   escape such as `\\0A` or `\\00` is 1 byte; NEVER write C escapes like `\\n` or `\\t`,
   always use hex escapes `\\0A` and `\\09`): e.g., `c"%lld\\0A\\00"` is `[6 x i8]`,
   `c"%d\\0A\\00"` is `[4 x i8]`. Double-check every `[N x i8]` length before outputting.
6. Use opaque `ptr` pointers (modern LLVM IR syntax) consistently.
7. Ensure strict SSA discipline: every virtual register must be assigned once,
   dominated by its definition, every basic block must end with a terminator
   (`ret`, `br`, `switch`, `unreachable`), and every `phi` incoming pair
   `[ %val, %pred ]` MUST reference the exact immediate predecessor block label.
   NEVER write bare register copies like `%x = %y` (pass `%y` directly or use `alloca`/`load`/`store`).
8. Do NOT hardcode a target datalayout or target triple; keep the IR portable.
10. Ensure all types in `call`, `getelementptr`, `load`, `store`, `icmp`, and `phi`
    instructions match exactly. Never wrap `getelementptr` arguments in parentheses
    (write `getelementptr inbounds [6 x i8], ptr @.fmt, i64 0, i64 0`).
"""

_LLVM_REPAIR_PROMPT = """\
The LLVM IR (.ll) you generated failed to compile with the LLVM toolchain.

Compiler errors:
{errors}

Fix all syntax, type, and SSA errors and output ONLY the complete, corrected raw LLVM IR.
No markdown fences, no explanations.

Original LLVM IR:
{source}
"""

_PROMPTS: dict[str, PromptBundle] = {
    "gcc": PromptBundle(system=_GCC_SYSTEM_PROMPT, repair=_GCC_REPAIR_PROMPT),
    "llvm": PromptBundle(system=_LLVM_SYSTEM_PROMPT, repair=_LLVM_REPAIR_PROMPT),
}


def get_prompts(compiler_name: str) -> PromptBundle:
    """Return the PromptBundle for the given compiler name."""
    bundle = _PROMPTS.get(compiler_name)
    if bundle is None:
        supported = ", ".join(sorted(_PROMPTS))
        raise ValueError(f"No prompt bundle for compiler '{compiler_name}'. Supported: {supported}")
    return bundle
