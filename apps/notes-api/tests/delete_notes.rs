mod common;

#[test]
fn deleting_one_note_keeps_the_others_in_order() {
    let server = common::start();
    server.post("/notes", r#"{"text":"milk"}"#);
    server.post("/notes", r#"{"text":"eggs"}"#);
    server.post("/notes", r#"{"text":"tea"}"#);
    assert_eq!(server.delete("/notes/2"), (204, String::new()));
    assert_eq!(
        server.get("/notes"),
        (
            200,
            r#"[{"id":1,"text":"milk"},{"id":3,"text":"tea"}]"#.to_string()
        )
    );
}

#[test]
fn deleting_the_only_note_empties_the_list() {
    let server = common::start();
    server.post("/notes", r#"{"text":"milk"}"#);
    assert_eq!(server.delete("/notes/1"), (204, String::new()));
    assert_eq!(server.get("/notes"), (200, "[]".to_string()));
}

#[test]
fn deleting_a_note_that_is_not_there_answers_404() {
    let server = common::start();
    assert_eq!(
        server.delete("/notes/1"),
        (404, r#"{"error":"note not found"}"#.to_string())
    );
}

#[test]
fn deleting_a_note_that_is_not_there_changes_nothing() {
    let server = common::start();
    server.post("/notes", r#"{"text":"milk"}"#);
    server.post("/notes", r#"{"text":"eggs"}"#);
    assert_eq!(server.delete("/notes/3").0, 404);
    assert_eq!(
        server.get("/notes"),
        (
            200,
            r#"[{"id":1,"text":"milk"},{"id":2,"text":"eggs"}]"#.to_string()
        )
    );
}

#[test]
fn ids_keep_counting_up_after_a_delete() {
    let server = common::start();
    server.post("/notes", r#"{"text":"milk"}"#);
    server.post("/notes", r#"{"text":"eggs"}"#);
    assert_eq!(server.delete("/notes/1").0, 204);
    assert_eq!(
        server.post("/notes", r#"{"text":"tea"}"#),
        (201, r#"{"id":3,"text":"tea"}"#.to_string())
    );
}
