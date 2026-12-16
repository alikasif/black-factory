mod common;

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
