"""Text-only customer-side adapters. No tools, redirects, or automatic retries."""

import json
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal

import httpx


class Unresolved(RuntimeError):
    """Leave the claim reserved until provider records are available."""


@dataclass(frozen=True)
class Model:
    provider: Literal["fake", "openai", "anthropic"]
    revision: str
    context: int
    max_output: int
    fresh: Decimal
    cached: Decimal
    output: Decimal
    key: str = field(default="", repr=False)
    streaming: bool = True

    def estimate(self, prompt, limit, stream=False):
        # Conservative preflight for one text message, including wrapper overhead.
        upper = len(prompt.encode("utf-8")) + 128
        if (
            not self.revision
            or not prompt
            or upper + self.max_output > self.context
            or self.max_output < 1
            or (stream and not self.streaming)
            or self.provider not in ("fake", "openai", "anthropic")
            or (self.provider != "fake" and not self.key)
        ):
            raise ValueError("unsupported generation configuration")
        if not all(
            isinstance(price, Decimal) and price.is_finite() and price >= 0
            for price in (self.fresh, self.cached, self.output)
        ):
            raise ValueError("missing or invalid price")
        estimate = (
            upper * max(self.fresh, self.cached) + self.max_output * self.output
        ) / 1000000
        if not Decimal(limit).is_finite() or estimate > Decimal(limit):
            raise ValueError("insufficient reservation")
        return estimate

    def generate(self, prompt, limit, *, on_text=None, transport=None):
        stream = on_text is not None
        self.estimate(prompt, limit, stream)
        if self.provider == "fake":
            text = "defer"
            if stream:
                on_text(text)
            usage = {"input_tokens": len(prompt.encode()), "output_tokens": 1}
        else:
            try:
                text, usage = self.request(prompt, on_text, transport)
            except (
                httpx.HTTPError,
                ValueError,
                KeyError,
                TypeError,
                IndexError,
                AttributeError,
            ):
                raise Unresolved("provider result unavailable") from None
        if not isinstance(text, str) or not isinstance(usage, dict):
            raise Unresolved("invalid response")
        if self.provider == "openai":
            total = usage.get("prompt_tokens")
            details = usage.get("prompt_tokens_details") or {}
            cached = (
                details.get("cached_tokens", 0) if isinstance(details, dict) else None
            )
            out = usage.get("completion_tokens")
        else:
            if usage.get("cache_creation_input_tokens"):
                raise Unresolved("cache writes require separate pricing")
            total = usage.get("input_tokens")
            cached = usage.get("cache_read_input_tokens") or 0
            out = usage.get("output_tokens")
        if not all(type(n) is int and n >= 0 for n in (total, cached, out)):
            raise Unresolved("missing final usage")
        fresh = total - cached if self.provider == "openai" else total
        charge = (
            self.fresh * fresh + self.cached * cached + self.output * out
        ) / 1000000
        if fresh < 0 or charge > Decimal(limit) or len(text) > 4096:
            raise Unresolved("result outside approved bounds")
        return {
            "model_revision": self.revision,
            "output": text,
            "tools": [],
            "usd": str(charge),
            "usage": {
                "input_tokens": fresh + cached,
                "cached_tokens": cached,
                "output_tokens": out,
            },
        }

    def request(self, prompt, on_text, transport):
        stream = on_text is not None
        body = {
            "model": self.revision,
            "messages": [{"role": "user", "content": prompt}],
            "stream": stream,
        }
        if self.provider == "openai":
            url = "https://api.openai.com/v1/chat/completions"
            headers = {"Authorization": "Bearer " + self.key}
            body["max_completion_tokens"] = self.max_output
            if stream:
                body["stream_options"] = {"include_usage": True}
        else:
            url = "https://api.anthropic.com/v1/messages"
            headers = {"x-api-key": self.key, "anthropic-version": "2023-06-01"}
            body["max_tokens"] = self.max_output
        with (
            httpx.Client(
                timeout=60, transport=transport, follow_redirects=False
            ) as client,
            client.stream("POST", url, headers=headers, json=body) as response,
        ):
            response.raise_for_status()
            if not stream:
                data = json.loads(response.read())
                text = (
                    data["choices"][0]["message"]["content"]
                    if self.provider == "openai"
                    else "".join(
                        b["text"] for b in data["content"] if b["type"] == "text"
                    )
                )
                return text, data["usage"]
            chunks = []
            usage = {}
            for line in response.iter_lines():
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if self.provider == "openai" and payload == "[DONE]":
                    return "".join(chunks), usage
                event = json.loads(payload)
                if "error" in event:
                    raise Unresolved("provider stream failed")
                if self.provider == "openai":
                    usage.update(event.get("usage") or {})
                    delta = (
                        event["choices"][0]["delta"].get("content")
                        if event["choices"]
                        else None
                    )
                else:
                    if event["type"] == "message_stop":
                        return "".join(chunks), usage
                    usage.update(event.get("message", {}).get("usage", {}))
                    usage.update(event.get("usage") or {})
                    delta = event.get("delta", {}).get("text")
                if delta:
                    chunks.append(delta)
                    on_text(delta)
            raise Unresolved("incomplete provider stream")


class Comparison:
    def __init__(self, models, transport):
        self.models = models
        self.transport = transport

    def __call__(self, revision, prompt, fixture, maximum):
        return self.pinned(revision, None, prompt, fixture, maximum)

    def pinned(self, revision, model_revision, prompt, fixture, maximum):
        selected = self.models.get(
            (revision, model_revision), self.models.get(revision)
        )
        if not selected or (model_revision and selected.revision != model_revision):
            raise ValueError("unconfigured model revision")
        if fixture is not None:
            prompt = json.dumps({"input": prompt, "recorded_tool_result": fixture})
        return selected.generate(prompt, maximum, transport=self.transport)


def comparison(models, *, transport=None):
    """Map workflow SHAs or (SHA, model revision) pairs to provider configurations."""
    return Comparison(models, transport)
