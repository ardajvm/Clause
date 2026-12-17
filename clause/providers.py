"""Direct AI router providers for Clause (Groq & OpenRouter)."""

from __future__ import annotations

import json
import sys
import threading
import time
import urllib.error
import urllib.request
from abc import ABC
from typing import Any


class ProviderError(Exception):
    """Raised when an AI router request fails or returns invalid output."""


def strip_code_fences(content: str) -> str:
    """Remove outer markdown code fences if the model wrapped its output."""
    text = content.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 2 and lines[-1].strip() == "```":
            return "\n".join(lines[1:-1]).strip()
        return "\n".join(lines[1:]).strip()
    return text


class BaseProvider(ABC):
    """Abstract base class for OpenAI-compatible AI router providers."""

    name: str = ""
    base_url: str = ""
    default_model: str = ""
    default_sidecar_model: str = ""

    def __init__(
        self,
        api_key: str | None,
        model: str | None = None,
        sidecar_model: str | None = None,
        timeout: int | None = 120,
        temperature: float = 0.0,
        effort: str | None = None,
    ) -> None:
        self.api_key = api_key
        self.model = model or self.default_model
        self.sidecar_model = sidecar_model or self.default_sidecar_model or self.model
        self.timeout = timeout
        self.temperature = temperature
        self.effort = effort

    @property
    def endpoint(self) -> str:
        """Chat completions endpoint URL."""
        return f"{self.base_url.rstrip('/')}/chat/completions"

    @property
    def models_endpoint(self) -> str:
        """Models listing endpoint URL."""
        return f"{self.base_url.rstrip('/')}/models"

    def build_headers(self) -> dict[str, str]:
        """Return HTTP headers for this provider."""
        if not self.api_key:
            raise ProviderError(
                f"Missing API key for '{self.name}'. Pass --api-key, set an environment "
                f"variable, or run `clause config set routers.{self.name}.api_key <KEY>`."
            )
        return {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
            "User-Agent": "Clause/0.1.0",
        }

    def build_payload(self, messages: list[dict[str, str]], model: str) -> dict[str, Any]:
        """Build the chat completions JSON payload."""
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": self.temperature,
        }
        if self.effort:
            payload["reasoning_effort"] = self.effort
        return payload

    def _extract_content(self, response_data: dict[str, Any]) -> str:
        """Extract assistant message text from a chat completion response."""
        try:
            choices = response_data["choices"]
            content = choices[0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as e:
            raise ProviderError(
                f"Unexpected response structure from '{self.name}': {response_data}"
            ) from e
        if not isinstance(content, str) or not content.strip():
            raise ProviderError(f"Empty response returned by '{self.name}'.")
        return content

    def _http_json(
        self,
        url: str,
        *,
        method: str = "GET",
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Execute an HTTP JSON request with unified error mapping."""
        headers = self.build_headers()
        data = json.dumps(payload).encode("utf-8") if payload is not None else None

        max_rate_retries = 2
        raw_body = ""
        for attempt in range(1 + max_rate_retries):
            req = urllib.request.Request(url, data=data, headers=headers, method=method)
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    raw_body = resp.read().decode("utf-8")
                break
            except urllib.error.HTTPError as e:
                detail = ""
                try:
                    detail = e.read().decode("utf-8", errors="replace").strip()
                except OSError:
                    detail = str(e)
                if e.code in (401, 403):
                    raise ProviderError(
                        f"Authentication failed for '{self.name}' (HTTP {e.code}). Check your API key."
                    ) from e
                if e.code == 429:
                    if attempt < max_rate_retries:
                        retry_after = e.headers.get("Retry-After") if e.headers else None
                        try:
                            wait_s = min(float(retry_after), 10.0) if retry_after else 2.0 * (attempt + 1)
                        except ValueError:
                            wait_s = 2.0 * (attempt + 1)
                        time.sleep(wait_s)
                        continue
                    raise ProviderError(
                        f"Rate limit exceeded on '{self.name}' (HTTP 429). Try again shortly."
                    ) from e
                raise ProviderError(
                    f"Router '{self.name}' returned HTTP {e.code}: {detail}"
                ) from e
            except TimeoutError as e:
                raise ProviderError(
                    f"Request to '{self.name}' timed out ({self.timeout}s limit)."
                ) from e
            except urllib.error.URLError as e:
                raise ProviderError(f"Network error contacting '{self.name}': {e.reason}") from e

        try:
            parsed = json.loads(raw_body)
        except json.JSONDecodeError as e:
            raise ProviderError(f"Invalid JSON from '{self.name}': {e}") from e
        if not isinstance(parsed, dict):
            raise ProviderError(f"Unexpected JSON root from '{self.name}'.")
        return parsed

    def list_models(self) -> list[str]:
        """Query the router's /models endpoint and return sorted model IDs."""
        data = self._http_json(self.models_endpoint, method="GET")
        items = data.get("data")
        if not isinstance(items, list):
            raise ProviderError(f"Unexpected models response from '{self.name}'.")
        return sorted(
            str(item["id"])
            for item in items
            if isinstance(item, dict) and "id" in item
        )

    def request_completion(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        verbose: bool = False,
        strip_fences: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> str:
        """Send a chat completion request to the router endpoint."""
        if cancel_event is not None and cancel_event.is_set():
            raise ProviderError("Request cancelled.")

        target_model = model or self.model
        if not target_model:
            raise ProviderError(f"No model configured for router '{self.name}'.")

        if verbose:
            print(f"  -> {self.name} ({target_model})", file=sys.stderr)

        data = self._http_json(
            self.endpoint,
            method="POST",
            payload=self.build_payload(messages, target_model),
        )

        if cancel_event is not None and cancel_event.is_set():
            raise ProviderError("Request cancelled.")

        text = self._extract_content(data)
        return strip_code_fences(text) if strip_fences else text.strip()

    def generate_code(
        self,
        source_text: str,
        system_prompt: str,
        *,
        verbose: bool = False,
    ) -> str:
        """Generate target code from natural language source."""
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": source_text},
        ]
        return self.request_completion(messages, verbose=verbose, strip_fences=True)

    def repair_code(
        self,
        source: str,
        errors: str,
        system_prompt: str,
        repair_template: str,
        *,
        previous_errors: list[str] | None = None,
        verbose: bool = False,
    ) -> str:
        """Repair generated code using current and prior compiler diagnostics."""
        combined_errors = errors
        if previous_errors:
            history = "\n".join(
                f"- Attempt {idx + 1}: {err.splitlines()[0][:200]}"
                for idx, err in enumerate(previous_errors)
                if err
            )
            if history:
                combined_errors = (
                    f"{errors}\n\nPrevious failed attempts (avoid repeating):\n{history}"
                )

        prompt = repair_template.format(errors=combined_errors, source=source)
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ]
        return self.request_completion(messages, verbose=verbose, strip_fences=True)

    def complete_text(
        self,
        prompt: str,
        *,
        model: str | None = None,
        cancel_event: threading.Event | None = None,
    ) -> str:
        """Request a short plain-text completion (used by live status narration)."""
        messages = [{"role": "user", "content": prompt}]
        return self.request_completion(
            messages,
            model=model or self.sidecar_model,
            strip_fences=False,
            cancel_event=cancel_event,
        )


class GroqProvider(BaseProvider):
    """Groq OpenAI-compatible inference router."""

    name = "groq"
    base_url = "https://api.groq.com/openai/v1"
    default_model = "openai/gpt-oss-120b"
    default_sidecar_model = "openai/gpt-oss-20b"


class OpenRouterProvider(BaseProvider):
    """OpenRouter multi-model inference router."""

    name = "openrouter"
    base_url = "https://openrouter.ai/api/v1"
    default_model = "anthropic/claude-sonnet-4"
    default_sidecar_model = "google/gemini-2.5-flash"

    def build_headers(self) -> dict[str, str]:
        headers = super().build_headers()
        headers["HTTP-Referer"] = "https://github.com/ardajvm/Clause"
        headers["X-Title"] = "Clause"
        return headers


_PROVIDERS: dict[str, type[BaseProvider]] = {
    GroqProvider.name: GroqProvider,
    OpenRouterProvider.name: OpenRouterProvider,
}


def list_providers() -> list[str]:
    """Return available router names."""
    return list(_PROVIDERS.keys())


def get_provider(
    name: str,
    *,
    api_key: str | None,
    model: str | None = None,
    sidecar_model: str | None = None,
    timeout: int | None = 120,
    temperature: float = 0.0,
    effort: str | None = None,
) -> BaseProvider:
    """Instantiate a provider by router name."""
    cls = _PROVIDERS.get(name)
    if cls is None:
        options = ", ".join(_PROVIDERS)
        raise ProviderError(f"Unknown router '{name}'. Options: {options}")
    return cls(
        api_key=api_key,
        model=model,
        sidecar_model=sidecar_model,
        timeout=timeout,
        temperature=temperature,
        effort=effort,
    )
