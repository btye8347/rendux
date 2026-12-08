# item_list (R-11)

Widget props for `item_list`; validate with `validate_props("item_list", data)`.
0.2 adds optional item fields `source` (string, shown before the age), `time`
(ISO 8601 with offset, shown as an age such as "3 h" or "2 d") and `external`
(bool; with `link`, opens in a new tab with `rel="noopener noreferrer"`).
`external` without `link` is allowed and ignored.
