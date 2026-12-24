use std::sync::{Arc, Mutex};

use axum::{
    Json, Router,
    extract::{Path, State},
    http::StatusCode,
    routing::{delete, get, post},
};
use serde::{Deserialize, Serialize};
use tokio::signal::unix::{SignalKind, signal};

/// Everything the handlers share: the notes kept in memory.
#[derive(Clone, Default)]
struct App {
    notes: Arc<Mutex<Notes>>,
}

/// The notes themselves, and the id the next added note gets.
#[derive(Default)]
struct Notes {
    list: Vec<Note>,
    next_id: u64,
}

#[derive(Clone, Serialize)]
struct Note {
    id: u64,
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
struct ApiError {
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
        .route("/notes", post(add_note).get(list_notes))
        .route("/notes/{id}", delete(delete_note).get(get_note))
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
    notes.next_id += 1;
    let note = Note {
        id: notes.next_id,
        text: new_note.text,
    };
    notes.list.push(note.clone());
    Ok((StatusCode::CREATED, Json(note)))
}

async fn list_notes(State(app): State<App>) -> Json<Vec<Note>> {
    let notes = app.notes.lock().expect("lock is not poisoned");
    Json(notes.list.clone())
}

type GetNoteResult = Result<Json<Note>, (StatusCode, Json<ApiError>)>;

async fn get_note(State(app): State<App>, Path(id): Path<u64>) -> GetNoteResult {
    let notes = app.notes.lock().expect("lock is not poisoned");
    let Some(note) = notes.list.iter().find(|note| note.id == id) else {
        let error = ApiError {
            error: "note not found",
        };
        return Err((StatusCode::NOT_FOUND, Json(error)));
    };
    Ok(Json(note.clone()))
}

type DeleteNoteResult = Result<StatusCode, (StatusCode, Json<ApiError>)>;

async fn delete_note(State(app): State<App>, Path(id): Path<u64>) -> DeleteNoteResult {
    let mut notes = app.notes.lock().expect("lock is not poisoned");
    let Some(position) = notes.list.iter().position(|note| note.id == id) else {
        let error = ApiError {
            error: "note not found",
        };
        return Err((StatusCode::NOT_FOUND, Json(error)));
    };
    notes.list.remove(position);
    Ok(StatusCode::NO_CONTENT)
}
