mod common;

#[test]
fn a_note_can_be_deleted() {
    let server = common::start();
    server.post("/notes", r#"{"text":"milk"}"#);
    assert_eq!(server.delete("/notes/1"), (204, String::new()));
    assert_eq!(server.get("/notes"), (200, "[]".to_string()));
    assert_eq!(server.delete("/notes/1").0, 404);
}
