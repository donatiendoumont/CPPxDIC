"""GENERIC data-processing pipeline diagram: the same flow for every project, with the post-processing
(block 9) left as a dashed "project specific" placeholder.

Run:  python make_pipeline_diagram.py            (French and English)
      python make_pipeline_diagram.py en         (one language: fr or en)
Writes next to this script: pipeline_data_processing_<fr|en>.svg / .html / .png

The project diagrams live in the sub-folders (rolling/, ...). Each one calls the same template
(diagram_template.py) and only provides its own post-processing steps. To add a project: copy
rolling/make_rolling_postprocessing.py into a new sub-folder and edit its PROJECT dict.

CHANGELOG
2026-11-18  reduced to a runner; the engine and the generic content moved to diagram_template.py
"""
import sys
from pathlib import Path

import diagram_template as t

HERE = Path(__file__).resolve().parent

if __name__ == "__main__":
    t.render(HERE, "pipeline_data_processing", langs=sys.argv[1:] or None)
