from typing import Final
from urllib.parse import parse_qs

URLENCODED: Final = "application/x-www-form-urlencoded"
LIMIT: Final = 4096


class FormError(RuntimeError):
    pass


def parsed(content_type: str, body: bytes, allowed: frozenset[str]) -> dict[str, list[str]]:
    if content_type.partition(";")[0].strip() != URLENCODED:
        raise FormError("the form did not arrive as a form")
    if len(body) > LIMIT:
        raise FormError("the form was larger than this page accepts")
    if not body:
        return {}
    try:
        fields = parse_qs(body.decode("utf-8"), keep_blank_values=True, strict_parsing=True)
    except (UnicodeDecodeError, ValueError):
        raise FormError("the form could not be read") from None
    unknown = sorted(set(fields) - allowed)
    if unknown:
        raise FormError(f"the form carried a field this page does not take: {unknown[0]}")
    return fields


def one(fields: dict[str, list[str]], key: str) -> str:
    values = fields.get(key, [])
    if len(values) != 1:
        raise FormError(f"{key} was given {'more than once' if values else 'not at all'}")
    return values[0]
