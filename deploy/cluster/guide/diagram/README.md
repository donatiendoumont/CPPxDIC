# Pipeline diagram (source code)

Python code that draws the data-processing pipeline diagram used in [SETUP_GUIDE.md](../SETUP_GUIDE.md)
(`../images/pipeline_data_processing_en.png`). Output in English and French: `.svg`, zoomable `.html`, `.png`.

| File | Role |
|---|---|
| `diagram_template.py` | layout engine (sizes, colours, zoom) and the generic content of blocks 0 to 8, in both languages |
| `make_pipeline_diagram.py` | runner: writes `pipeline_data_processing_<fr\|en>.{svg,html,png}` next to itself |

Block 9 (post-processing) is project specific: in the generic diagram it is a dashed placeholder. To draw it for
a project, write a small runner that passes a `PROJECT` dict to `render()` (format in the header of `diagram_template.py`).

## Regenerate

Python 3, standard library only.

```bash
python make_pipeline_diagram.py        # French and English
python make_pipeline_diagram.py en     # English only
```

- The PNG is rendered with Microsoft Edge in headless mode (Windows). Without Edge, the PNG is skipped; the SVG and HTML are still written.
- The HTML loads d3 from a CDN, so the zoom needs an internet connection.
- After a change, copy the new `pipeline_data_processing_en.png` to `../images/` so the guide shows it.

To change a text, edit `TEXT` in `diagram_template.py` (one entry per language); keep block 3 in line with Parts B and C of the guide.
