mod common;

#[test]
fn notes_are_listed_in_the_order_added() {
    let server = common::start();
    server.post("/notes", r#"{"text":"first"}"#);
    server.post("/notes", r#"{"text":"second"}"#);
    let expected = r#"[{"id":1,"text":"first"},{"id":2,"text":"second"}]"#;
    assert_eq!(server.get("/notes"), (200, expected.to_string()));
}

#[test]
fn an_empty_text_is_refused() {
    let server = common::start();
    let refused = (422, r#"{"error":"text is empty"}"#.to_string());
    assert_eq!(server.post("/notes", r#"{"text":"  "}"#), refused);
    assert_eq!(server.get("/notes"), (200, "[]".to_string()));
}

#[test]
fn the_text_is_kept_exactly_as_sent() {
    let server = common::start();
    let kept = (201, r#"{"id":1,"text":" a "}"#.to_string());
    assert_eq!(server.post("/notes", r#"{"text":" a "}"#), kept);
}
