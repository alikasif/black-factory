import pytest

from black_factory.rules.endpoints import broken_endpoints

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
