# chat events (R-8)

Server-sent events a `chat` `stream_url` answers with
(`Content-Type: text/event-stream`). Each fixture is one event as
`{"event": name, "data": {...}}`; on the wire that is
`event: <name>\ndata: <json>\n\n`. Validate with `validate_chat_event(obj)`;
build the wire form with `rendux.integration.sse_event(name, data)`.

- `delta` `{"text": "..."}`: append text to the answer.
- `done` `{}`: the answer is complete.
- `error` `{"message": "..."}`: mark the answer `error` and show the message.

Unknown event names are ignored by the browser (room for later events).
