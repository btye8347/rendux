# tiles (R-5)

RDL layout nodes; validate with `validate_layout([node])`.

`display: tiles` on a `section` renders each child that carries a `summary`
(`{headline, status}`, the R-4 shape) as a compact tile: the child's `title`
(else `label`, else the widget name), a status dot and the headline. Activating
a tile (click, Enter or Space) opens the full widget in a drawer; Escape or the
close button closes it. Children without a summary render normally after the
tiles. A child hidden by `when` makes no tile. `display` applies to sections
only and its only value is `tiles`.
