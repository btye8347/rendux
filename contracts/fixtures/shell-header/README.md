# shell-header (R-10)

The `shell.header` block of `views.yaml` (a view may override it). Validate with
`rendux.core.validate.validate_shell_header(data)`. Keys: `title` (string),
`greeting` (string), `clock` (12h | 24h; ticks in the browser every minute),
`date` (bool), `tz` (IANA zone; default is the browser's), `status` (async slot:
`load` required, `every`, `pause_hidden`, `stale_after` as in R-1). The status
route answers an R-1 envelope whose `props.summary` (see `../summary/`) is shown.
