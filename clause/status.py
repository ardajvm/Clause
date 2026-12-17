"""Live terminal compilation status with optional sidecar narration."""

from __future__ import annotations

import sys
import threading
import time

from .providers import BaseProvider, ProviderError

_SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"

_ANSI_DIM = "\033[2m"
_ANSI_CYAN = "\033[36m"
_ANSI_YELLOW = "\033[33m"
_ANSI_RESET = "\033[0m"
_ANSI_CLEAR_LINE = "\033[2K\r"
_ANSI_HIDE_CURSOR = "\033[?25l"
_ANSI_SHOW_CURSOR = "\033[?25h"
_ANSI_UP = "\033[A"


def _generate_stages(
    source_text: str,
    provider: BaseProvider,
    cancel_event: threading.Event | None = None,
) -> list[str]:
    """Ask the sidecar model for contextual compilation stage names."""
    prompt = (
        "Output only the stage names, one per line. Nothing else.\n\n"
        "You are narrating the compilation stages of a natural language compiler. "
        "Given this program description, generate exactly 20 short (3-6 word) compilation "
        "stage descriptions that sound technical and relate to what the program does. "
        "No numbering, one per line, no quotes.\n\n"
        f"Program:\n{source_text[:500]}"
    )
    try:
        out = provider.complete_text(prompt, cancel_event=cancel_event)
    except ProviderError:
        return []
    stages = [line.strip() for line in out.strip().splitlines() if line.strip()]
    return stages[:20]


def _generate_commentary(
    stage: str,
    elapsed: int,
    program_summary: str,
    provider: BaseProvider,
    cancel_event: threading.Event | None = None,
) -> str | None:
    """Ask the sidecar model for a brief status remark."""
    prompt = (
        "You're a dry, technical narrator describing a compiler lowering natural language "
        "into machine code. One line only. No quotes. No emoji. Lowercase.\n\n"
        f"Program:\n'{program_summary}'\n\n"
        f"Stage '{stage}' has been running for {elapsed}s.\n"
        "Write ONE short remark (under 70 chars) about what the compiler is doing right now."
    )
    try:
        out = provider.complete_text(prompt, cancel_event=cancel_event)
    except ProviderError:
        return None
    line = out.strip().splitlines()[0].strip() if out.strip() else ""
    return line[:80] or None


class LiveStatus:
    """Animated terminal status display with optional sidecar narration."""

    _FIRST_COMMENT_DELAY = 12.0
    _REPEAT_COMMENT_DELAY = 14.0
    _STAGE_INTERVAL = 22.0
    _COMMENTARY_TICK = 0.5
    _MAX_COMMENTARY_CALLS = 8

    def __init__(
        self,
        source_text: str,
        provider: BaseProvider | None = None,
        narrate: bool = False,
        fallback_stage: str = "generating code",
    ) -> None:
        self._source_text = source_text
        self._provider = provider
        self._narrate = narrate and provider is not None
        self._fallback_stage = fallback_stage
        self._stages: list[str] = []
        self._current_stage = 0
        self._running = False
        self._thread: threading.Thread | None = None
        self._sidecar_thread: threading.Thread | None = None
        self._commentary_thread: threading.Thread | None = None
        self._stage_lock = threading.Lock()
        self._comment: str | None = None
        self._comment_expire = 0.0
        self._comments: list[str] = []
        self._displayed_lines = 0
        self._start_time = 0.0
        self._stop_event = threading.Event()
        self._tty = sys.stderr.isatty()

    def start(self) -> None:
        """Start the animation and optional sidecar narration threads."""
        if not self._tty:
            return
        self._stop_event.clear()
        self._running = True
        self._start_time = time.time()
        sys.stderr.write(_ANSI_HIDE_CURSOR)
        sys.stderr.flush()
        if self._narrate:
            self._sidecar_thread = threading.Thread(target=self._run_sidecar, daemon=True)
            self._sidecar_thread.start()
            self._commentary_thread = threading.Thread(target=self._run_commentary, daemon=True)
            self._commentary_thread.start()
        self._thread = threading.Thread(target=self._animate, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop all threads and restore the terminal cursor."""
        self._running = False
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=2)
        if self._sidecar_thread:
            self._sidecar_thread.join(timeout=3)
        if self._commentary_thread:
            self._commentary_thread.join(timeout=3)
        if self._tty:
            self._clear_block()
            sys.stderr.write(_ANSI_SHOW_CURSOR)
            sys.stderr.flush()

    def _clear_block(self) -> None:
        for _ in range(self._displayed_lines):
            sys.stderr.write(f"{_ANSI_CLEAR_LINE}{_ANSI_UP}")
        sys.stderr.write(_ANSI_CLEAR_LINE)
        sys.stderr.flush()
        self._displayed_lines = 0

    def _run_sidecar(self) -> None:
        assert self._provider is not None
        stages = _generate_stages(self._source_text, self._provider, self._stop_event)
        with self._stage_lock:
            if self._running and not self._stop_event.is_set():
                self._stages = stages

    def _run_commentary(self) -> None:
        assert self._provider is not None
        next_fire = self._start_time + self._FIRST_COMMENT_DELAY
        calls = 0

        while self._running and calls < self._MAX_COMMENTARY_CALLS:
            if self._stop_event.wait(self._COMMENTARY_TICK):
                break
            if not self._running:
                break

            now = time.time()
            if now < next_fire:
                continue

            with self._stage_lock:
                if self._stages:
                    current = self._stages[min(self._current_stage, len(self._stages) - 1)]
                else:
                    current = "initializing"

            elapsed = int(now - self._start_time)
            calls += 1
            comment = _generate_commentary(
                current,
                elapsed,
                self._source_text[:200],
                self._provider,
                self._stop_event,
            )
            if not self._running or self._stop_event.is_set():
                break
            if comment:
                with self._stage_lock:
                    self._comment = comment
                    self._comment_expire = now + 30
                next_fire = time.time() + self._REPEAT_COMMENT_DELAY
            else:
                next_fire = now + self._REPEAT_COMMENT_DELAY

    def _animate(self) -> None:
        frame = 0
        last_stage_time = time.time()
        prev_stage_idx = -1

        while self._running:
            elapsed = time.time() - self._start_time
            spinner = _SPINNER[frame % len(_SPINNER)]

            if time.time() - last_stage_time > self._STAGE_INTERVAL:
                with self._stage_lock:
                    if self._stages:
                        self._current_stage = (self._current_stage + 1) % len(self._stages)
                last_stage_time = time.time()

            with self._stage_lock:
                stage_idx = self._current_stage
                if self._stages:
                    stage = self._stages[stage_idx]
                    stage_text = f"{_ANSI_CYAN}{stage}{_ANSI_RESET}"
                else:
                    stage_text = f"{_ANSI_DIM}{self._fallback_stage}{_ANSI_RESET}"

                new_comment = None
                if (
                    self._comment
                    and time.time() < self._comment_expire
                    and self._comment not in self._comments
                ):
                    new_comment = self._comment

            if stage_idx != prev_stage_idx and prev_stage_idx >= 0:
                self._clear_block()
                with self._stage_lock:
                    self._comments.clear()
                    self._comment = None
            prev_stage_idx = stage_idx

            if new_comment:
                self._clear_block()
                with self._stage_lock:
                    self._comments.append(new_comment)

            if self._displayed_lines > 0:
                sys.stderr.write("\r")
                for _ in range(self._displayed_lines):
                    sys.stderr.write(_ANSI_UP)

            time_str = f"{_ANSI_DIM}{elapsed:.0f}s{_ANSI_RESET}"
            spinner_line = f"  {_ANSI_YELLOW}{spinner}{_ANSI_RESET} {stage_text} {time_str}"
            sys.stderr.write(f"{_ANSI_CLEAR_LINE}{spinner_line}")

            with self._stage_lock:
                comments = list(self._comments)
            for comment_line in comments:
                sys.stderr.write(f"\n{_ANSI_CLEAR_LINE}     {_ANSI_DIM}└ {comment_line}{_ANSI_RESET}")

            self._displayed_lines = len(comments)
            sys.stderr.flush()

            frame += 1
            time.sleep(0.1)
