# Contract fixtures (RendUX 0.2)

Each feature or widget frozen for 0.2 has a folder here. Committing the folder
freezes the item's contract: RendUX tests render these files and consumers
validate their own data against the same contracts, so drift fails early on
either side. The folder ships in the wheel (`rendux.core.validate.fixtures_dir()`).

| File prefix | Meaning |
|---|---|
| `valid-*.json` | Must validate and render. |
| `edge-*.json` | Valid but unusual (empty lists, long text, boundaries); must validate and render. |
| `invalid-*.json` | Must be rejected by the validator (and by strict render where it applies). |

Fixture files hold data only. Widget folders hold widget props
(`validate_props(widget, data)`); `panel-envelope` holds R-1 envelopes
(`validate_envelope(data)`); feature folders such as `csrf` document their own
shape in `README.md` beside the files.

```python
from rendux.core.validate import iter_fixtures, validate_props
for kind, name, data in iter_fixtures("link_grid"):
    errors = validate_props("link_grid", data)
    assert (kind == "invalid") == bool(errors), (name, errors)
```
