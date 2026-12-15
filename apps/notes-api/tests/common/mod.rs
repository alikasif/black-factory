//! Starts the real server for a test, and talks to it over HTTP.

use std::net::TcpListener;
use std::process::{Child, Command};
use std::thread::sleep;
use std::time::{Duration, Instant};

/// The running server. Stopped when dropped.
pub struct Server {
    process: Child,
    base_url: String,
}

/// Starts the server on a free port and waits until `GET /health` answers.
pub fn start() -> Server {
    let port = TcpListener::bind("127.0.0.1:0")
        .and_then(|listener| listener.local_addr())
        .expect("a free port")
        .port();
    let process = Command::new(env!("CARGO_BIN_EXE_notes-api"))
        .env("PORT", port.to_string())
        .spawn()
        .expect("server starts");
    let server = Server {
        process,
        base_url: format!("http://127.0.0.1:{port}"),
    };
    server.wait_until_up();
    server
}

impl Server {
    /// `GET path`: the status code and the body.
    pub fn get(&self, path: &str) -> (u16, String) {
        let agent: ureq::Agent = ureq::Agent::config_builder()
            .http_status_as_error(false)
            .build()
            .into();
        let mut response = agent
            .get(format!("{}{path}", self.base_url))
            .call()
            .expect("server answers");
        let body = response.body_mut().read_to_string().expect("text body");
        (response.status().as_u16(), body)
    }

    fn wait_until_up(&self) {
        let deadline = Instant::now() + Duration::from_secs(10);
        while ureq::get(format!("{}/health", self.base_url))
            .call()
            .is_err()
        {
            assert!(Instant::now() < deadline, "server did not start in 10 s");
            sleep(Duration::from_millis(50));
        }
    }
}

impl Drop for Server {
    fn drop(&mut self) {
        let _ = self.process.kill();
        let _ = self.process.wait();
    }
}
