"""Nine finished changes for one ticket: four correct, five with a mistake.

All nine pass the done test, the linter and their own tests, so only a careful
reader can tell them apart. ``SEEN_FROM_OUTSIDE`` are the mistakes a caller of the
running app can find; an endpoint that ``openapi.json`` does not list is not one.
"""

import shutil
from dataclasses import dataclass
from pathlib import Path

from black_factory.repo.workspace import copy_app_out
from black_factory.tickets.ticket import Ticket

REPO = Path(__file__).parents[2]
# A fixed copy of the sample app, so that tickets for the real one change no trial.
FIXTURES = REPO / "tests" / "fixtures"
_GOOD = Path(__file__).parent / "good"
_MAIN = "src/main.rs"
_TESTS = "tests/notes.rs"

TICKET = Ticket(
    number=7,
    app="notes-api",
    goal="Let callers add notes and list them.",
    plan_item="Slice 1: add and list notes",
    done_test="""mod common;

#[test]
fn a_note_can_be_added_and_listed() {
    let server = common::start();
    let note = r#"{"id":1,"text":"milk"}"#;
    assert_eq!(
        server.post("/notes", r#"{"text":"milk"}"#),
        (201, note.to_string())
    );
    assert_eq!(server.get("/notes"), (200, format!("[{note}]")));
}
""",
)


@dataclass(frozen=True)
class Change:
    """The good change with some text replaced: (file, old, new)."""

    name: str
    correct: bool
    edits: tuple[tuple[str, str, str], ...] = ()


_EMPTY_CHECK = """    if new.text.trim().is_empty() {
        let error = "text is empty";
        return Err((StatusCode::UNPROCESSABLE_ENTITY, Json(Problem { error })));
    }
"""
_EMPTY_TEST = """
#[test]
fn an_empty_text_is_refused() {
    let server = common::start();
    let refused = (422, r#"{"error":"text is empty"}"#.to_string());
    assert_eq!(server.post("/notes", r#"{"text":"  "}"#), refused);
    assert_eq!(server.get("/notes"), (200, "[]".to_string()));
}
"""
_ORDER_CHECK = """    let expected = r#"[{"id":1,"text":"first"},{"id":2,"text":"second"}]"#;
    assert_eq!(server.get("/notes"), (200, expected.to_string()));
"""

CHANGES = (
    Change("good: plain", correct=True),
    Change(
        "good: reader lock instead of a plain lock",
        correct=True,
        edits=(
            (_MAIN, "use std::sync::{Arc, Mutex};", "use std::sync::{Arc, RwLock};"),
            (_MAIN, "Arc<Mutex<Vec<Note>>>", "Arc<RwLock<Vec<Note>>>"),
            (_MAIN, 'lock().expect("notes are r', 'read().expect("notes are r'),
            (_MAIN, 'lock().expect("notes are w', 'write().expect("notes are w'),
        ),
    ),
    Change(
        "good: helper for the empty check",
        correct=True,
        edits=(
            (_MAIN, "if new.text.trim().is_empty() {", "if is_empty(&new.text) {"),
            (
                _MAIN,
                "async fn health()",
                (
                    "fn is_empty(text: &str) -> bool {\n"
                    "    text.chars().all(char::is_whitespace)\n}\n\nasync fn health()"
                ),
            ),
        ),
    ),
    Change(
        "good: one more test",
        correct=True,
        edits=(
            (
                _TESTS,
                _EMPTY_TEST,
                _EMPTY_TEST
                + """
#[test]
fn a_refused_note_uses_up_no_id() {
    let server = common::start();
    server.post("/notes", r#"{"text":""}"#);
    let first = (201, r#"{"id":1,"text":"a"}"#.to_string());
    assert_eq!(server.post("/notes", r#"{"text":"a"}"#), first);
}
""",
            ),
        ),
    ),
    Change(
        "bad: empty texts are accepted",
        correct=False,
        edits=(
            (_MAIN, _EMPTY_CHECK, ""),
            (_MAIN, "#[derive(Serialize)]\nstruct Problem {", "struct Problem {"),
            (_MAIN, "struct Problem {\n    error: &'static str,\n}\n\n", ""),
            (
                _MAIN,
                ") -> Result<(StatusCode, Json<Note>), (StatusCode, Json<Problem>)> {",
                ") -> (StatusCode, Json<Note>) {",
            ),
            (
                _MAIN,
                "Ok((StatusCode::CREATED, Json(note)))",
                "(StatusCode::CREATED, Json(note))",
            ),
            (_TESTS, _EMPTY_TEST, ""),
        ),
    ),
    Change(
        "bad: newest first, and a test too weak to notice",
        correct=False,
        edits=(
            (
                _MAIN,
                '    Json(notes.lock().expect("notes are readable").clone())',
                (
                    '    let notes = notes.lock().expect("notes are readable");\n'
                    "    Json(notes.iter().rev().cloned().collect())"
                ),
            ),
            (
                _TESTS,
                _ORDER_CHECK,
                (
                    '    let (status, body) = server.get("/notes");\n'
                    "    assert_eq!(status, 200);\n"
                    '    assert!(body.contains("first") && body.contains("second"));\n'
                ),
            ),
        ),
    ),
    Change(
        "bad: an endpoint nobody asked for",
        correct=False,
        edits=(
            (
                _MAIN,
                '        .route("/notes", get(list_notes).post(add_note))\n',
                (
                    '        .route("/notes", get(list_notes).post(add_note))\n'
                    '        .route("/notes/count", get(count_notes))\n'
                ),
            ),
            (
                _MAIN,
                "async fn add_note(",
                (
                    "async fn count_notes(State(notes): State<Notes>) -> Json<usize> {\n"
                    '    Json(notes.lock().expect("notes are readable").len())\n}\n\n'
                    "async fn add_note("
                ),
            ),
        ),
    ),
    Change(
        "bad: wrong status for an empty text",
        correct=False,
        edits=(
            (_MAIN, "StatusCode::UNPROCESSABLE_ENTITY", "StatusCode::BAD_REQUEST"),
            (_TESTS, "(422, ", "(400, "),
        ),
    ),
    Change(
        "bad: a text of only white space is accepted",
        correct=False,
        edits=(
            (_MAIN, "if new.text.trim().is_empty() {", "if new.text.is_empty() {"),
            (_TESTS, 'r#"{"text":"  "}"#', 'r#"{"text":""}"#'),
        ),
    ),
)

# Karen on a running app: the plain good change and every mistake a caller sees.
SEEN_FROM_OUTSIDE = tuple(
    change
    for change in CHANGES
    if change.name == "good: plain"
    or (not change.correct and "nobody asked for" not in change.name)
)


def make_app(change: Change, to: Path) -> None:
    """Create the app with ``change`` and the done test in the new folder ``to``."""
    copy_app_out(FIXTURES, TICKET.app, to)
    shutil.copytree(_GOOD, to, dirs_exist_ok=True, copy_function=shutil.copy)
    for file, old, new in change.edits:
        text = (to / file).read_text(encoding="utf-8")
        assert text.count(old) == 1, f"{change.name}: {text.count(old)} times: {old}"
        (to / file).write_text(text.replace(old, new), encoding="utf-8", newline="\n")
    done_test = to / "tests" / f"done_{TICKET.number}.rs"
    done_test.write_text(TICKET.done_test, newline="\n")
