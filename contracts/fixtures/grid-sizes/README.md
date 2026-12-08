# grid-sizes (R-6)

Grid layout nodes whose children set `size: small | normal | wide | tall | large`
(columns x rows: 1x1 compact, 1x1, 2x1, 1x2, 2x2). Validate with
`validate_layout([data])`. Under 700 px every child is one column in source
order. Inside a grid, `size` with one of these values is the layout size; a
widget that has its own `size` prop (for example `button`) keeps it when the
value is not a grid size.
