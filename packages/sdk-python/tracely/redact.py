import re


def sanitize(content):
    if not isinstance(content, dict):
        return {}
    clean = {}
    for field in ("answer", "evidence"):
        text = content.get(field)
        if not isinstance(text, str) or not text or len(text) > 2048:
            continue
        if re.search(
            r"(?i)authorization|bearer|password|secret|token|cookie|api[_ -]?key|reasoning|chain.of.thought|sk-|[A-Za-z0-9_-]{24,}|@|<think",
            text,
        ):
            continue
        clean[field] = text
    return clean
