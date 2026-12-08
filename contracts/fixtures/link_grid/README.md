# link_grid (R-9)

Widget props for `link_grid`; validate with `validate_props("link_grid", data)`.

- `items` (required): list of `{label, href, group, description?, status?, icon?}`.
  `status` is `ok | warn | error | unknown` and shows as a small dot with a text
  label for screen readers. `icon` is a short text glyph (one or two characters).
- `filter` (bool, default false): a filter box above the groups. `/` focuses it
  from anywhere on the page unless focus is in a field; typing filters on label,
  description and group; Enter opens the first visible match; Escape clears.
  With more than one filtered link_grid on a page, `/` focuses the first.
- `title`, `empty_message` (optional strings).

Groups render in the order they first appear in `items`. Links open in the same
tab.
