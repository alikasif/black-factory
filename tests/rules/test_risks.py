import json

import pytest

from black_factory.rules.change import Change, ChangedFile
from black_factory.rules.risks import find_risks
from black_factory.settings.app import AppSettings

SETTINGS = AppSettings(max_turns=80, risky_paths=("src/auth/**",))


def _risks(path: str, before: str | None, after: str | None) -> list[str]:
    file = ChangedFile(f"apps/notes/{path}", before, after)
    return find_risks(Change("ticket/7", (file,)), "notes", SETTINGS)


@pytest.mark.parametrize(
    ("path", "before", "after"),
    [
        ("src/main.rs", "fn a() {}", "fn b() {}"),
        ("src/new.rs", None, "fn unsafely_named() {}"),
        ("src/old.rs", "unsafe { x() }", "unsafe { y() }"),
        ("tests/new.rs", None, "#[test]"),
        ("src/build.rs", None, "fn x() {}"),
    ],
)
def test_ordinary_changes_are_not_risky(
    path: str, before: str | None, after: str
) -> None:
    assert _risks(path, before, after) == []


@pytest.mark.parametrize(
    ("path", "before", "after"),
    [
        ("build.rs", None, "fn main() {}"),
        ("Cargo.toml", "a", "b"),
        ("Cargo.lock", "a", "b"),
        ("rust-toolchain.toml", "a", "b"),
        ("rust-toolchain", None, "nightly"),
        (".cargo/config.toml", None, "x"),
        ("clippy.toml", None, "x"),
        (".clippy.toml", None, "x"),
        ("rustfmt.toml", None, "x"),
        ("migrations/1.sql", None, "x"),
        ("src/auth/login.rs", "a", "b"),
        ("src/main.rs", "fn a() {}", "fn a() { unsafe { x() } }"),
        ("src/main.rs", "unsafe {}", "unsafe {} unsafe {}"),
        ("tests/old.rs", "assert!(a)", "assert!(true)"),
        ("tests/old.rs", "assert!(a)", None),
        ("openapi.json", "{}", None),
        ("openapi.json", "{}", "not json"),
    ],
)
def test_risky_changes_are_named(
    path: str, before: str | None, after: str | None
) -> None:
    (risk,) = _risks(path, before, after)

    assert path in risk


def test_a_changed_endpoint_is_risky_and_a_new_one_is_not() -> None:
    old = {"paths": {"/a": {"get": {"responses": {"200": {}}}}}}
    more = {"paths": {**old["paths"], "/b": {"get": {}}}}

    assert _risks("openapi.json", json.dumps(old), json.dumps(more)) == []
    assert _risks("openapi.json", json.dumps(more), json.dumps(old)) == [
        "apps/notes/openapi.json: removed: paths /b get"
    ]
