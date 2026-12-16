use axum::{Json, Router, routing::get};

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
        .route("/notes", get(list_notes))
}

async fn health() -> &'static str {
    "broken"
}

async fn list_notes() -> Json<Vec<String>> {
    Json(Vec::new())
}
