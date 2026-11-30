#!/usr/bin/env python3
"""Derive the neutral default weekly-status slide from an EPAM-branded source deck.

Keeps the design (EPAM master, fonts, tiles, column boxes) and the paragraph structure that
core/scripts/fill_weekly_pptx.py reuses. Replaces every project-specific text with neutral
placeholders, rewrites the speaker notes, document properties and app.xml titles.

Usage: python build/make_default_template.py SOURCE.pptx [--out core/templates/weekly-template.pptx]
Requires python-pptx. The source deck is NOT stored in this repo.
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

from pptx import Presentation

REPO = Path(__file__).resolve().parent.parent
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"

LEFT_HEADINGS = ["Track A – one-line headline", "Track B – one-line headline", "Track C – one-line headline"]
RIGHT_HEADINGS = ["Track A – one-line headline", "Track B – one-line headline", "Miscellaneous",
                  "Dependency on Client (Go to Green)"]
BULLET = "What changed or what is planned, in one short line."
DEP_BULLET = "Item that moves Amber to Green. ETA: dd Mon"
NOTES = ("Default weekly status slide for Delivery Lens. Generated from the Markdown report by "
         "fill_weekly_pptx.py: RAG tiles, the two date labels and the two text columns are rewritten, "
         "the design is kept. Edit the design in this template, not the text; text comes from the report.")


def set_para(p, text: str) -> None:
    runs = p.runs
    runs[0].text = text
    for extra in runs[1:]:
        extra._r.getparent().remove(extra._r)
    rpr = runs[0]._r.find(A + "rPr")
    if rpr is not None and "err" in rpr.attrib:
        del rpr.attrib["err"]


def level(p):
    ppr = p._p.find(A + "pPr")
    return ppr.get("lvl") if ppr is not None else None


def sanitise(prs: Presentation) -> None:
    slide = prs.slides[0]
    bodies, heads = {}, {}
    for sh in slide.shapes:
        if not sh.has_text_frame:
            continue
        txt = sh.text_frame.text
        if sh.is_placeholder and "summary" in txt.lower():
            runs = sh.text_frame.paragraphs[0].runs
            if len(runs) >= 2:
                runs[0].text = "Project name"
                runs[1].text = " – weekly status"
                for extra in runs[2:]:
                    extra._r.getparent().remove(extra._r)
            else:
                set_para(sh.text_frame.paragraphs[0], "Weekly status")
        elif txt.startswith("Key accomplishments"):
            heads["left"] = sh
        elif txt.startswith("Planned for next"):
            heads["right"] = sh
        elif len(sh.text_frame.paragraphs) >= 5:
            bodies[sh.left] = sh
    for key, text in (("left", " (dd–dd Mon)"), ("right", " (dd–dd Mon)")):
        runs = heads[key].text_frame.paragraphs[0].runs
        runs[1].text = text
        for extra in runs[2:]:
            extra._r.getparent().remove(extra._r)
    left, right = (bodies[k] for k in sorted(bodies))
    for body, names in ((left, LEFT_HEADINGS), (right, RIGHT_HEADINGS)):
        h = 0
        for p in body.text_frame.paragraphs:
            if level(p) == "1":
                set_para(p, DEP_BULLET if names[min(h, len(names)) - 1].startswith("Dependency") else BULLET)
            else:
                set_para(p, names[min(h, len(names) - 1)])
                h += 1
    slide.notes_slide.notes_text_frame.text = NOTES
    cp = prs.core_properties
    cp.title, cp.subject, cp.keywords = "Weekly Status Report", "", ""
    cp.author, cp.last_modified_by, cp.comments, cp.category = "Delivery Lens", "Delivery Lens", "", ""


def fix_app_xml(path: Path) -> None:
    """Replace the slide title listed in docProps/app.xml (python-pptx does not manage that part)."""
    tmp = path.with_suffix(".tmp")
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "docProps/app.xml":
                s = data.decode("utf-8")
                s = re.sub(r"(<vt:lpstr>)[^<]*Project summary(</vt:lpstr>)", r"\1Project name – weekly status\2", s)
                data = s.encode("utf-8")
            zout.writestr(item, data)
    shutil.move(str(tmp), str(path))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source")
    ap.add_argument("--out", default=str(REPO / "core" / "templates" / "weekly-template.pptx"))
    args = ap.parse_args()
    prs = Presentation(args.source)
    sanitise(prs)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out))
    fix_app_xml(out)
    print(f"wrote {out} ({out.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
