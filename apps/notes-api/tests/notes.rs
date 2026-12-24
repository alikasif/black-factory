mod common;

#[test]
fn an_empty_list_of_notes_is_an_empty_json_list() {
    let server = common::start();
    assert_eq!(server.get("/notes"), (200, "[]".to_string()));
}

#[test]
fn notes_keep_the_order_they_were_added_in() {
    let server = common::start();
    server.post("/notes", r#"{"text":"milk"}"#);
    server.post("/notes", r#"{"text":"eggs"}"#);
    server.post("/notes", r#"{"text":"tea"}"#);
    assert_eq!(
        server.get("/notes"),
        (
            200,
            r#"[{"id":1,"text":"milk"},{"id":2,"text":"eggs"},{"id":3,"text":"tea"}]"#.to_string()
        )
    );
}

#[test]
fn a_text_is_kept_exactly_as_sent() {
    let server = common::start();
    assert_eq!(
        server.post(
            "/notes",
            "{\"text\":\"  two spaces, a \\\"quote\\\" and \\n\"}"
        ),
        (
            201,
            "{\"id\":1,\"text\":\"  two spaces, a \\\"quote\\\" and \\n\"}".to_string()
        )
    );
}

#[test]
fn an_empty_text_is_refused() {
    let server = common::start();
    assert_eq!(
        server.post("/notes", r#"{"text":""}"#),
        (422, r#"{"error":"text is empty"}"#.to_string())
    );
}

#[test]
fn a_text_of_only_white_space_is_refused() {
    let server = common::start();
    assert_eq!(
        server.post("/notes", r#"{"text":"  \t\n "}"#),
        (422, r#"{"error":"text is empty"}"#.to_string())
    );
}

#[test]
fn a_refused_note_is_not_added() {
    let server = common::start();
    server.post("/notes", r#"{"text":"milk"}"#);
    assert_eq!(server.post("/notes", r#"{"text":" "}"#).0, 422);
    assert_eq!(
        server.get("/notes"),
        (200, r#"[{"id":1,"text":"milk"}]"#.to_string())
    );
}

#[test]
fn a_body_that_is_not_a_note_is_refused() {
    let server = common::start();
    let status = server.post("/notes", r#"{"note":"milk"}"#).0;
    assert_eq!(status, 422);
    assert_eq!(server.get("/notes"), (200, "[]".to_string()));
}

#[test]
fn a_list_in_place_of_a_note_is_refused() {
    let server = common::start();
    let status = server.post("/notes", r#"["milk"]"#).0;
    assert_eq!(status, 422);
    assert_eq!(server.get("/notes"), (200, "[]".to_string()));
}
