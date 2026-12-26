"""Safe, single-pass substitution of declared JSON scalar fields."""

import math
import re

VARIABLE = re.compile(r"\{([A-Za-z][A-Za-z0-9_]{0,63})\}")


def render(template, types, values):
    if (
        not isinstance(template, str)
        or not isinstance(types, dict)
        or not isinstance(values, dict)
    ):
        raise TypeError("invalid template")
    literal = VARIABLE.sub("", template)
    if (
        "{" in literal
        or "}" in literal
        or not types
        or set(VARIABLE.findall(template)) != set(types)
        or set(values) != set(types)
    ):
        raise ValueError("undeclared or missing variable")
    replacements = {}
    for name, kind in types.items():
        value = values[name]
        if kind == "string" and type(value) is str and len(value) <= 4096:
            replacements[name] = value
        elif (
            kind == "integer"
            and type(value) is int
            or kind == "number"
            and type(value) in (int, float)
            and math.isfinite(value)
        ):
            replacements[name] = str(value)
        elif kind == "boolean" and type(value) is bool:
            replacements[name] = "true" if value else "false"
        else:
            raise ValueError("invalid variable type")
    result = VARIABLE.sub(lambda match: replacements[match.group(1)], template)
    if not 0 < len(result) <= 4096:
        raise ValueError("invalid output length")
    return result
