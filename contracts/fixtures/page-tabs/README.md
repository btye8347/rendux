# page-tabs (R-7)

A view `workspace` that splits the page into tabs. Each file is the whole
`workspace` mapping; validate with `rendux.core.validate.validate_workspace(data)`.

- `tabs.param`: query parameter (default `tab`), `tabs.remember`: keep the last tab
  in localStorage (default false; deep links win).
- `sections[]`: `id` (slug, unique), `label`, `overview` (the default tab; at most
  one), `children` (RDL nodes). Panels (R-1) in hidden tabs do not poll.
- A workspace has either `layout` or `sections`, not both.
