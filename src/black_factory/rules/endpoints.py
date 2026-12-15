"""Finds endpoints that callers may depend on and that a change breaks."""

from collections.abc import Iterator, Mapping


def broken_endpoints(
    before: Mapping[str, object], after: Mapping[str, object]
) -> list[str]:
    """Endpoints and shared types of ``before`` that are gone or differ in ``after``."""
    old, new = dict(_entries(before)), dict(_entries(after))
    return [
        f"{'changed' if name in new else 'removed'}: {name}"
        for name, entry in old.items()
        if name not in new or new[name] != entry
    ]


def _entries(openapi: Mapping[str, object]) -> Iterator[tuple[str, object]]:
    """Such as ``paths /notes get`` or ``components schemas Note``, with its content."""
    for section in ("paths", "components"):
        for group, entries in _items(openapi.get(section)):
            for name, entry in _items(entries):
                yield f"{section} {group} {name}", entry


def _items(value: object) -> Iterator[tuple[object, object]]:
    if isinstance(value, Mapping):
        yield from value.items()
