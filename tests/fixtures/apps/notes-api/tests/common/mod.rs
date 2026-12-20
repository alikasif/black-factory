//! Starts the real server for a test, and talks to it over HTTP.

#![allow(dead_code, reason = "each test file uses only some of these helpers")]

use std::net::TcpListener;
use std::process::{Child, Command};
use std::sync::{Mutex, PoisonError};
use std::thread::sleep;
use std::time::{Duration, Instant};

use nix::sys::signal::{Signal, kill};
use nix::unistd::Pid;

/// The running server. Stopped when dropped.
pub struct Server {
    process: Child,
    base_url: String,
}

/// Held while a server starts. A port is free until the server has taken it, so two
/// tests starting at once could get the same one, and then share a server.
static STARTING: Mutex<()> = Mutex::new(());

/// Starts the server on a free port and waits until `GET /health` answers.
pub fn start() -> Server {
    let _one_at_a_time = STARTING.lock().unwrap_or_else(PoisonError::into_inner);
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
        let response = client().get(self.url(path)).call();
        read(response.expect("server answers"))
    }

    /// `POST path` with a JSON body: the status code and the body.
    pub fn post(&self, path: &str, json: &str) -> (u16, String) {
        let response = client()
            .post(self.url(path))
            .content_type("application/json")
            .send(json);
        read(response.expect("server answers"))
    }

    /// `DELETE path`: the status code and the body.
    pub fn delete(&self, path: &str) -> (u16, String) {
        let response = client().delete(self.url(path)).call();
        read(response.expect("server answers"))
    }

    fn url(&self, path: &str) -> String {
        format!("{}{path}", self.base_url)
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

/// Error statuses are answers too, so they do not count as errors.
fn client() -> ureq::Agent {
    ureq::Agent::config_builder()
        .http_status_as_error(false)
        .build()
        .into()
}

fn read(mut response: ureq::http::Response<ureq::Body>) -> (u16, String) {
    let body = response.body_mut().read_to_string().expect("text body");
    (response.status().as_u16(), body)
}

impl Drop for Server {
    /// Asks the server to stop, as the platform does, so it exits normally: under
    /// a coverage tool, only a normal exit writes the counts. Killed if it hangs.
    fn drop(&mut self) {
        let pid = i32::try_from(self.process.id()).expect("a process id fits");
        let _ = kill(Pid::from_raw(pid), Signal::SIGTERM);
        let deadline = Instant::now() + Duration::from_secs(5);
        while Instant::now() < deadline {
            if let Ok(Some(_)) = self.process.try_wait() {
                return;
            }
            sleep(Duration::from_millis(20));
        }
        let _ = self.process.kill();
        let _ = self.process.wait();
    }
}
