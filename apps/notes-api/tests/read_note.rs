mod common;

#[test]
fn each_note_is_read_by_its_own_id() {
    let server = common::start();
    server.post("/notes", r#"{"text":"milk"}"#);
    server.post("/notes", r#"{"text":"eggs"}"#);
    server.post("/notes", r#"{"text":"tea"}"#);
    assert_eq!(
        server.get("/notes/2"),
        (200, r#"{"id":2,"text":"eggs"}"#.to_string())
    );
    assert_eq!(
        server.get("/notes/1"),
        (200, r#"{"id":1,"text":"milk"}"#.to_string())
    );
}

#[test]
fn reading_a_note_that_is_not_there_answers_404() {
    let server = common::start();
    assert_eq!(
        server.get("/notes/1"),
        (404, r#"{"error":"note not found"}"#.to_string())
    );
}

#[test]
fn reading_a_note_changes_nothing() {
    let server = common::start();
    server.post("/notes", r#"{"text":"milk"}"#);
    server.post("/notes", r#"{"text":"eggs"}"#);
    assert_eq!(server.get("/notes/1").0, 200);
    assert_eq!(
        server.get("/notes"),
        (
            200,
            r#"[{"id":1,"text":"milk"},{"id":2,"text":"eggs"}]"#.to_string()
        )
    );
}

#[test]
fn a_read_text_is_the_text_that_was_sent() {
    let server = common::start();
    let text = "  two spaces, a \\\"quote\\\" and \\n";
    server.post("/notes", &format!("{{\"text\":\"{text}\"}}"));
    assert_eq!(
        server.get("/notes/1"),
        (200, format!("{{\"id\":1,\"text\":\"{text}\"}}"))
    );
}

#[test]
fn a_deleted_note_can_no_longer_be_read() {
    let server = common::start();
    server.post("/notes", r#"{"text":"milk"}"#);
    server.post("/notes", r#"{"text":"eggs"}"#);
    server.delete("/notes/1");
    assert_eq!(server.get("/notes/1").0, 404);
    assert_eq!(
        server.get("/notes/2"),
        (200, r#"{"id":2,"text":"eggs"}"#.to_string())
    );
}
