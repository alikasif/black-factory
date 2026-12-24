"""Endpoints: those a change breaks, and those nobody approved.

``openapi.json`` lists what the app offers. Every endpoint there must be named in
the spec, and every route in the code must be listed there, so an endpoint cannot
reach production without an approved document behind it.
"""

import re
from collections.abc import Iterator, Mapping

_METHODS = ("get", "put", "post", "delete", "patch", "head", "options")
# The spec names an endpoint in backticks, such as `GET /notes/{id}`.
_NAMED = re.compile(r"`(GET|PUT|POST|DELETE|PATCH|HEAD|OPTIONS) (/[^`\s]*)`")
# An axum route, such as .route("/notes/{id}", ...). Read as text, not compiled, so
# an unusual way of adding a route is not seen; Karen reads the diff too.
_ROUTE = re.compile(r'\.route\(\s*"([^"]+)"')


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


def unnamed_endpoints(openapi: Mapping[str, object], spec: str) -> list[str]:
    """Endpoints in ``openapi`` that ``spec`` doesn't name."""
    named = {(method, _shape(path)) for method, path in _NAMED.findall(spec)}
    return [
        f"{method} {path}: in openapi.json, but the spec names it nowhere"
        for method, path in _listed(openapi)
        if (method, _shape(path)) not in named
    ]


def unlisted_routes(
    sources: Mapping[str, str], openapi: Mapping[str, object]
) -> list[str]:
    """Routes in the code, by file, that ``openapi`` doesn't list."""
    listed = {_shape(path) for _, path in _listed(openapi)}
    return [
        f"{file}: the route {path} is not in openapi.json"
        for file, code in sorted(sources.items())
        for path in _ROUTE.findall(code)
        if _shape(path) not in listed
    ]


def listed_endpoints(openapi: Mapping[str, object]) -> str:
    """Each endpoint of ``openapi`` on a line of its own, such as GET /notes."""
    return "\n".join(f"{method} {path}" for method, path in _listed(openapi))


def _listed(openapi: Mapping[str, object]) -> Iterator[tuple[str, str]]:
    """Each method and path of ``openapi``, such as ("GET", "/notes/{id}")."""
    for path, operations in _items(openapi.get("paths")):
        for method, _ in _items(operations):
            if method in _METHODS:
                yield str(method).upper(), str(path)


def _shape(path: str) -> str:
    """The path with every parameter's name left out: /notes/{id} -> /notes/{}."""
    return re.sub(r"\{[^}]*\}", "{}", path)
