"""Unit tests for clause.status."""

from __future__ import annotations

import sys
import threading
import unittest
from unittest.mock import MagicMock, patch

from clause.status import LiveStatus


class TestStatus(unittest.TestCase):
    def test_noop_when_not_tty(self) -> None:
        provider = MagicMock()
        with patch.object(sys.stderr, "isatty", return_value=False):
            status = LiveStatus("hello", provider=provider, narrate=True)
            status.start()
            status.stop()
        provider.complete_text.assert_not_called()

    def test_narrate_runs_and_stops_cleanly_on_tty(self) -> None:
        called = threading.Event()

        def fake_complete(*_args: object, **_kwargs: object) -> str:
            called.set()
            return "parsing syntax\nlowering ir"

        provider = MagicMock()
        provider.complete_text.side_effect = fake_complete
        with patch.object(sys.stderr, "isatty", return_value=True):
            status = LiveStatus("hello", provider=provider, narrate=True)
            status.start()
            self.assertTrue(called.wait(timeout=2.0))
            status.stop()
        self.assertTrue(provider.complete_text.called)


if __name__ == "__main__":
    unittest.main()
