# agenda (R-3)

Widget props for `agenda`; validate with `validate_props("agenda", data)`.

- `items` (required): `{start, end?, all_day, title, location?, label?}`.
  `start`/`end` are ISO 8601: a date (`2026-12-08`) or a date-time with offset.
  Timed events use date-times; for all-day events `end` is exclusive (iCalendar
  style: a one-day event on the 8th has `end: 2026-12-09` or no `end`).
- `days` (int >= 1, default 3): today plus the next `days - 1` days.
- `clock`: `12h` or `24h` (default `24h`).
- `empty_message` (optional string).

Rules:

- "Today" is the current date in the offset of the event times (the first
  timed event's offset; UTC when there is none). Hosts and tests may pass
  `rx_now` (ISO date-time with offset) in the render context.
- Day labels: "Today", "Tomorrow", then weekday and date ("Thu 10 Dec").
- Each day lists all-day events first, then timed events by start time.
- An event appears on every day it covers within range: a timed event that
  crosses midnight shows on both days ("until 01:00" on the second); a
  multi-day all-day event shows on each day.
- Events that ended before today, or start after the last day, are left out.
- `label` shows as a small tag (for example the calendar name).

The test fixtures assume now = `2026-12-08T09:00:00-06:00` (a Tuesday).
