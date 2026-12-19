mod common;

#[test]
fn the_note_with_that_id_is_read_among_the_others() {
    let server = common::start();
    server.post("/notes", r#"{"text":"milk"}"#);
    server.post("/notes", r#"{"text":"eggs"}"#);
    server.post("/notes", r#"{"text":"tea"}"#);
    assert_eq!(
        server.get("/notes/2"),
        (200, r#"{"id":2,"text":"eggs"}"#.to_string())
    );
}

#[test]
fn a_missing_note_answers_404_with_a_json_error() {
    let server = common::start();
    assert_eq!(
        server.get("/notes/1"),
        (404, r#"{"error":"note not found"}"#.to_string())
    );
}

#[test]
fn reading_a_note_keeps_the_list_as_it_was() {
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
fn a_deleted_note_cannot_be_read() {
    let server = common::start();
    server.post("/notes", r#"{"text":"milk"}"#);
    server.post("/notes", r#"{"text":"eggs"}"#);
    assert_eq!(server.delete("/notes/1").0, 204);
    assert_eq!(server.get("/notes/1").0, 404);
    assert_eq!(
        server.get("/notes/2"),
        (200, r#"{"id":2,"text":"eggs"}"#.to_string())
    );
}

#[test]
fn a_read_text_is_exactly_the_one_that_was_sent() {
    let server = common::start();
    let json = "{\"text\":\"  two spaces, a \\\"quote\\\" and \\n\"}";
    server.post("/notes", json);
    assert_eq!(
        server.get("/notes/1"),
        (
            200,
            "{\"id\":1,\"text\":\"  two spaces, a \\\"quote\\\" and \\n\"}".to_string()
        )
    );
}
