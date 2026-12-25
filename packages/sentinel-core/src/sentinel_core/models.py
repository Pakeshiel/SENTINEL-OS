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

from typing import List, Dict, Optional


class ModelCallback:
    """Base class for LLM model callbacks.

    Subclass and implement `complete` to wire in a new model provider.
    """

    def __init__(self, model: str = "default", **kwargs):
        self.model = model
        self.kwargs = kwargs

    def complete(self, messages: List[Dict]) -> str:
        raise NotImplementedError("Subclasses must implement complete()")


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
