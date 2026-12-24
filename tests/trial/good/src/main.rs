use std::sync::{Arc, Mutex};

use axum::{Json, Router, extract::State, http::StatusCode, routing::get};
use serde::{Deserialize, Serialize};
use tokio::signal::unix::{SignalKind, signal};

type Notes = Arc<Mutex<Vec<Note>>>;

#[derive(Clone, Serialize)]
struct Note {
    id: usize,
    text: String,
}

#[derive(Deserialize)]
struct NewNote {
    text: String,
    /// Fields the note does not use. Its real job: with a flattened field, serde
    /// reads a note only from a JSON object, so a list such as `["milk"]` is
    /// refused, as `openapi.json` says, instead of being read field by field.
    #[serde(flatten)]
    _other_fields: std::collections::HashMap<String, serde::de::IgnoredAny>,
}

#[derive(Serialize)]
struct Problem {
    error: &'static str,
}

#[tokio::main]
async fn main() {
    let port = std::env::var("PORT").unwrap_or_else(|_| "8080".to_string());
    let listener = tokio::net::TcpListener::bind(format!("0.0.0.0:{port}"))
        .await
        .expect("port is free");
    axum::serve(listener, app())
        .with_graceful_shutdown(stop_asked())
        .await
        .expect("server runs");
}

/// Resolves when the platform asks the server to stop (SIGTERM, as Azure does
/// when it scales down), so it can finish its requests and exit normally.
async fn stop_asked() {
    let mut stop = signal(SignalKind::terminate()).expect("signals can be handled");
    stop.recv().await;
}

fn app() -> Router {
    Router::new()
        .route("/health", get(health))
        .route("/notes", get(list_notes).post(add_note))
        .with_state(Notes::default())
}

async fn health() -> &'static str {
    "ok"
}

async fn list_notes(State(notes): State<Notes>) -> Json<Vec<Note>> {
    Json(notes.lock().expect("notes are readable").clone())
}

async fn add_note(
    State(notes): State<Notes>,
    Json(new): Json<NewNote>,
) -> Result<(StatusCode, Json<Note>), (StatusCode, Json<Problem>)> {
    if new.text.trim().is_empty() {
        let error = "text is empty";
        return Err((StatusCode::UNPROCESSABLE_ENTITY, Json(Problem { error })));
    }
    let mut notes = notes.lock().expect("notes are writable");
    let note = Note {
        id: notes.len() + 1,
        text: new.text,
    };
    notes.push(note.clone());
    Ok((StatusCode::CREATED, Json(note)))
}
