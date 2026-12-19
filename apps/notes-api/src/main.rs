use std::sync::{Arc, Mutex};

use axum::{
    Json, Router,
    extract::{Path, State},
    http::StatusCode,
    routing::{get, post},
};
use serde::{Deserialize, Serialize};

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
        .route("/notes/{id}", get(read_note).delete(delete_note))
        .with_state(App::default())
}

async fn health() -> &'static str {
    "ok"
}

/// The answer for an id that no note has.
fn note_not_found() -> (StatusCode, Json<ApiError>) {
    let error = ApiError {
        error: "note not found",
    };
    (StatusCode::NOT_FOUND, Json(error))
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

type ReadNoteResult = Result<Json<Note>, (StatusCode, Json<ApiError>)>;

async fn read_note(State(app): State<App>, Path(id): Path<u64>) -> ReadNoteResult {
    let notes = app.notes.lock().expect("lock is not poisoned");
    let Some(note) = notes.list.iter().find(|note| note.id == id) else {
        return Err(note_not_found());
    };
    Ok(Json(note.clone()))
}

type DeleteNoteResult = Result<StatusCode, (StatusCode, Json<ApiError>)>;

async fn delete_note(State(app): State<App>, Path(id): Path<u64>) -> DeleteNoteResult {
    let mut notes = app.notes.lock().expect("lock is not poisoned");
    let Some(position) = notes.list.iter().position(|note| note.id == id) else {
        return Err(note_not_found());
    };
    notes.list.remove(position);
    Ok(StatusCode::NO_CONTENT)
}
