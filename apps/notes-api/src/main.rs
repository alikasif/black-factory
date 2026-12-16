use std::sync::{Arc, Mutex};

use axum::{
    Json, Router,
    extract::State,
    http::StatusCode,
    routing::{get, post},
};
use serde::{Deserialize, Serialize};

/// Everything the handlers share: the notes kept in memory.
#[derive(Clone, Default)]
struct App {
    notes: Arc<Mutex<Vec<Note>>>,
}

#[derive(Clone, Serialize)]
struct Note {
    id: u64,
    text: String,
}

#[derive(Deserialize)]
struct NewNote {
    text: String,
}

#[derive(Serialize)]
struct ApiError {
    error: &'static str,
}

#[tokio::main]
async fn main() {
    let port = std::env::var("PORT").unwrap_or_else(|_| "8080".to_string());
    let listener = tokio::net::TcpListener::bind(format!("0.0.0.0:{port}"))
        .await
        .expect("port is free");
    axum::serve(listener, app()).await.expect("server runs");
}

fn app() -> Router {
    Router::new()
        .route("/health", get(health))
        .route("/notes", post(add_note).get(list_notes))
        .with_state(App::default())
}

async fn health() -> &'static str {
    "ok"
}

type AddNoteResult = Result<(StatusCode, Json<Note>), (StatusCode, Json<ApiError>)>;

async fn add_note(State(app): State<App>, Json(new_note): Json<NewNote>) -> AddNoteResult {
    if new_note.text.trim().is_empty() {
        let error = ApiError {
            error: "text is empty",
        };
        return Err((StatusCode::UNPROCESSABLE_ENTITY, Json(error)));
    }
    let mut notes = app.notes.lock().expect("lock is not poisoned");
    let note = Note {
        id: notes.len() as u64 + 1,
        text: new_note.text,
    };
    notes.push(note.clone());
    Ok((StatusCode::CREATED, Json(note)))
}

async fn list_notes(State(app): State<App>) -> Json<Vec<Note>> {
    let notes = app.notes.lock().expect("lock is not poisoned");
    Json(notes.clone())
}
