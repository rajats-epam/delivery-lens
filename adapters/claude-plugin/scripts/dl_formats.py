"""Field mapping between a delivery manager's own files and Delivery Lens' standard (canonical) files.

The scripts keep working on the canonical Markdown files (plan/wbs-working.md, logs/actions.md).
A mapping file per artefact (plan/formats/<artefact>.mapping.json) says how the DM's own file
(Excel, CSV or a Markdown table) lines up with the canonical fields. Two sync directions:

  import  DM file  -> canonical file   (new and changed rows, matched by the key column)
  export  canonical -> DM file         (updates only mapped cells, in place; keeps layout and extra columns)

No model calls. Excel needs the optional `openpyxl` package.
"""

from __future__ import annotations

import csv
import difflib
import hashlib
import io
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

import dl_common as mc

# ---------------------------------------------------------------- canonical schemas

CANON: dict[str, dict] = {
    "wbs": {
        "label": "Work breakdown structure",
        "live": "wbsWorking",
        "section": "Work items",
        "key": "ID",
        "fields": ["ID", "Work item", "Workstream", "Owner", "Plan week", "Start", "End", "Status", "x of y",
                   "Evidence", "Dependency", "Notes", "Last updated"],
        "required": ["ID", "Work item", "Status"],
        "dates": ["Start", "End", "Last updated"],
        "dateYear": False,
        "enums": {"Status": ["Not started", "In progress", "Done", "Blocked", "To confirm", "Planned"]},
        "defaults": {"Status": "Not started", "x of y": "—", "Plan week": "—", "Start": "—", "End": "TBD",
                     "Evidence": "—", "Dependency": "—", "Notes": "—", "Workstream": "—", "Owner": "Unowned",
                     "Last updated": "—"},
        "idPattern": r"WS\d+\.\d+",
        "idPrefix": "WS",
    },
    "actions": {
        "label": "Action log",
        "live": "actions",
        "section": None,
        "key": "ID",
        "fields": ["ID", "Action", "Owner", "Side", "Audience", "Raised", "Due", "Status", "Track", "WBS", "Closed",
                   "Source", "Notes"],
        "required": ["ID", "Action", "Owner", "Status"],
        "dates": ["Raised", "Due", "Closed"],
        "dateYear": True,
        "enums": {"Status": ["Open", "In progress", "Done", "Dropped"], "Audience": ["internal", "client"]},
        "defaults": {"Status": "Open", "Audience": "internal", "Track": "—", "WBS": "—", "Closed": "—",
                     "Source": "—", "Notes": "", "Raised": "—", "Due": "—"},
        "idPattern": r"ACT-\d{3}",
        "idPrefix": "ACT-",
    },
}

SYNONYMS: dict[str, dict[str, list[str]]] = {
    "wbs": {
        "ID": ["id", "task id", "wbs", "wbs id", "wbs no", "ref", "reference", "key", "no", "number", "code", "#"],
        "Work item": ["work item", "task", "task name", "activity", "deliverable", "item", "name", "title", "summary", "description"],
        "Workstream": ["workstream", "work stream", "stream", "track", "phase", "work package", "workpackage", "module", "area", "epic"],
        "Owner": ["owner", "lead", "assignee", "assigned to", "responsible", "resource", "dri", "task owner"],
        "Plan week": ["plan week", "week", "wk", "baseline week", "planned week", "sprint"],
        "Start": ["start", "start date", "begin", "planned start"],
        "End": ["end", "end date", "finish", "due", "due date", "target date", "planned end", "forecast end"],
        "Status": ["status", "state", "task status", "progress status"],
        "x of y": ["x of y", "progress", "complete", "completed", "deliverables done"],
        "Evidence": ["evidence", "proof", "completion evidence"],
        "Dependency": ["dependency", "dependencies", "depends on", "blocked by", "predecessor", "predecessors"],
        "Notes": ["notes", "comments", "comment", "remarks", "latest update", "update", "commentary"],
        "Last updated": ["last updated", "updated", "last update", "modified", "last modified", "as of"],
    },
    "actions": {
        "ID": ["id", "action id", "ref", "reference", "no", "number", "key", "#"],
        "Action": ["action", "action item", "task", "description", "item", "summary"],
        "Owner": ["owner", "assignee", "assigned to", "responsible", "who", "lead"],
        "Side": ["side", "org", "organisation", "organization", "party"],
        "Audience": ["audience", "visibility"],
        "Raised": ["raised", "raised on", "created", "date raised", "opened", "logged"],
        "Due": ["due", "due date", "deadline", "target", "target date", "by when"],
        "Status": ["status", "state"],
        "Track": ["track", "stream", "workstream"],
        "WBS": ["wbs", "work item", "wbs ref", "linked task"],
        "Closed": ["closed", "closed on", "date closed", "completed on", "done on"],
        "Source": ["source", "origin", "meeting"],
        "Notes": ["notes", "comments", "comment", "remarks", "update", "latest update"],
    },
}

STATUS_KEYWORDS = [
    (r"not\s*started|to\s*do|todo|backlog|new|planned|open|pending|queued", "open-ish"),
    (r"block|hold|stuck|impeded", "Blocked"),
    (r"confirm|tbc|tbd|unclear", "To confirm"),
    (r"progress|wip|ongoing|started|active|working|underway", "In progress"),
    (r"done|complete|closed|finished|delivered|accepted", "Done"),
    (r"drop|cancel|withdrawn|abandon", "Dropped"),
]

# ---------------------------------------------------------------- mapping files


class FormatError(Exception):
    pass


def mapping_path(artefact: str) -> Path:
    return mc.ROOT / "plan" / "formats" / f"{artefact}.mapping.json"


def load_mapping(artefact: str) -> dict | None:
    p = mapping_path(artefact)
    if not p.is_file():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def validate_mapping(artefact: str, m: dict) -> tuple[list[str], list[str]]:
    errs: list[str] = []
    warns: list[str] = []
    if artefact not in CANON:
        return [f"unknown artefact {artefact!r} (known: {', '.join(CANON)})"], warns
    schema = CANON[artefact]
    src = m.get("source") or {}
    if src.get("format") not in ("md", "csv", "xlsx"):
        errs.append("source.format must be md, csv or xlsx")
    if not src.get("path"):
        errs.append("source.path is required")
    fields = m.get("fields") or {}
    for f in fields:
        if f not in schema["fields"]:
            errs.append(f"fields: {f!r} is not a canonical field ({', '.join(schema['fields'])})")
    key = schema["key"]
    if key not in fields and not m.get("generateIds"):
        errs.append(f"the key field {key!r} must be mapped (or set generateIds: true)")
    for f in schema["required"]:
        if f not in fields and f != key:
            warns.append(f"required field {f!r} is not mapped: new rows get a default, existing rows are never blanked")
    seen: dict[str, str] = {}
    for f, h in fields.items():
        if h in seen:
            errs.append(f"column {h!r} is mapped to both {seen[h]!r} and {f!r}")
        seen[h] = f
    for f, vm in (m.get("valueMaps") or {}).items():
        enum = schema["enums"].get(f)
        if enum is None:
            errs.append(f"valueMaps: {f!r} has no fixed value list")
            continue
        for canon in vm:
            if canon not in enum:
                errs.append(f"valueMaps.{f}: {canon!r} is not one of {enum}")
    fmt = m.get("dateFormat")
    if fmt:
        try:
            datetime(2026, 1, 2).strftime(fmt)
        except Exception:
            errs.append(f"dateFormat {fmt!r} is not a valid strftime pattern")
    return errs, warns


# ---------------------------------------------------------------- value transforms


def _norm(s: Any) -> str:
    return re.sub(r"\s+", " ", str(s if s is not None else "")).strip()


def _num_text(v: Any) -> str:
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


class Transformer:
    """Converts values between the canonical form and the DM's form for one artefact."""

    def __init__(self, artefact: str, mapping: dict):
        self.art = artefact
        self.schema = CANON[artefact]
        self.m = mapping
        self.es = mc.load_thresholds()["engagementStartDate"]
        self.datefmt = mapping.get("dateFormat")
        self.prefix = mapping.get("idPrefix", "")
        self.pad = int(mapping.get("idPad") or 0)
        self.vmap = mapping.get("valueMaps") or {}
        self.warnings: list[str] = []

    # --- theirs -> canonical
    def to_canon(self, field: str, v: Any) -> str:
        if v is None:
            return ""
        if field in self.schema["dates"]:
            return self._date_to_canon(v)
        s = _num_text(v) if isinstance(v, (int, float)) else _norm(v)
        if field == self.schema["key"] and s:
            if self.pad and s.isdigit():
                s = s.zfill(self.pad)
            return s if (not self.prefix or s.upper().startswith(self.prefix.upper())) else f"{self.prefix}{s}"
        if field in self.vmap:
            inv = {_norm(t).lower(): c for c, t in self.vmap[field].items()}
            if s.lower() in inv:
                return inv[s.lower()]
            if s and s not in self.schema["enums"].get(field, []):
                self.warnings.append(f"{field}: value {s!r} is not in valueMaps; kept as written")
        return s

    def _date_to_canon(self, v: Any) -> str:
        if isinstance(v, datetime):
            v = v.date()
        if isinstance(v, date):
            return mc.fmt_dd_mon(v, with_year=self.schema["dateYear"])
        s = _norm(v)
        if mc.is_no_value(s):
            return s
        if self.datefmt:
            try:
                return mc.fmt_dd_mon(datetime.strptime(s, self.datefmt).date(), with_year=self.schema["dateYear"])
            except ValueError:
                pass
        d = mc.parse_date(s, self.es, search=False)
        if d:
            return mc.fmt_dd_mon(d, with_year=self.schema["dateYear"])
        return s

    # --- canonical -> theirs
    def to_theirs(self, field: str, v: str, *, want_date_obj: bool = False) -> Any:
        s = _norm(v)
        if field in self.schema["dates"]:
            d = mc.parse_date(s, self.es, search=False) if s else None
            if d is None:
                return s
            if want_date_obj:
                return datetime(d.year, d.month, d.day)
            return d.strftime(self.datefmt) if self.datefmt else mc.fmt_dd_mon(d, with_year=self.schema["dateYear"])
        if field == self.schema["key"] and self.prefix and s.upper().startswith(self.prefix.upper()):
            s = s[len(self.prefix):]
            return s.lstrip("0") or "0" if (self.pad and s.isdigit()) else s
        if field in self.vmap and s in self.vmap[field]:
            return self.vmap[field][s]
        return s


# ---------------------------------------------------------------- backends (read and write tables in place)


@dataclass
class Table:
    headers: list[str]
    rows: list[dict[str, Any]]


class Backend:
    path: Path

    def read(self) -> Table:  # pragma: no cover - interface
        raise NotImplementedError

    def write(self, updates: dict[int, dict[str, Any]], appends: list[dict[str, Any]], new_columns: list[str]) -> None:
        """updates: row index (0-based in Table.rows) -> {header: value}; appends: new rows; new_columns: headers to add."""
        raise NotImplementedError


def _md_esc(s: Any) -> str:
    return _norm(s).replace("|", "\\|") if s is not None else ""


def _md_unesc(s: str) -> str:
    return s.replace("\\|", "|")


class MdBackend(Backend):
    def __init__(self, path: Path, section: str | None = None):
        self.path = path
        self.section = section

    def _locate(self, lines: list[str]) -> tuple[int, int]:
        start = 0
        if self.section:
            pat = re.compile(rf"^##\s*{re.escape(self.section)}\s*$", re.I)
            idx = next((i for i, ln in enumerate(lines) if pat.match(ln.strip())), None)
            if idx is None:
                raise FormatError(f"{self.path}: section '## {self.section}' not found")
            start = idx
        for i in range(start, len(lines) - 1):
            if lines[i].strip().startswith("|") and re.match(r"^\|?\s*:?-{2,}", lines[i + 1].strip()):
                end = i + 2
                while end < len(lines) and lines[end].strip().startswith("|"):
                    end += 1
                return i, end
        raise FormatError(f"{self.path}: no Markdown table found" + (f" under '## {self.section}'" if self.section else ""))

    def read(self) -> Table:
        lines = self.path.read_text(encoding="utf-8").splitlines()
        h, end = self._locate(lines)
        headers = [_md_unesc(c) for c in mc.split_row(lines[h])]
        rows = []
        for ln in lines[h + 2:end]:
            cells = [_md_unesc(c) for c in mc.split_row(ln)]
            cells += [""] * (len(headers) - len(cells))
            rows.append(dict(zip(headers, cells)))
        return Table(headers, rows)

    def write(self, updates, appends, new_columns):
        lines = self.path.read_text(encoding="utf-8").splitlines()
        h, end = self._locate(lines)
        headers = [_md_unesc(c) for c in mc.split_row(lines[h])]
        rows = []
        for ln in lines[h + 2:end]:
            cells = [_md_unesc(c) for c in mc.split_row(ln)]
            cells += [""] * (len(headers) - len(cells))
            rows.append(dict(zip(headers, cells)))
        for c in new_columns:
            if c not in headers:
                headers.append(c)
                for r in rows:
                    r[c] = ""
        for i, up in updates.items():
            rows[i].update(up)
        for a in appends:
            rows.append({c: a.get(c, "") for c in headers})
        out = ["| " + " | ".join(_md_esc(c) for c in headers) + " |", "|" + "---|" * len(headers)]
        out += ["| " + " | ".join(_md_esc(r.get(c, "")) for c in headers) + " |" for r in rows]
        lines[h:end] = out
        self.path.write_text("\n".join(lines) + "\n", encoding="utf-8")


class CsvBackend(Backend):
    def __init__(self, path: Path):
        self.path = path

    def _dialect(self, text: str):
        try:
            return csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
        except csv.Error:
            return csv.excel

    def read(self) -> Table:
        text = self.path.read_text(encoding="utf-8-sig")
        rd = csv.DictReader(io.StringIO(text), dialect=self._dialect(text))
        rows = [dict(r) for r in rd]
        return Table(list(rd.fieldnames or []), rows)

    def write(self, updates, appends, new_columns):
        text = self.path.read_text(encoding="utf-8-sig")
        dialect = self._dialect(text)
        t = self.read()
        headers = list(t.headers) + [c for c in new_columns if c not in t.headers]
        rows = t.rows
        for i, up in updates.items():
            rows[i].update(up)
        rows += [dict(a) for a in appends]
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=headers, dialect=dialect, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({c: ("" if r.get(c) is None else r.get(c)) for c in headers})
        self.path.write_text(buf.getvalue(), encoding="utf-8")


class XlsxBackend(Backend):
    def __init__(self, path: Path, sheet: str | None = None, header_row: int = 1):
        self.path = path
        self.sheet = sheet
        self.header_row = int(header_row or 1)
        self.skipped: list[str] = []  # cells not written because they hold a formula

    @staticmethod
    def _openpyxl():
        try:
            import openpyxl  # noqa: WPS433
        except ImportError as e:  # pragma: no cover
            raise FormatError("Excel files need the optional package: pip install openpyxl") from e
        return openpyxl

    def _ws(self, wb):
        if self.sheet:
            if self.sheet not in wb.sheetnames:
                raise FormatError(f"{self.path.name}: sheet {self.sheet!r} not found (sheets: {', '.join(wb.sheetnames)})")
            return wb[self.sheet]
        return wb[wb.sheetnames[0]]

    def read(self) -> Table:
        wb = self._openpyxl().load_workbook(self.path, data_only=True)
        ws = self._ws(wb)
        headers = [_norm(c.value) for c in ws[self.header_row]]
        while headers and not headers[-1]:
            headers.pop()
        rows = []
        for r in ws.iter_rows(min_row=self.header_row + 1, max_col=len(headers), values_only=True):
            if all(v is None or _norm(v) == "" for v in r):
                continue
            rows.append(dict(zip(headers, r)))
        return Table(headers, rows)

    def _data_rows(self, ws, ncols):
        """Sheet row numbers of the non-empty data rows, in the same order as read()."""
        out = []
        for n in range(self.header_row + 1, ws.max_row + 1):
            vals = [ws.cell(row=n, column=c).value for c in range(1, ncols + 1)]
            if all(v is None or _norm(v) == "" for v in vals):
                continue
            out.append(n)
        return out

    def write(self, updates, appends, new_columns):
        from copy import copy

        openpyxl = self._openpyxl()
        wb = openpyxl.load_workbook(self.path)  # formulas kept; only mapped cells are touched
        ws = self._ws(wb)
        headers = [_norm(c.value) for c in ws[self.header_row]]
        while headers and not headers[-1]:
            headers.pop()
        for c in new_columns:
            if c not in headers:
                headers.append(c)
                ws.cell(row=self.header_row, column=len(headers), value=c)
        col = {h: i + 1 for i, h in enumerate(headers)}
        rownums = self._data_rows(ws, len(headers))

        def put(cell, value):
            if cell.data_type == "f":
                self.skipped.append(cell.coordinate)
                return
            if isinstance(value, datetime) and not (cell.is_date or cell.number_format not in ("General", "@")):
                cell.number_format = "dd mmm yyyy"
            cell.value = value

        for i, up in updates.items():
            for h, v in up.items():
                put(ws.cell(row=rownums[i], column=col[h]), v)
        last = rownums[-1] if rownums else self.header_row
        for a in appends:
            last += 1
            for h, v in a.items():
                if h in col:
                    cell = ws.cell(row=last, column=col[h])
                    src = ws.cell(row=last - 1, column=col[h]) if last - 1 > self.header_row else None
                    if src is not None and src.has_style:
                        cell._style = copy(src._style)
                    put(cell, v)
        wb.save(self.path)


def backend_for(source: dict, root: Path | None = None) -> Backend:
    root = root or mc.ROOT
    path = root / source["path"]
    if not path.is_file():
        raise FormatError(f"source file not found: {source['path']}")
    fmt = source["format"]
    if fmt == "md":
        return MdBackend(path, source.get("section"))
    if fmt == "csv":
        return CsvBackend(path)
    if fmt == "xlsx":
        return XlsxBackend(path, source.get("sheet"), source.get("headerRow", 1))
    raise FormatError(f"unsupported format {fmt!r}")


def canonical_backend(artefact: str) -> Backend:
    schema = CANON[artefact]
    return MdBackend(mc.ROOT / mc.path_rel(schema["live"]), schema["section"])


def detect_format(path: Path) -> str:
    return {".xlsx": "xlsx", ".xlsm": "xlsx", ".csv": "csv", ".md": "md", ".markdown": "md"}.get(path.suffix.lower(), "")


# ---------------------------------------------------------------- sync (import / export)


@dataclass
class Change:
    key: str
    kind: str  # new | update
    fields: dict[str, tuple[str, str]] = field(default_factory=dict)  # field -> (old, new)


@dataclass
class SyncResult:
    direction: str
    artefact: str
    changes: list[Change] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    unchanged: int = 0
    applied: bool = False

    def lines(self) -> list[str]:
        out = [f"{self.direction} {self.artefact}: {sum(c.kind == 'new' for c in self.changes)} new, "
               f"{sum(c.kind == 'update' for c in self.changes)} changed, {self.unchanged} unchanged"
               + (" (applied)" if self.applied else " (dry-run: nothing written)")]
        for c in self.changes:
            if c.kind == "new":
                out.append(f"  + {c.key}")
            else:
                out.append(f"  ~ {c.key}: " + "; ".join(f"{f}: {a!r} -> {b!r}" for f, (a, b) in c.fields.items()))
        out += [f"  WARN {w}" for w in self.warnings]
        return out


def _same(a: Any, b: Any) -> bool:
    """Equal after whitespace normalising; blank and '—'/'TBD'-style placeholders count as the same."""
    x, y = _norm(a), _norm(b)
    return x == y or (mc.is_no_value(x) and mc.is_no_value(y))


def _key_of(row: dict, header: str) -> str:
    return _norm(row.get(header))


def _assign_ids(art: str, rows: list[dict], key: str, existing: set[str]) -> None:
    """Fill blank keys. WBS: WS<workstream index>.<n>; actions: next ACT-nnn."""
    schema = CANON[art]
    if art == "actions":
        nums = [int(m.group(1)) for k in existing if (m := re.fullmatch(r"ACT-(\d{3})", k))]
        n = max(nums or [0])
        for r in rows:
            if not _norm(r.get(key)):
                n += 1
                r[key] = f"ACT-{n:03d}"
        return
    streams: dict[str, int] = {}
    counts: dict[int, int] = {}
    for k in existing:
        m = re.fullmatch(r"WS(\d+)\.(\d+)", k)
        if m:
            counts[int(m.group(1))] = max(counts.get(int(m.group(1)), 0), int(m.group(2)))
    for r in rows:
        if _norm(r.get(key)):
            continue
        ws = _norm(r.get("Workstream")) or "—"
        if ws not in streams:
            streams[ws] = max(list(streams.values()) + list(counts) + [0]) + 1
        idx = streams[ws]
        counts[idx] = counts.get(idx, 0) + 1
        r[key] = f"WS{idx}.{counts[idx]}"


CONFLICT = "\x00conflict"  # snapshot marker: both sides changed this field since the last sync


def sync_import(artefact: str, apply: bool = False, as_baseline: bool = False) -> SyncResult:
    """DM file -> canonical file.

    Per field, using the snapshot from the last sync: the DM's value is applied only if the DM changed it and the
    canonical value did not move; if both changed it is a conflict (nothing overwritten, flagged). With no snapshot
    (first import) the DM's file wins, so review the dry run first.
    """
    m = load_mapping(artefact)
    if m is None:
        raise FormatError(f"no mapping for {artefact}: {mapping_path(artefact).relative_to(mc.ROOT)} not found")
    errs, _ = validate_mapping(artefact, m)
    if errs:
        raise FormatError("mapping is invalid: " + "; ".join(errs))
    schema = CANON[artefact]
    key = schema["key"]
    tr = Transformer(artefact, m)
    their_backend = backend_for(m["source"])
    theirs = their_backend.read()
    canon_b = canonical_backend(artefact)
    canon = canon_b.read()
    canon_idx = {_key_of(r, key): i for i, r in enumerate(canon.rows)}
    snaps = _load_state().get(artefact, {}).get("rows", {})
    fields = m["fields"]
    today = mc.fmt_dd_mon(date.today(), with_year=schema["dateYear"])
    res = SyncResult("import", artefact)
    converted: list[dict[str, str]] = []
    for r in theirs.rows:
        converted.append({f: tr.to_canon(f, r.get(h)) for f, h in fields.items() if h in theirs.headers})
    if m.get("generateIds"):
        _assign_ids(artefact, converted, key, set(canon_idx))
    updates: dict[int, dict[str, str]] = {}
    appends: list[dict[str, str]] = []
    snap_new: dict[str, dict[str, str]] = {}
    for n, row in enumerate(converted, 1):
        k = row.get(key, "")
        if not k:
            res.warnings.append(f"row {n} in the DM file has no {key}: skipped")
            continue
        if not re.fullmatch(schema["idPattern"], k):
            res.warnings.append(f"{k}: does not look like a canonical id ({schema['idPattern']}); set idPrefix in the mapping")
        if k in canon_idx:
            cur = canon.rows[canon_idx[k]]
            snap = snaps.get(k)
            diff: dict[str, tuple[str, str]] = {}
            agreed: dict[str, str] = {}
            for f, v in row.items():
                if f == key:
                    continue
                c = cur.get(f, "")
                if _same(c, v):
                    agreed[f] = _norm(c)
                    continue
                if v == "" and _norm(c):
                    continue  # never blank a canonical value from an empty DM cell
                sv = snap.get(f) if snap else None
                if snap is None or f not in snap:
                    diff[f] = (c, v)                       # seed: the DM file wins on first import
                elif sv == CONFLICT:
                    res.warnings.append(f"{k}.{f}: unresolved conflict (DM {v!r} vs canonical {_norm(c)!r}); edit one side to match")
                elif _same(v, sv):
                    pass                                    # DM unchanged: canonical is newer, export will carry it
                elif _same(c, sv):
                    diff[f] = (c, v)                       # only the DM changed it
                else:
                    agreed[f] = CONFLICT
                    res.warnings.append(f"{k}.{f}: conflict, both changed since the last sync (DM {v!r} vs canonical {_norm(c)!r}); kept canonical")
            for f, (c, v) in diff.items():
                agreed[f] = v
            if diff:
                extra = _import_touch(artefact, cur, diff, fields, today)
                updates[canon_idx[k]] = {f: b for f, (a, b) in diff.items()} | extra
                res.changes.append(Change(k, "update", diff))
            else:
                res.unchanged += 1
            snap_new[k] = agreed
        else:
            new = {f: schema["defaults"].get(f, "") for f in schema["fields"]}
            new.update({f: v for f, v in row.items() if v != ""})
            _import_defaults(artefact, new, fields, today)
            if artefact == "actions" and "Side" not in fields and not new.get("Side"):
                new["Side"] = mc.infer_side(new.get("Owner", ""), mc.load_thresholds()) or mc.side_internal()
            appends.append(new)
            res.changes.append(Change(k, "new", {f: ("", v) for f, v in new.items() if v}))
            snap_new[k] = {f: _norm(new.get(f)) for f in fields}
    res.warnings += sorted(set(tr.warnings))
    gone = [k for k in canon_idx if k not in {c.get(key) for c in converted}]
    if gone and converted:
        res.warnings.append(f"{len(gone)} canonical row(s) are not in the DM file and were kept: {', '.join(gone[:5])}{'…' if len(gone) > 5 else ''}")
    id_header = fields.get(key)
    gen_updates: dict[int, dict[str, Any]] = {}
    if m.get("generateIds") and id_header:
        for i, (r, row) in enumerate(zip(theirs.rows, converted)):
            if id_header not in theirs.headers or not _norm(r.get(id_header)):
                if row.get(key):
                    gen_updates[i] = {id_header: tr.to_theirs(key, row[key])}
        if gen_updates:
            res.warnings.append(f"{len(gen_updates)} generated id(s) {'were' if apply else 'would be'} written to column {id_header!r} of the DM file")
    if apply:
        if gen_updates:
            path = mc.ROOT / m["source"]["path"]
            path.with_name(path.name + ".dl-backup").write_bytes(path.read_bytes())
            their_backend.write(gen_updates, [], [id_header] if id_header not in theirs.headers else [])
        if updates or appends:
            canon_b.write(updates, appends, [])
        res.applied = True
        if as_baseline and artefact == "wbs":
            base = mc.ROOT / mc.path_rel("wbsBaseline")
            rows = canonical_backend(artefact).read().rows
            base.write_text("# WBS baseline (frozen)\n\nImported from the DM's own WBS. Do not edit without a DEC- decision.\n\n"
                            + _md_table(schema["fields"], rows), encoding="utf-8")
        _save_state(artefact, m, snap_new)
    return res


def _import_defaults(art: str, new: dict, fields: dict, today: str) -> None:
    """Values the DM's file cannot supply, so an imported row still passes validation without inventing facts."""
    if art == "wbs":
        if "Last updated" not in fields or mc.is_no_value(new.get("Last updated")):
            new["Last updated"] = today
        if new.get("Status") == "Done" and ("Evidence" not in fields or mc.is_no_value(new.get("Evidence"))):
            new["Evidence"] = "Marked Done in the DM's own file (imported); no meeting-record evidence yet"
    elif art == "actions":
        if "Raised" not in fields or mc.is_no_value(new.get("Raised")):
            new["Raised"] = today
        if new.get("Status") == "Done" and ("Closed" not in fields or mc.is_no_value(new.get("Closed"))):
            new["Closed"] = today


def _import_touch(art: str, cur: dict, diff: dict, fields: dict, today: str) -> dict[str, str]:
    """Extra canonical edits that go with a change made in the DM's file."""
    extra: dict[str, str] = {}
    if art == "wbs":
        if "Last updated" not in fields:
            extra["Last updated"] = today
        new_status = diff.get("Status", (None, None))[1]
        if new_status == "Done" and mc.is_no_value(cur.get("Evidence")) and "Evidence" not in fields:
            extra["Evidence"] = "Marked Done in the DM's own file (imported); no meeting-record evidence yet"
    elif art == "actions" and diff.get("Status", (None, None))[1] == "Done" and mc.is_no_value(cur.get("Closed")) and "Closed" not in fields:
        extra["Closed"] = today
    return extra


def _md_table(headers: list[str], rows: list[dict]) -> str:
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    out += ["| " + " | ".join(_md_esc(r.get(h, "")) for h in headers) + " |" for r in rows]
    return "\n".join(out) + "\n"


def sync_export(artefact: str, apply: bool = False) -> SyncResult:
    """Canonical file -> DM file, in place (unmapped columns and untouched rows stay as they are).

    Per cell, using the snapshot from the last sync: canonical is written only if canonical changed and the DM cell
    did not; if the DM changed it, it is left for import; if both changed, it is a conflict and nothing is overwritten.
    Without a snapshot, only blank DM cells are filled.
    """
    m = load_mapping(artefact)
    if m is None:
        raise FormatError(f"no mapping for {artefact}")
    errs, _ = validate_mapping(artefact, m)
    if errs:
        raise FormatError("mapping is invalid: " + "; ".join(errs))
    schema = CANON[artefact]
    key = schema["key"]
    tr = Transformer(artefact, m)
    fields = m["fields"]
    is_xlsx = m["source"]["format"] == "xlsx"
    their_b = backend_for(m["source"])
    theirs = their_b.read()
    canon = canonical_backend(artefact).read()
    snaps = _load_state().get(artefact, {}).get("rows", {})
    kh = fields.get(key)
    their_idx: dict[str, int] = {}
    if kh in theirs.headers:
        for i, r in enumerate(theirs.rows):
            their_idx[tr.to_canon(key, r.get(kh))] = i
    res = SyncResult("export", artefact)
    updates: dict[int, dict[str, Any]] = {}
    appends: list[dict[str, Any]] = []
    snap_new: dict[str, dict[str, str]] = {}
    new_cols = [h for h in fields.values() if h not in theirs.headers]
    for row in canon.rows:
        k = _key_of(row, key)
        if not k:
            continue
        if k in their_idx:
            cur = theirs.rows[their_idx[k]]
            snap = snaps.get(k)
            up: dict[str, Any] = {}
            diff: dict[str, tuple[str, str]] = {}
            agreed: dict[str, str] = {}
            for f, h in fields.items():
                if f == key or f not in row:
                    continue
                have = tr.to_canon(f, cur.get(h)) if h in cur else ""
                want = _norm(row.get(f))
                if _same(have, want):
                    agreed[f] = want
                    continue
                if want == "" and have:
                    continue
                sv = snap.get(f) if snap else None
                write = False
                if snap is None or f not in snap:
                    if _norm(have) == "":
                        write = True                        # no baseline: only fill blank DM cells
                    else:
                        res.warnings.append(f"{k}.{f}: differs (DM {have!r} vs canonical {want!r}) and there is no sync baseline; not overwritten. Run import first")
                elif sv == CONFLICT:
                    res.warnings.append(f"{k}.{f}: unresolved conflict (DM {have!r} vs canonical {want!r}); edit one side to match")
                elif _same(have, sv):
                    write = True                            # DM unchanged, canonical moved
                elif _same(want, sv):
                    pass                                    # canonical unchanged, DM moved: import will pick it up
                else:
                    agreed[f] = CONFLICT
                    res.warnings.append(f"{k}.{f}: conflict, both changed since the last sync (DM {have!r} vs canonical {want!r}); DM kept")
                if write:
                    up[h] = tr.to_theirs(f, want, want_date_obj=is_xlsx)
                    diff[f] = (have, want)
                    agreed[f] = want
            if up:
                updates[their_idx[k]] = up
                res.changes.append(Change(k, "update", diff))
            else:
                res.unchanged += 1
            snap_new[k] = agreed
        else:
            appends.append({h: tr.to_theirs(f, _norm(row.get(f)), want_date_obj=is_xlsx) for f, h in fields.items() if f in row})
            res.changes.append(Change(k, "new", {f: ("", _norm(row.get(f))) for f in fields if _norm(row.get(f))}))
            snap_new[k] = {f: _norm(row.get(f)) for f in fields if f in row}
    res.warnings += sorted(set(tr.warnings))
    if apply:
        if updates or appends or new_cols:
            path = mc.ROOT / m["source"]["path"]
            path.with_name(path.name + ".dl-backup").write_bytes(path.read_bytes())
            their_b.write(updates, appends, new_cols)
            skipped = getattr(their_b, "skipped", [])
            if skipped:
                res.warnings.append(f"{len(skipped)} cell(s) hold formulas and were not overwritten: {', '.join(skipped[:6])}{'…' if len(skipped) > 6 else ''}. Unmap that column or make it a plain value")
        res.applied = True
        _save_state(artefact, m, snap_new)
    return res


# ---------------------------------------------------------------- sync state


def state_path() -> Path:
    return mc.ROOT / "logs" / "format-sync.json"


def _file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_state() -> dict:
    p = state_path()
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}


def _save_state(artefact: str, m: dict, snap_updates: dict[str, dict[str, str]]) -> None:
    st = _load_state()
    entry = st.get(artefact, {})
    rows = entry.get("rows", {})
    for k, fields_ in snap_updates.items():
        rows.setdefault(k, {}).update(fields_)
    path = mc.ROOT / m["source"]["path"]
    st[artefact] = {"fileSha256": _file_hash(path), "syncedAtUtc": datetime.utcnow().replace(microsecond=0).isoformat() + "Z", "rows": rows}
    state_path().parent.mkdir(parents=True, exist_ok=True)
    state_path().write_text(json.dumps(st, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def sync_status() -> list[dict]:
    """Per mapped artefact: whether the DM's file changed since the last sync."""
    out = []
    st = _load_state()
    for art in CANON:
        m = load_mapping(art)
        if m is None:
            continue
        path = mc.ROOT / m["source"]["path"]
        if not path.is_file():
            out.append({"artefact": art, "state": "missing-file", "file": m["source"]["path"]})
            continue
        prev = st.get(art)
        if not prev:
            state = "never-synced"
        else:
            state = "in-sync" if prev["fileSha256"] == _file_hash(path) else "dm-file-changed"
        out.append({"artefact": art, "state": state, "file": m["source"]["path"]})
    return out


# ---------------------------------------------------------------- inspect and propose


def _clean(h: str) -> str:
    return re.sub(r"[^a-z0-9% #]+", " ", h.lower()).strip()


def propose_fields(artefact: str, headers: list[str]) -> tuple[dict[str, str], list[dict]]:
    """Header-name matching. Returns ({canonical: their header}, [{field, header, score}])."""
    syn = SYNONYMS[artefact]
    scored: list[tuple[float, str, str]] = []
    for f in CANON[artefact]["fields"]:
        names = [_clean(x) for x in syn.get(f, [f.lower()])]
        for h in headers:
            ch = _clean(h)
            if not ch:
                continue
            if ch in names:
                s = 1.0
            elif any(n and (n in ch.split() or ch in n.split()) for n in names):
                s = 0.7
            else:
                s = max((difflib.SequenceMatcher(None, ch, n).ratio() for n in names), default=0)
                s = s if s >= 0.82 else 0
            if s:
                scored.append((s, f, h))
    scored.sort(key=lambda t: (-t[0], t[1]))
    used_f: set[str] = set()
    used_h: set[str] = set()
    pick: dict[str, str] = {}
    detail = []
    for s, f, h in scored:
        if f in used_f or h in used_h:
            continue
        used_f.add(f)
        used_h.add(h)
        pick[f] = h
        detail.append({"field": f, "header": h, "score": round(s, 2)})
    return pick, detail


def propose_status_map(artefact: str, values: list[str]) -> tuple[dict[str, str], list[str]]:
    """Canonical -> their value, from the distinct values of their status column."""
    enum = CANON[artefact]["enums"].get("Status", [])
    first_open = "Not started" if "Not started" in enum else "Open"
    freq: dict[str, int] = {}
    for v in values:
        if _norm(v):
            freq[_norm(v)] = freq.get(_norm(v), 0) + 1
    chosen: dict[str, tuple[int, str]] = {}
    unknown: list[str] = []
    for v, n in sorted(freq.items(), key=lambda kv: -kv[1]):
        canon = None
        for pat, c in STATUS_KEYWORDS:
            if re.search(pat, v, re.I):
                canon = first_open if c == "open-ish" else c
                break
        if canon in ("In progress",) and re.search(r"not\s*started", v, re.I):
            canon = first_open
        if canon is None or canon not in enum:
            unknown.append(v)
            continue
        if canon not in chosen or n > chosen[canon][0]:
            chosen[canon] = (n, v)
    return {c: v for c, (n, v) in chosen.items()}, unknown


def inspect_source(source: dict) -> dict:
    b = backend_for(source)
    t = b.read()
    return {"headers": t.headers, "rowCount": len(t.rows),
            "sample": [{h: (v.isoformat() if isinstance(v, (date, datetime)) else v) for h, v in r.items()} for r in t.rows[:3]]}


def propose_mapping(artefact: str, source: dict) -> dict:
    b = backend_for(source)
    t = b.read()
    fields, detail = propose_fields(artefact, t.headers)
    schema = CANON[artefact]
    notes: list[str] = []
    mapping: dict[str, Any] = {"artefact": artefact, "source": source, "fields": fields}
    if schema["key"] not in fields:
        mapping["generateIds"] = True
        mapping["fields"][schema["key"]] = schema["key"]
        notes.append(f"No {schema['key']} column found: ids will be generated and written to a new column on first export. "
                     "Confirm, or name the column that identifies each row.")
    else:
        sample = [_norm(r.get(fields[schema["key"]])) for r in t.rows if _norm(r.get(fields[schema['key']]))]
        if sample and not all(re.fullmatch(schema["idPattern"], s) for s in sample):
            pref = schema["idPrefix"]
            if all(re.fullmatch(schema["idPattern"], pref + s) for s in sample):
                mapping["idPrefix"] = pref
                notes.append(f"Ids look like {sample[0]!r}; idPrefix {pref!r} makes them canonical ({pref}{sample[0]}).")
            elif schema["key"] == "ID" and all(s.isdigit() for s in sample) and all(re.fullmatch(schema["idPattern"], pref + s.zfill(3)) for s in sample):
                mapping["idPrefix"], mapping["idPad"] = pref, 3
                notes.append(f"Ids look like {sample[0]!r}; idPrefix {pref!r} and idPad 3 make them canonical ({pref}{sample[0].zfill(3)}).")
            else:
                notes.append(f"Ids like {sample[0]!r} do not fit {schema['idPattern']}: map a digits-only column, or set generateIds to get canonical ids written to a new ID column.")
    if "Status" in fields:
        vm, unknown = propose_status_map(artefact, [r.get(fields["Status"]) for r in t.rows])
        if vm:
            mapping["valueMaps"] = {"Status": vm}
        if unknown:
            notes.append(f"Status values with no obvious match (decide each): {unknown}")
    dates = [f for f in schema["dates"] if f in fields]
    for f in dates:
        vals = [r.get(fields[f]) for r in t.rows if r.get(fields[f]) not in (None, "")]
        strs = [v for v in vals if isinstance(v, str)]
        if strs:
            for cand in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%m/%d/%Y", "%d %b %Y", "%d.%m.%Y"):
                try:
                    for v in strs:
                        datetime.strptime(_norm(v), cand)
                    mapping["dateFormat"] = cand
                    break
                except ValueError:
                    continue
            break
    unmapped_theirs = [h for h in t.headers if h not in fields.values()]
    unmapped_canon = [f for f in schema["fields"] if f not in fields]
    if "x of y" in schema["fields"] and "x of y" in fields:
        notes.append("x of y is mapped to a free-text column: percentages ('60%') cannot be converted back to 'n of m'. Map only a column that holds 'n of m'.")
    return {"mapping": mapping, "matches": detail, "unmappedTheirColumns": unmapped_theirs,
            "unmappedCanonicalFields": unmapped_canon, "notes": notes}
