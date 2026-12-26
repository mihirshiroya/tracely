import json

from jsonschema import Draft202012Validator


def evaluate(case, output, tools):
    verdict = None
    reason = "missing context"
    if output is not None and "expected" in case:
        verdict = output == case["expected"]
        reason = "match" if verdict else "output mismatch"
        if case.get("output_schema") is not None:
            try:
                verdict = Draft202012Validator(
                    validate_schema(case["output_schema"])
                ).is_valid(json.loads(output))
            except (ValueError, RecursionError):
                verdict = False
            reason = "valid JSON" if verdict else "invalid JSON or schema mismatch"
        required = case.get("required_tools", [])
        forbidden = case.get("forbidden_tools", [])
        ordered = case.get("ordered_tools", [])
        if tools is None and (required or forbidden or ordered):
            verdict = None
            reason = "missing tool context"
        elif tools is not None:
            sequence = iter(tools)
            if (
                not set(required).issubset(tools)
                or set(forbidden).intersection(tools)
                or not all(tool in sequence for tool in ordered)
            ):
                verdict = False
                reason = "tool policy"
    return {
        "version": 1,
        "passed": verdict,
        "reason": reason,
        "score": int(verdict) if verdict is not None else None,
    }


def validate_schema(schema, depth=0):
    from jsonschema import Draft202012Validator
    from jsonschema.exceptions import SchemaError

    allowed = {
        "type",
        "properties",
        "required",
        "additionalProperties",
        "items",
        "enum",
        "minimum",
        "maximum",
        "minLength",
        "maxLength",
        "maxItems",
        "minItems",
    }
    if depth > 6 or not isinstance(schema, dict) or not set(schema).issubset(allowed):
        raise ValueError("unsupported schema")
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as e:
        raise ValueError("invalid schema") from e
    for child in schema.get("properties", {}).values():
        validate_schema(child, depth + 1)
    for key in ["items", "additionalProperties"]:
        if key in schema and not isinstance(schema[key], bool):
            validate_schema(schema[key], depth + 1)
    return schema
