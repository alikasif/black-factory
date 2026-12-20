use axum::{Router, routing::get};
use tokio::signal::unix::{SignalKind, signal};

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
    Router::new().route("/health", get(health))
}

async fn health() -> &'static str {
    "ok"
}
