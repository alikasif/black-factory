mod common;

#[test]
fn ids_count_up_from_one() {
    let server = common::start();
    assert_eq!(
        server.post("/notes", r#"{"text":"milk"}"#),
        (201, r#"{"id":1,"text":"milk"}"#.to_string())
    );
    assert_eq!(
        server.post("/notes", r#"{"text":"eggs"}"#),
        (201, r#"{"id":2,"text":"eggs"}"#.to_string())
    );
}

#[test]
fn a_refused_note_does_not_use_up_an_id() {
    let server = common::start();
    assert_eq!(server.post("/notes", r#"{"text":""}"#).0, 422);
    assert_eq!(
        server.post("/notes", r#"{"text":"milk"}"#),
        (201, r#"{"id":1,"text":"milk"}"#.to_string())
    );
    assert_eq!(server.post("/notes", r#"{"text":"\t"}"#).0, 422);
    assert_eq!(
        server.post("/notes", r#"{"text":"eggs"}"#),
        (201, r#"{"id":2,"text":"eggs"}"#.to_string())
    );
}

#[test]
fn the_list_holds_exactly_the_added_notes() {
    let server = common::start();
    server.post("/notes", r#"{"text":"milk"}"#);
    server.post("/notes", r#"{"text":"eggs"}"#);
    assert_eq!(
        server.get("/notes"),
        (
            200,
            r#"[{"id":1,"text":"milk"},{"id":2,"text":"eggs"}]"#.to_string()
        )
    );
}
