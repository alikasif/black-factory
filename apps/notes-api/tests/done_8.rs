mod common;

#[test]
fn notes_start_empty() {
    let server = common::start();
    assert_eq!(server.get("/notes"), (200, "[]".to_string()));
}
