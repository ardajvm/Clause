"""Unit tests for clause.providers."""

from __future__ import annotations

import io
import json
import unittest
import urllib.error
from unittest.mock import patch

from clause.providers import (
    BaseProvider,
    GroqProvider,
    OpenRouterProvider,
    ProviderError,
    get_provider,
    strip_code_fences,
)


class _FakeHTTPResponse:
    def __init__(self, payload: dict) -> None:
        self._data = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._data

    def __enter__(self) -> _FakeHTTPResponse:
        return self

    def __exit__(self, *_args: object) -> None:
        return None


class TestProviders(unittest.TestCase):
    def test_strip_code_fences(self) -> None:
        self.assertEqual(strip_code_fences("```c\nint main(void) { return 0; }\n```"), "int main(void) { return 0; }")
        self.assertEqual(strip_code_fences("```llvm\ndefine i32 @main() { ret i32 0 }\n```"), "define i32 @main() { ret i32 0 }")
        self.assertEqual(strip_code_fences("  int x = 1;  "), "int x = 1;")

    def test_provider_inheritance_and_headers(self) -> None:
        groq = get_provider("groq", api_key="gsk-test")
        orouter = get_provider("openrouter", api_key="or-test")
        self.assertIsInstance(groq, BaseProvider)
        self.assertIsInstance(groq, GroqProvider)
        self.assertIsInstance(orouter, OpenRouterProvider)

        self.assertIn("Authorization", groq.build_headers())
        or_headers = orouter.build_headers()
        self.assertEqual(or_headers["X-Title"], "Clause")

    def test_missing_api_key_raises(self) -> None:
        groq = get_provider("groq", api_key=None)
        with self.assertRaises(ProviderError):
            groq.generate_code("print hello", "system")

    def test_generate_and_repair_via_urlopen(self) -> None:
        groq = get_provider("groq", api_key="gsk-test", model="llama-3.3-70b-versatile")
        captured: list[dict] = []

        def fake_urlopen(req, timeout=None):  # noqa: ANN001
            captured.append(json.loads(req.data.decode("utf-8")))
            return _FakeHTTPResponse(
                {"choices": [{"message": {"content": "```c\nint main(void){return 0;}\n```"}}]}
            )

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            code = groq.generate_code("return 0", "SYS")
            self.assertEqual(code, "int main(void){return 0;}")
            self.assertEqual(captured[0]["model"], "llama-3.3-70b-versatile")

            repaired = groq.repair_code(
                "bad",
                "err2",
                "SYS",
                "Errors: {errors}\n{source}",
                previous_errors=["err1"],
            )
            self.assertEqual(repaired, "int main(void){return 0;}")
            self.assertIn("err2", captured[1]["messages"][1]["content"])
            self.assertIn("err1", captured[1]["messages"][1]["content"])

    def test_list_models_and_effort_payload(self) -> None:
        groq = get_provider("groq", api_key="gsk-test", effort="high", temperature=0.1)
        payload = groq.build_payload([{"role": "user", "content": "hi"}], "m")
        self.assertEqual(payload["reasoning_effort"], "high")
        self.assertEqual(payload["temperature"], 0.1)

        with patch(
            "urllib.request.urlopen",
            return_value=_FakeHTTPResponse({"data": [{"id": "b"}, {"id": "a"}]}),
        ):
            self.assertEqual(groq.list_models(), ["a", "b"])

    def test_http_error_mapping(self) -> None:
        groq = get_provider("groq", api_key="bad-key")
        err = urllib.error.HTTPError(
            url=groq.endpoint,
            code=401,
            msg="Unauthorized",
            hdrs=None,  # type: ignore[arg-type]
            fp=io.BytesIO(b"invalid key"),
        )
        with patch("urllib.request.urlopen", side_effect=err):
            with self.assertRaises(ProviderError) as ctx:
                groq.generate_code("hi", "sys")
            self.assertIn("Authentication failed", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
