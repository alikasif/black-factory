mod common;

#[test]
fn health_says_ok() {
    let server = common::start();
    assert_eq!(server.get("/health"), (200, "ok".to_string()));
}
