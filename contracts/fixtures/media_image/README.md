# media_image (R-2)

Widget props for `media_image`; validate with `validate_props("media_image", data)`.

- `src` (required): host route for the image. When `every` is set the browser
  adds a cache-busting query (`_rx=<ms>`) on each refresh.
- `alt` (required): text alternative.
- `every` (optional duration, e.g. `10s`): refresh while the image is visible
  and the page is not hidden. No request while hidden.
- `caption`, `subcaption` (optional strings). A `subcaption` that is an ISO 8601
  date-time with offset renders as relative time ("3 min ago").
- `href` (optional): wraps the image; opens in a new tab with
  `rel="noopener noreferrer"`.
- `aspect` (optional `"W:H"`, e.g. `"4:3"`, `"16:9"`): reserves the box so the
  page does not shift while the image loads.

Refresh loads the next image off-screen and swaps it in only when it has
loaded (no flicker). A failed load keeps the last image and shows a small
"stale" mark until a later load succeeds.
