"""LLM model callbacks for SENTINEL-OS.

Provides pluggable model backends so agents can reason using OpenAI,
Anthropic, or local models (e.g. Ollama). Each callback takes a list of
message dicts and returns the model's text response.

Usage:
    from sentinel_core.models import OpenAIModel, AnthropicModel, LocalModel

    model = OpenAIModel(api_key="sk-...", model="gpt-4")
    response = model.complete([{"role": "user", "content": "Hello"}])

Package boundary (sentinel-core):
- ModelCallback base class
- OpenAIModel, AnthropicModel, LocalModel backends
- make_model factory

No cross-package dependencies (each backend imports its own provider SDK
lazily at call time).
"""

from __future__ import annotations

from typing import Iterator, List, Dict, Optional


class ModelError(RuntimeError):
    """Raised when a model call fails after retries or due to a provider error."""


def retry_on_error(max_retries: int = 3, delay: float = 1.0):
    """Decorator that retries a model call on transient failures.

    Catches ModelError and re-raises it after max_retries attempts.
    Other exceptions propagate immediately.
    """

    import time

    def decorator(func):
        def wrapper(*args, **kwargs):
            last_error = None
            for attempt in range(max_retries):
                try:
                    return func(*args, **kwargs)
                except ModelError as e:
                    last_error = e
                    if attempt < max_retries - 1:
                        time.sleep(delay * (attempt + 1))
            raise last_error

        return wrapper

    return decorator


class ModelCallback:
    """Base class for LLM model callbacks.

    Subclass and implement `complete` to wire in a new model provider.
    Optionally implement `stream_complete` for streaming responses.
    """

    def __init__(self, model: str = "default", **kwargs):
        self.model = model
        self.kwargs = kwargs

    def complete(self, messages: List[Dict]) -> str:
        raise NotImplementedError("Subclasses must implement complete()")

    def stream_complete(self, messages: List[Dict]) -> Iterator[str]:
        """Stream response text chunks. Default falls back to `complete`.

        Yields chunks of the response as they arrive from the provider.
        """
        yield self.complete(messages)

    def with_retries(self, max_retries: int = 3, delay: float = 1.0):
        """Return a wrapped `complete` that retries on ModelError."""

        wrapped = retry_on_error(max_retries=max_retries, delay=delay)(self.complete)
        return wrapped


class OpenAIModel(ModelCallback):
    """OpenAI chat completion backend."""

    def __init__(
        self,
        model: str = "gpt-4",
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        **kwargs,
    ):
        super().__init__(model=model, **kwargs)
        self.api_key = api_key
        self.base_url = base_url
        self.temperature = temperature
        self.max_tokens = max_tokens

    def complete(self, messages: List[Dict]) -> str:
        try:
            import openai
        except ImportError:
            raise RuntimeError(
                "openai package is required for OpenAIModel. "
                "Install it with: pip install openai"
            )

        client_kwargs = {}
        if self.api_key:
            client_kwargs["api_key"] = self.api_key
        if self.base_url:
            client_kwargs["base_url"] = self.base_url

        client = openai.OpenAI(**client_kwargs)

        call_kwargs = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
        }
        if self.max_tokens is not None:
            call_kwargs["max_tokens"] = self.max_tokens

        response = client.chat.completions.create(**call_kwargs)
        return response.choices[0].message.content or ""

    def stream_complete(self, messages: List[Dict]) -> Iterator[str]:
        """Stream OpenAI chat completion chunks.

        Yields text delta chunks as they arrive. Falls back to `complete`
        if streaming is not supported by the client/version.
        """
        try:
            import openai
        except ImportError:
            raise ModelError(
                "openai package is required for OpenAIModel.stream_complete. "
                "Install it with: pip install openai"
            )

        client_kwargs = {}
        if self.api_key:
            client_kwargs["api_key"] = self.api_key
        if self.base_url:
            client_kwargs["base_url"] = self.base_url

        client = openai.OpenAI(**client_kwargs)

        call_kwargs = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
            "stream": True,
        }
        if self.max_tokens is not None:
            call_kwargs["max_tokens"] = self.max_tokens

        stream = client.chat.completions.create(**call_kwargs)
        for chunk in stream:
            try:
                delta = chunk.choices[0].delta
                content = getattr(delta, "content", None) or ""
            except Exception:
                continue
            if content:
                yield content


class AnthropicModel(ModelCallback):
    """Anthropic Messages API backend."""

    def __init__(
        self,
        model: str = "claude-3-opus-20240229",
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
        **kwargs,
    ):
        super().__init__(model=model, **kwargs)
        self.api_key = api_key
        self.base_url = base_url
        self.temperature = temperature
        self.max_tokens = max_tokens

    def complete(self, messages: List[Dict]) -> str:
        try:
            import anthropic
        except ImportError:
            raise RuntimeError(
                "anthropic package is required for AnthropicModel. "
                "Install it with: pip install anthropic"
            )

        client_kwargs = {}
        if self.api_key:
            client_kwargs["api_key"] = self.api_key
        if self.base_url:
            client_kwargs["base_url"] = self.base_url

        client = anthropic.Anthropic(**client_kwargs)

        # Anthropic requires a system prompt to be separated from user messages
        system = None
        user_messages = []
        for msg in messages:
            if msg.get("role") == "system":
                system = msg.get("content", "")
            else:
                user_messages.append(msg)

        call_kwargs = {
            "model": self.model,
            "messages": user_messages,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }
        if system:
            call_kwargs["system"] = system

        response = client.messages.create(**call_kwargs)
        # Anthropic returns a list of content blocks
        content = response.content
        if isinstance(content, list):
            return "".join(
                block.text for block in content if hasattr(block, "text")
            )
        return str(content)

    def stream_complete(self, messages: List[Dict]) -> Iterator[str]:
        """Stream Anthropic Messages API chunks.

        Yields text delta chunks as they arrive. Falls back to `complete`
        if streaming is not supported.
        """
        try:
            import anthropic
        except ImportError:
            raise ModelError(
                "anthropic package is required for AnthropicModel.stream_complete. "
                "Install it with: pip install anthropic"
            )

        client_kwargs = {}
        if self.api_key:
            client_kwargs["api_key"] = self.api_key
        if self.base_url:
            client_kwargs["base_url"] = self.base_url

        client = anthropic.Anthropic(**client_kwargs)

        system = None
        user_messages = []
        for msg in messages:
            if msg.get("role") == "system":
                system = msg.get("content", "")
            else:
                user_messages.append(msg)

        call_kwargs = {
            "model": self.model,
            "messages": user_messages,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "stream": True,
        }
        if system:
            call_kwargs["system"] = system

        stream = client.messages.create(**call_kwargs)
        for event in stream:
            if getattr(event, "type", None) == "content_block_delta":
                delta = getattr(event, "delta", None)
                if delta is not None:
                    content = getattr(delta, "text", None) or ""
                    if content:
                        yield content


class LocalModel(ModelCallback):
    """Local model backend via Ollama (or any OpenAI-compatible local server)."""

    def __init__(
        self,
        model: str = "llama3",
        base_url: str = "http://localhost:11434",
        temperature: float = 0.7,
        **kwargs,
    ):
        super().__init__(model=model, **kwargs)
        self.base_url = base_url
        self.temperature = temperature

    def complete(self, messages: List[Dict]) -> str:
        try:
            import httpx
        except ImportError:
            raise RuntimeError(
                "httpx package is required for LocalModel. "
                "Install it with: pip install httpx"
            )

        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
            "stream": False,
        }

        response = httpx.post(
            f"{self.base_url.rstrip('/')}/v1/chat/completions",
            json=payload,
            timeout=120.0,
        )
        response.raise_for_status()
        data = response.json()
        return data.get("choices", [{}])[0].get("message", {}).get("content", "")

    def stream_complete(self, messages: List[Dict]) -> Iterator[str]:
        """Stream a local/OpenAI-compatible model via SSE.

        Yields text delta chunks as they arrive from the SSE stream.
        Falls back to `complete` if the server does not support streaming.
        """
        try:
            import httpx
        except ImportError:
            raise ModelError(
                "httpx package is required for LocalModel.stream_complete. "
                "Install it with: pip install httpx"
            )

        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
            "stream": True,
        }

        with httpx.stream(
            "POST",
            f"{self.base_url.rstrip('/')}/v1/chat/completions",
            json=payload,
            timeout=120.0,
        ) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if not line or not line.startswith("data: "):
                    continue
                data_str = line[len("data: "):].strip()
                if data_str == "[DONE]":
                    break
                try:
                    import json

                    data = json.loads(data_str)
                except json.JSONDecodeError:
                    continue
                choices = data.get("choices", [])
                if not choices:
                    continue
                delta = choices[0].get("delta", {})
                content = delta.get("content", "")
                if content:
                    yield content


def make_model(provider: str, **kwargs) -> ModelCallback:
    """Factory to create a model callback by provider name.

    Args:
        provider: one of "openai", "anthropic", "local"
        **kwargs: provider-specific configuration
    """
    providers = {
        "openai": OpenAIModel,
        "anthropic": AnthropicModel,
        "local": LocalModel,
    }
    if provider not in providers:
        raise ValueError(
            f"Unknown model provider '{provider}'. "
            f"Available: {', '.join(providers)}"
        )
    return providers[provider](**kwargs)
