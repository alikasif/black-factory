# notes-api: design

- Axum web server. The port comes from the `PORT` setting, 8080 if it is not set.
- Notes are kept in memory, in one list shared by all requests. No database.
- Errors the app itself returns are JSON objects with one field, `error`.
- `openapi.json` describes every endpoint.
- Tests start the real server and call it over HTTP, with the helpers in
  `tests/common`.
