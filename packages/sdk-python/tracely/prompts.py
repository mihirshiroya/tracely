import time
from collections import OrderedDict

import httpx

from .templates import render


class PromptResolver:
    def __init__(self, client, project, ttl=60):
        self.client = client
        self.project = project
        self.ttl = min(300, max(0, ttl))
        self.cache: OrderedDict = OrderedDict()

    def render(self, label, order, fallback):
        return self.render_values(label, {"order": str(order)}, fallback)

    def render_values(self, label, values, fallback):
        item = self.cache.get(label)
        now = time.monotonic()
        if not item or item[0] <= now:
            try:
                response = self.client.get(
                    f"/v1/projects/{self.project}/prompts/{label}", timeout=2
                )
                if not response.is_success:
                    return fallback, None
                prompt = response.json()
                item = (
                    now + self.ttl,
                    prompt["template"],
                    prompt["snapshot"],
                    prompt.get("variables", {"order": "string"}),
                )
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                return fallback, None
            self.cache[label] = item
            if len(self.cache) > 64:
                self.cache.popitem(last=False)
        try:
            return render(item[1], item[3], values), item[2]
        except (ValueError, TypeError, OverflowError):
            return fallback, None
