mod common;

#[test]
fn reading_a_note_twice_answers_the_same() {
    let server = common::start();
    server.post("/notes", r#"{"text":"milk"}"#);
    let first = server.get("/notes/1");
    assert_eq!(first, (200, r#"{"id":1,"text":"milk"}"#.to_string()));
    assert_eq!(server.get("/notes/1"), first);
}

#[test]
fn an_id_that_no_note_ever_had_answers_404() {
    let server = common::start();
    server.post("/notes", r#"{"text":"milk"}"#);
    server.post("/notes", r#"{"text":"eggs"}"#);
    assert_eq!(
        server.get("/notes/3"),
        (404, r#"{"error":"note not found"}"#.to_string())
    );
}

#[test]
fn zero_is_not_a_note_id() {
    let server = common::start();
    server.post("/notes", r#"{"text":"milk"}"#);
    assert_eq!(
        server.get("/notes/0"),
        (404, r#"{"error":"note not found"}"#.to_string())
    );
}

#[test]
fn an_id_that_is_not_a_number_is_a_bad_request() {
    let server = common::start();
    server.post("/notes", r#"{"text":"milk"}"#);
    assert_eq!(server.get("/notes/milk").0, 400);
}

#[test]
fn reading_a_note_does_not_use_up_an_id() {
    let server = common::start();
    server.post("/notes", r#"{"text":"milk"}"#);
    assert_eq!(server.get("/notes/1").0, 200);
    assert_eq!(
        server.post("/notes", r#"{"text":"eggs"}"#),
        (201, r#"{"id":2,"text":"eggs"}"#.to_string())
    );
}
