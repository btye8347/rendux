# summary (R-4, used by R-10)

`summary: {headline, status}` may ride on any widget's props. RendUX shows it in a
tile (R-5) and in the shell header status slot (R-10). `status` is ok | warn |
error | info. Validate with `rendux.core.validate.validate_summary(data)`.
