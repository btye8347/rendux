# panel-envelope (R-1)

JSON a host panel route may return instead of HTML. RendUX renders it.
Validate with `rendux.core.validate.validate_envelope(data)`. Fields:
`state` (ok | empty | error | stale, required), `widget` + `props` (the widget to
render; required for `ok`), `message`, `source`, `updated_at` (ISO 8601 with offset).
