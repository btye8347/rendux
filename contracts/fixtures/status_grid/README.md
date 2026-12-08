# status_grid (R-4)

Widget props for `status_grid`; validate with `validate_props("status_grid", data)`.
0.2 adds item fields `group`, `href`, `time` (ISO 8601 with offset, shown as an
age such as "3 h") and props `group_by: group`, `sort: down_first | label | none`
(default `none`). `down_first` orders error, warn, unknown, info, default, ok;
ties keep their order.
