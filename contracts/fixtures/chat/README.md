# chat (R-8)

Widget props for `chat`; validate with `validate_props("chat", data)`.
0.2 adds streaming and docking (0.1 props keep working):

- `stream_url`: the composer POSTs JSON `{message, model, history}` with the
  CSRF header (R-13) and `Accept: text/event-stream`, then reads server-sent
  events from the response (see `../chat-events/`). `history` is a list of
  `{role: user|assistant, content}` for earlier turns (empty when
  `history: none`). A 503 answer shows `unavailable_message`.
- `models`: `[{id, label}]`; a menu under the composer when there are two or
  more. `model`: default id (else the first).
- `suggestions`: up to four strings, shown as chips while the thread is empty;
  a chip sends itself.
- `dock`: `right | left` (chat sits in a `split`, full height, sticky) or
  `none` (inline, default).
- `collapsible` (bool): collapses to a button; remembered in the browser per
  page and `chat_id`.
- `unavailable_message`: shown instead of the composer when `disabled: true`,
  or after the stream endpoint answers 503.
- `history`: `browser` (default; the thread is kept in session storage for
  this tab and sent as history) or `none` (nothing kept, nothing sent).

Streaming text is escaped and rendered with a small Markdown subset:
paragraphs, `-`/`1.` lists, fenced and inline code, `[links](url)` (http,
https and relative only). While streaming a Stop button aborts the request;
the partial answer stays, marked stopped.
