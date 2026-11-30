#!/usr/bin/env python3
"""Fill the weekly status slide from a Markdown report.

Usage:
  python fill_weekly_pptx.py --report report.md [--out weekly-status.pptx] [--template my.pptx] [--project-name "Name"]

Template choice (first that exists): --template; the workspace template (config paths.pptTemplate,
default plan/formats/weekly-template.pptx); the bundled EPAM-branded default (templates/weekly-template.pptx).
--out defaults to the report path with .pptx. --project-name defaults to project.name in the config.

The template slide is never changed in layout: only the title, the RAG tiles, the two column
date labels and the two body text boxes are rewritten, reusing the template's own
paragraph formatting. Requires: pip install python-pptx
"""
import argparse, copy, re, sys
from pathlib import Path
from pptx import Presentation
from pptx.util import Emu

HERE = Path(__file__).resolve().parent
BUNDLED_TEMPLATE = HERE.parent / 'templates' / 'weekly-template.pptx'

NS = {'a': 'http://schemas.openxmlformats.org/drawingml/2006/main'}
A = '{%s}' % NS['a']

# RAG colours: (pill/oval fill, text colour). Green and Amber are read from the template design.
RAG = {
    'green': ('2CD094', '2CD094', 'Green'),
    'amber': ('F5B400', 'FBC00E', 'Amber'),
    'red':   ('E5484D', 'E5484D', 'Red'),
    'n/a':   ('8A94A6', '8A94A6', 'N/A'),
}

# ---------- parse markdown ----------
def parse_report(path):
    rag, left, right = {}, [], []
    lh = rh = None
    section = None
    cur = None
    for raw in open(path, encoding='utf-8'):
        line = raw.rstrip('\n')
        s = line.strip()
        if s.startswith('## '):
            h = s[3:].strip()
            cur = None
            if h.lower() == 'rag':
                section = 'rag'
            elif h.lower().startswith('key accomplishments'):
                section = 'left'
                m = re.search(r'\((.*)\)\s*$', h)
                lh = m.group(1).strip() if m else None
            elif h.lower().startswith('planned for next'):
                section = 'right'
                m = re.search(r'\((.*)\)\s*$', h)
                rh = m.group(1).strip() if m else None
            else:
                section = None          # RAG reasons, notes, etc. are ignored
            continue
        if section is None or not s or s == '---':
            continue
        if section == 'rag':
            m = re.match(r'(overall|scope|schedule)\s*:\s*(\w+(?:/\w+)?)', s, re.I)
            if m:
                key, val = m.group(1).lower(), m.group(2).lower()
                if val not in RAG:
                    sys.exit("Unknown RAG value '%s' for %s (use Green, Amber, Red or N/A)" % (val, key))
                rag[key] = val
        else:
            target = left if section == 'left' else right
            if s.startswith('### '):
                cur = {'heading': s[4:].strip(), 'bullets': []}
                target.append(cur)
            elif s.startswith(('- ', '* ')):
                if cur is None:
                    sys.exit('Bullet before any ### heading: ' + s)
                cur['bullets'].append(s[2:].strip())
    for k in ('overall', 'scope', 'schedule'):
        if k not in rag:
            sys.exit('Missing RAG value: ' + k)
    if not left or not right:
        sys.exit('Report needs both "Key accomplishments" and "Planned for next week" sections')
    return rag, (lh, left), (rh, right)

# ---------- find shapes ----------
def walk(shapes):
    for sh in shapes:
        yield sh
        if sh.shape_type == 6:
            yield from walk(sh.shapes)

def find_shapes_mapped(slide, mp):
    """Shapes by id from a mapping file (see dl_pptmap.py); no heuristics."""
    by_id = {s.shape_id: s for s in walk(slide.shapes)}
    def get(i, what):
        if i not in by_id:
            sys.exit('Mapping refers to shape id %s (%s) that is not on the slide; re-run dl_map.py ppt-propose' % (i, what))
        return by_id[i]
    tiles = {k: (get(t['value'], k + ' value'), get(t['pill'], k + ' pill'), get(t['oval'], k + ' oval')) for k, t in mp['tiles'].items()}
    heads = [get(mp['headers']['left'], 'left header'), get(mp['headers']['right'], 'right header')]
    bodies = [get(mp['bodies']['left'], 'left body'), get(mp['bodies']['right'], 'right body')]
    return tiles, heads, bodies

def load_ppt_mapping(origin):
    """A mapping applies to the DM's own template (workspace or given), never to the bundled default."""
    if origin == 'bundled default':
        return None
    try:
        sys.path.insert(0, str(HERE))
        import json, dl_common as mc
        p = mc.ROOT / mc.path_rel('pptMapping')
        return json.loads(p.read_text(encoding='utf-8')) if p.is_file() else None
    except Exception:
        return None

def find_shapes(slide):
    allsh = list(walk(slide.shapes))
    texts = [s for s in allsh if s.has_text_frame and not s.is_placeholder]
    vals = sorted([s for s in texts if s.text_frame.text.strip().lower() in ('green', 'amber', 'red', 'n/a')], key=lambda s: s.left)
    labs = sorted([s for s in texts if s.text_frame.text.strip().lower() in ('overall', 'scope', 'schedule')], key=lambda s: s.left)
    ovals = sorted([s for s in allsh if s.shape_type == 1 and 'ellipse' in s._element.xml[:1500]], key=lambda s: s.left)
    pills = sorted([s for s in allsh if s.shape_type == 1 and 'roundRect' in s._element.xml[:1500] and s.height < 400000], key=lambda s: s.left)
    if not (len(vals) == len(labs) == len(ovals) == len(pills) == 3):
        sys.exit('Could not find the 3 RAG tiles in the template (found %d/%d/%d/%d)' % (len(vals), len(labs), len(ovals), len(pills)))
    heads = [s for s in texts if re.match(r'(Key accomplishments|Planned for next)', s.text_frame.text.strip())]
    heads.sort(key=lambda s: s.left)
    bodies = [s for s in texts if len(s.text_frame.paragraphs) >= 5]
    bodies.sort(key=lambda s: s.left)
    if len(heads) != 2 or len(bodies) != 2:
        sys.exit('Could not find the two column headers / bodies in the template')
    return {x.text_frame.text.strip().lower(): (v, p, o) for x, v, p, o in zip(labs, vals, pills, ovals)}, heads, bodies

# ---------- edit helpers ----------
def set_rag(tile, key):
    val, pill, oval = tile
    fill, txt, word = RAG[key]
    for shp, color in ((pill, fill), (oval, fill)):
        clr = shp._element.find('.//' + A + 'solidFill/' + A + 'srgbClr')
        clr.set('val', color)
    r = val.text_frame.paragraphs[0].runs[0]
    r._r.find('.//' + A + 'solidFill/' + A + 'srgbClr').set('val', txt)
    r.text = word
    for extra in val.text_frame.paragraphs[0].runs[1:]:
        extra._r.getparent().remove(extra._r)

def set_header(head, date_text):
    runs = head.text_frame.paragraphs[0].runs
    if date_text:
        runs[1].text = ' (' + date_text + ')'
        for extra in runs[2:]:
            extra._r.getparent().remove(extra._r)

def para_text(p_el, text):
    runs = p_el.findall(A + 'r')
    for extra in runs[1:]:
        p_el.remove(extra)
    r = runs[0]
    r.find(A + 't').text = text
    rpr = r.find(A + 'rPr')
    if rpr is not None and 'err' in rpr.attrib:
        del rpr.attrib['err']

def fill_body(body, groups):
    tx = body.text_frame._txBody
    paras = tx.findall(A + 'p')
    heading_first = paras[0]
    bullet = next(p for p in paras if p.find(A + 'pPr') is not None and p.find(A + 'pPr').get('lvl') == '1')
    heading_next = next((p for p in paras[1:] if p.find(A + 'pPr') is not None and p.find(A + 'pPr').get('lvl') is None), None)
    if heading_next is None:
        heading_next = copy.deepcopy(heading_first)
        ppr = heading_next.find(A + 'pPr')
        bef = ppr.find(A + 'spcBef')
        if bef is None:
            bef = ppr.makeelement(A + 'spcBef', {})
            ppr.insert(0, bef)
        for c in list(bef): bef.remove(c)
        bef.append(bef.makeelement(A + 'spcPts', {'val': '800'}))
    protos = (copy.deepcopy(heading_first), copy.deepcopy(heading_next), copy.deepcopy(bullet))
    for p in paras:
        tx.remove(p)
    for i, g in enumerate(groups):
        h = copy.deepcopy(protos[0] if i == 0 else protos[1])
        para_text(h, g['heading']); tx.append(h)
        for b in g['bullets']:
            bp = copy.deepcopy(protos[2]); para_text(bp, b); tx.append(bp)

def est_fill(body, groups):
    """Rough fit estimate: share of the text box height used (Calibri ~0.45 em per character)."""
    width_in = body.width / 914400.0
    total_pt = 0.0
    for i, g in enumerate(groups):
        cpl = max(10, int((width_in) / (0.45 * 14 / 72)))
        lines = max(1, -(-len(g['heading']) // cpl))
        total_pt += lines * 14 * 1.2 + 6 + (8 if i else 0)
        for b in g['bullets']:
            cpl = max(10, int((width_in - 0.19) / (0.45 * 12 / 72)))
            lines = max(1, -(-len(b) // cpl))
            total_pt += lines * 12 * 1.2 + 4
    return total_pt / (body.height / 12700.0)

def resolve_template(given):
    """Return (path, origin). Origin is one of: given, workspace, bundled default."""
    if given:
        return Path(given), 'given'
    try:
        sys.path.insert(0, str(HERE))
        import dl_common as mc
        ws = mc.ROOT / mc.path_rel('pptTemplate')
        if ws.is_file():
            return ws, 'workspace'
    except Exception:
        pass  # no workspace config: fall back to the bundled default
    return BUNDLED_TEMPLATE, 'bundled default'

def project_name_from_config():
    try:
        sys.path.insert(0, str(HERE))
        import dl_common as mc
        return (mc.cfg().get('project', {}).get('name') or '').strip() or None
    except Exception:
        return None

def set_title(slide, name):
    """Put the project name in the first run of the main title (the placeholder with two or more runs)."""
    if not name:
        return False
    for sh in slide.shapes:
        if sh.is_placeholder and sh.has_text_frame:
            runs = sh.text_frame.paragraphs[0].runs
            if len(runs) >= 2:
                runs[0].text = name
                return True
    return False

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--template'); ap.add_argument('--report', required=True); ap.add_argument('--out')
    ap.add_argument('--project-name')
    a = ap.parse_args()
    tpl, origin = resolve_template(a.template)
    if not tpl.is_file():
        sys.exit('Template not found: %s' % tpl)
    out = a.out or str(Path(a.report).with_suffix('.pptx'))
    rag, (lh, left), (rh, right) = parse_report(a.report)
    prs = Presentation(str(tpl))
    slide = prs.slides[0]
    print('Template: %s (%s)' % (tpl, origin))
    titled = set_title(slide, a.project_name or project_name_from_config())
    mp = load_ppt_mapping(origin)
    tiles, heads, bodies = find_shapes_mapped(slide, mp) if mp else find_shapes(slide)
    if mp:
        print('Mapping: shape ids from the workspace mapping file')
    for k in ('overall', 'scope', 'schedule'):
        set_rag(tiles[k], rag[k])
    set_header(heads[0], lh); set_header(heads[1], rh)
    fill_body(bodies[0], left); fill_body(bodies[1], right)
    prs.save(out)
    for name, body, groups in (('Accomplishments', bodies[0], left), ('Planned', bodies[1], right)):
        f = est_fill(body, groups)
        flag = 'OVERFLOW LIKELY: shorten text' if f > 1.0 else ('tight' if f > 0.92 else 'ok')
        print('%-16s ~%3d%% of the box used (%s)' % (name, f * 100, flag))
    print('Saved', out)
    if not titled:
        print('note: title left as in the template (no project name given or no two-run title found)')

if __name__ == '__main__':
    main()
