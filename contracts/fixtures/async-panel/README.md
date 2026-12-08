# async-panel (R-1)

RDL container nodes that load and refresh their content from the host. Each file
is one layout node; validate with `rendux.core.validate.validate_layout([data])`.
Keys: `id` (required for async), `load` (required; no built-in default path),
`every` (duration such as `30s`, `500ms`, `2m`; omit for load-once),
`pause_hidden` (bool, default true), `stale_after` (int >= 1).
