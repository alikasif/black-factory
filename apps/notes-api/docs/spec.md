# notes-api: spec

A small web API that keeps short notes.

- `GET /health` answers 200 with the text `ok`.
- `POST /notes` with the JSON body `{"text": "..."}` adds a note. It answers 201
  with the new note: `{"id": 1, "text": "..."}`. Ids count up from 1. The text is
  kept exactly as sent.
- `POST /notes` with a text that is empty or only white space answers 422 with
  `{"error": "text is empty"}` and adds nothing.
- `GET /notes` answers 200 with a JSON list of all notes, in the order they were
  added. The list is empty when there are none.
- `GET /notes/{id}` answers 200 with that note, `{"id": 1, "text": "..."}`, or
  404 if there is none.
- `DELETE /notes/{id}` removes one note and answers 204, or 404 if there is none.

A body that is not the JSON described above gets the web framework's standard
error answer. Notes are lost when the server stops.
