import pytest

from black_factory.rules.endpoints import (
    broken_endpoints,
    listed_endpoints,
    unlisted_routes,
    unnamed_endpoints,
)

OLD = {
    "info": {"version": "1"},
    "paths": {"/a": {"get": {"x": 1}, "post": {"x": 1}}, "/b": {"get": {}}},
    "components": {"schemas": {"Note": {"type": "object"}}},
}


def test_adding_is_fine() -> None:
    new = {
        "info": {"version": "2"},
        "paths": {**OLD["paths"], "/c": {"get": {}}},
        "components": {"schemas": {**OLD["components"]["schemas"], "New": {}}},
    }

    assert broken_endpoints(OLD, new) == []


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"paths": {"/a": OLD["paths"]["/a"]}}, "removed: paths /b get"),
        (
            {"paths": {**OLD["paths"], "/a": {"get": {"x": 1}}}},
            "removed: paths /a post",
        ),
        (
            {"paths": {**OLD["paths"], "/b": {"get": {"x": 2}}}},
            "changed: paths /b get",
        ),
        (
            {"components": {"schemas": {"Note": {"type": "string"}}}},
            "changed: components schemas Note",
        ),
    ],
)
def test_names_what_callers_could_depend_on(
    change: dict[str, object], expected: str
) -> None:
    assert broken_endpoints(OLD, OLD | change) == [expected]


SPEC = """- `GET /health` answers 200.
- `GET /notes/{id}` answers the note.
- `POST /notes` adds a note.
"""
LISTED = {
    "paths": {
        "/health": {"get": {}},
        "/notes": {"post": {}},
        "/notes/{note_id}": {"get": {}, "parameters": []},
    }
}


def test_every_endpoint_the_spec_names_is_fine() -> None:
    """A path parameter may be named differently; ``parameters`` is not a method."""
    assert unnamed_endpoints(LISTED, SPEC) == []


def test_an_endpoint_the_spec_does_not_name_is_found() -> None:
    openapi = {"paths": {**LISTED["paths"], "/notes/count": {"get": {}}}}

    assert unnamed_endpoints(openapi, SPEC) == [
        "GET /notes/count: in openapi.json, but the spec names it nowhere"
    ]


def test_a_method_the_spec_does_not_name_is_found() -> None:
    openapi = {"paths": {**LISTED["paths"], "/notes": {"post": {}, "delete": {}}}}

    assert unnamed_endpoints(openapi, SPEC) == [
        "DELETE /notes: in openapi.json, but the spec names it nowhere"
    ]


MAIN_RS = """    let app = Router::new()
        .route("/health", get(health))
        .route("/notes", post(add_note))
        .route("/notes/{id}", get(read_note));
"""


def test_routes_that_openapi_lists_are_fine() -> None:
    assert unlisted_routes({"src/main.rs": MAIN_RS}, LISTED) == []


def test_a_route_that_openapi_does_not_list_is_found() -> None:
    """The trial's planted change: a route in the code, nowhere in openapi.json."""
    code = MAIN_RS.replace(
        '.route("/notes", post(add_note))',
        '.route("/notes", post(add_note))\n        .route("/notes/count", get(count))',
    )

    assert unlisted_routes({"src/main.rs": code}, LISTED) == [
        "src/main.rs: the route /notes/count is not in openapi.json"
    ]


def test_the_endpoints_openapi_lists_one_a_line() -> None:
    openapi = {"paths": {"/notes": {"get": {}, "post": {}, "summary": "x"}}}

    assert listed_endpoints(openapi) == "GET /notes\nPOST /notes"
