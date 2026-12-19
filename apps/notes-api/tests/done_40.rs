mod common;

#[test]
fn a_note_can_be_read_by_its_id() {
    let server = common::start();
    server.post("/notes", r#"{"text":"milk"}"#);
    assert_eq!(
        server.get("/notes/1"),
        (200, r#"{"id":1,"text":"milk"}"#.to_string())
    );
    assert_eq!(server.get("/notes/2").0, 404);
}
