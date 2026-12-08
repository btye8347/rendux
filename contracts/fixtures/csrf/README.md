# csrf (R-13)

Each file is one request the host sees: `method`, `header` (the value of
`X-CSRF-Token`, or `null` when absent) and `session_token` (the token the host
issued for the session). `valid-*` and `edge-*` must be accepted by
`rendux.integration.csrf`; `invalid-*` must be refused (HTTP 403 from
`Depends(csrf.protect)`).
