"""PPT template mapping (shape ids) and report heading mapping. Used by dl_map.py. No model calls.

PPT mapping file (plan/formats/weekly-template.mapping.json), written by `dl_map.py ppt-propose --write`:
  {"tiles": {"overall": {"value": 12, "pill": 13, "oval": 14}, "scope": {...}, "schedule": {...}},
   "headers": {"left": 20, "right": 21}, "bodies": {"left": 22, "right": 23}}
Ids are the slide's shape ids. Without a mapping, fill_weekly_pptx.py finds the shapes by its built-in heuristic.

Report mapping file (plan/formats/report.mapping.json):
  {"headings": {"RAG": "Status", "Key accomplishments": "Done this week", "Planned for next week": "Coming up",
                "Miscellaneous": "Other", "Dependency": "Needs from {client}"},
   "ragLabels": {"Green": "On track", "Amber": "At risk", "Red": "Off track"}, "outputSuffix": "custom"}
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import dl_common as mc

PPT_MAPPING_REL = "plan/formats/weekly-template.mapping.json"
REPORT_MAPPING_REL = "plan/formats/report.mapping.json"


def _load_pptx(template: str):
    try:
        from pptx import Presentation
    except ImportError as e:
        raise ValueError("PPT support needs: pip install python-pptx") from e
    return Presentation(template)


def _walk(shapes):
    for sh in shapes:
        yield sh
        if sh.shape_type == 6:
            yield from _walk(sh.shapes)


def inspect_slide(template: str) -> list[dict]:
    prs = _load_pptx(template)
    out = []
    for sh in _walk(prs.slides[0].shapes):
        text = sh.text_frame.text.replace("\n", " / ")[:60] if sh.has_text_frame else ""
        out.append({"id": sh.shape_id, "name": sh.name, "type": str(sh.shape_type), "paragraphs": len(sh.text_frame.paragraphs) if sh.has_text_frame else 0,
                    "left_in": round(sh.left / 914400, 2), "top_in": round(sh.top / 914400, 2),
                    "width_in": round(sh.width / 914400, 2), "height_in": round(sh.height / 914400, 2), "text": text})
    return out


def propose_ppt_mapping(template: str) -> dict:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import fill_weekly_pptx as fp

    prs = _load_pptx(template)
    try:
        tiles, heads, bodies = fp.find_shapes(prs.slides[0])
    except SystemExit as e:
        raise ValueError(f"could not detect the layout automatically: {e}. Use ppt-inspect and write the mapping by hand") from None
    return {
        "tiles": {k: {"value": v.shape_id, "pill": p.shape_id, "oval": o.shape_id} for k, (v, p, o) in tiles.items()},
        "headers": {"left": heads[0].shape_id, "right": heads[1].shape_id},
        "bodies": {"left": bodies[0].shape_id, "right": bodies[1].shape_id},
    }


def run(a) -> int:
    try:
        if a.cmd == "ppt-inspect":
            for r in inspect_slide(a.template):
                print(json.dumps(r, ensure_ascii=False))
            return 0
        mapping = propose_ppt_mapping(a.template)
    except ValueError as e:
        print(f"ERROR {e}", file=sys.stderr)
        return 1
    print(json.dumps(mapping, indent=2))
    if a.write:
        dst = mc.ROOT / mc.path_rel("pptMapping")
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(json.dumps(mapping, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {dst.relative_to(mc.ROOT)}", file=sys.stderr)
    return 0


# ---------------------------------------------------------------- report heading mapping


def load_report_mapping() -> dict | None:
    p = mc.ROOT / REPORT_MAPPING_REL
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None


def render_report(text: str, mapping: dict) -> str:
    """Rename headings and RAG words to the DM's wording; drop the internal RAG-reasons section."""
    heads = mapping.get("headings") or {}
    labels = mapping.get("ragLabels") or {}
    client = mc.client_name()
    out: list[str] = []
    skip = False
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("## "):
            skip = s[3:].lower().startswith("rag reasons")
            if skip:
                continue
            title = s[3:]
            m = re.search(r"\s*(\(.*\))\s*$", title)
            tail = f" {m.group(1)}" if m else ""
            if title.lower() == "rag" and heads.get("RAG"):
                line = f"## {heads['RAG']}"
            elif title.lower().startswith("key accomplishments") and heads.get("Key accomplishments"):
                line = f"## {heads['Key accomplishments']}{tail}"
            elif title.lower().startswith("planned for next") and heads.get("Planned for next week"):
                line = f"## {heads['Planned for next week']}{tail}"
        elif skip:
            continue
        elif s.startswith("### "):
            title = s[4:]
            if title.lower() == "miscellaneous" and heads.get("Miscellaneous"):
                line = f"### {heads['Miscellaneous']}"
            elif title.lower().startswith("dependency on") and heads.get("Dependency"):
                line = f"### {heads['Dependency'].format(client=client)}"
        else:
            m = re.match(r"(\s*(?:Overall|Scope|Schedule)\s*:\s*)(\w+(?:/\w+)?)\s*$", line, re.I)
            if m and m.group(2).lower() in {k.lower() for k in ("green", "amber", "red", "n/a")}:
                word = next((k for k in ("Green", "Amber", "Red", "N/A") if k.lower() == m.group(2).lower()), m.group(2))
                line = f"{m.group(1)}{labels.get(word, word)}"
        out.append(line)
    return "\n".join(out).rstrip("\n") + "\n"


def render_report_cmd(a) -> int:
    mapping = load_report_mapping()
    if mapping is None:
        print(f"ERROR no report mapping ({REPORT_MAPPING_REL}); the standard report format is in use", file=sys.stderr)
        return 1
    src = Path(a.report)
    suffix = mapping.get("outputSuffix") or "custom"
    dst = Path(a.out) if a.out else src.with_name(f"{src.stem}-{suffix}{src.suffix}")
    dst.write_text(render_report(src.read_text(encoding="utf-8"), mapping), encoding="utf-8")
    print(f"wrote {dst}")
    return 0
