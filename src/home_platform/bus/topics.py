from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Final, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, ValidationError

from home_platform.validation import complaints

SEPARATOR: Final = "/"
SINGLE: Final = "+"
MULTI: Final = "#"
RESERVED: Final = (SEPARATOR, SINGLE, MULTI)


class BusError(RuntimeError):
    pass


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


P = TypeVar("P", bound=Model)
K = TypeVar("K")


@dataclass(frozen=True, slots=True)
class Topic(Generic[P]):
    path: str
    payload: type[P]
    retain: bool = False


@dataclass(frozen=True, slots=True)
class Subscription(Generic[K, P]):
    filter: str
    payload: type[P]
    key: Callable[[str], K]


@dataclass(frozen=True, slots=True)
class Pattern(Generic[P]):
    template: str
    payload: type[P]
    retain: bool = False

    def topic(self, **params: str) -> Topic[P]:
        return Topic(render(self.template, params), self.payload, self.retain)

    def keyed(self, key: Callable[[Mapping[str, str]], K]) -> Subscription[K, P]:
        template = self.template

        def extract(path: str) -> K:
            return key(parse(template, path))

        return Subscription(filter_of(template), self.payload, extract)

    def exact(self) -> Subscription[None, P]:
        return Subscription(render(self.template, {}), self.payload, lambda _: None)


def placeholder(segment: str) -> str | None:
    if len(segment) > 2 and segment.startswith("{") and segment.endswith("}"):
        return segment[1:-1]
    return None


def render(template: str, params: Mapping[str, str]) -> str:
    segments = template.split(SEPARATOR)
    expected = {name for segment in segments if (name := placeholder(segment)) is not None}
    if unknown := sorted(set(params) - expected):
        raise BusError(f"unknown parameters for {template!r}: {unknown}")
    if missing := sorted(expected - set(params)):
        raise BusError(f"missing parameters for {template!r}: {missing}")
    rendered: list[str] = []
    for segment in segments:
        name = placeholder(segment)
        if name is None:
            rendered.append(segment)
            continue
        value = params[name]
        if not value or any(character in value for character in RESERVED):
            raise BusError(f"invalid value for {name!r} in {template!r}: {value!r}")
        rendered.append(value)
    return SEPARATOR.join(rendered)


def filter_of(template: str) -> str:
    return SEPARATOR.join(
        SINGLE if placeholder(segment) is not None else segment
        for segment in template.split(SEPARATOR)
    )


def parse(template: str, path: str) -> Mapping[str, str]:
    expected = template.split(SEPARATOR)
    actual = path.split(SEPARATOR)
    if len(expected) != len(actual):
        raise BusError(f"{path!r} does not match {template!r}")
    params: dict[str, str] = {}
    for template_segment, path_segment in zip(expected, actual, strict=True):
        name = placeholder(template_segment)
        if name is None:
            if template_segment != path_segment:
                raise BusError(f"{path!r} does not match {template!r}")
            continue
        params[name] = path_segment
    return params


def matches(subscription_filter: str, path: str) -> bool:
    expected = subscription_filter.split(SEPARATOR)
    actual = path.split(SEPARATOR)
    for index, segment in enumerate(expected):
        if segment == MULTI:
            return True
        if index >= len(actual):
            return False
        if segment not in (SINGLE, actual[index]):
            return False
    return len(expected) == len(actual)


def encode(payload: Model) -> bytes:
    return payload.model_dump_json().encode()


def decode(model: type[P], raw: bytes) -> P:
    try:
        return model.model_validate_json(raw)
    except ValidationError as error:
        raise BusError(f"payload is not a valid {model.__name__}: {complaints(error)}") from error
