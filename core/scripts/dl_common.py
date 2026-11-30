"""Shared helpers for Delivery Lens scripts (validator, dashboard build, ledger, staging).

Everything project-specific (paths, orgs, people, calendar, streams, thresholds) comes from the
workspace file `delivery-lens.config.json`. No model calls anywhere in this module.

Workspace root: env DL_WORKSPACE, else the nearest folder (cwd upwards) holding the config file.
"""

from __future__ import annotations

import copy
import json
import os
import re
from datetime import date, timedelta
from pathlib import Path

CONFIG_NAME = "delivery-lens.config.json"

DEFAULT_CONFIG: dict = {
    "project": {"name": "Project", "client": "Client", "deliveryManager": ""},
    "dataPolicy": {"licenceBasis": "", "ndaReference": ""},
    "orgs": {
        "internal": {"id": "EPAM", "name": "EPAM"},
        "client": {"id": "CLIENT", "name": "Client"},
    },
    "people": {},
    "calendar": {"engagementStart": "", "totalWeeks": 8, "reportWeekday": "Friday"},
    "streams": {
        "defaultStream": "main",
        "catchUpOrder": ["main"],
        "streams": {
            "main": {
                "label": "Main stand-up",
                "pathTemplate": "inbox/main/{date}.md",
                "reportSuffix": "",
                "sourceType": "meeting-notes",
            }
        },
    },
    "thresholds": {
        "staleAfterBusinessDays": 5,
        "clientWaitingAfterBusinessDays": 5,
        "highRiskMinProduct": 6,
        "dataFreshnessBusinessDays": 2,
        "changesLookbackDays": 14,
        "tokenCaps": {"summaryLinesMax": 60, "actionsRowsReadMax": 40, "wbsRowsReadMax": 30},
        "tokenGateSaveIngests": 5,
    },
    "paths": {
        "wbsWorking": "plan/wbs-working.md",
        "wbsBaseline": "plan/wbs-baseline.md",
        "progressTracks": "plan/progress-tracks.md",
        "actions": "logs/actions.md",
        "raid": "logs/raid.md",
        "unconfirmed": "logs/unconfirmed.md",
        "ledger": "logs/ingest-ledger.jsonl",
        "views": "logs/views",
        "dryRun": "logs/dry-run",
        "reportsDaily": "reports/daily",
        "reportsWeekly": "reports/weekly",
        "dashboardDir": "dashboard",
        "dashboardTemplate": "plan/formats/weekly-dashboard-template.html",
        "pptTemplate": "plan/formats/weekly-template.pptx",
        "pptMapping": "plan/formats/weekly-template.mapping.json",
        "archiveDir": "archive",
        "stagingDir": ".ingest-staging",
    },
    "report": {
        "fileSuffix": "weekly-status",
        "dependencySectionTitle": "Dependency on {client} (Go to Green)",
    },
    "limits": {"maxWordsMeetingNotes": 4000, "maxWordsRawTranscript": 12000},
    "extract": {"inlineBelowWords": 3000},
    "claimsToAvoid": [],
}


def _deep_merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


BLOCK_START = "<!-- delivery-lens:begin -->"
BLOCK_END = "<!-- delivery-lens:end -->"


def merge_managed_block(path: Path, text: str) -> str:
    """Put `text` into `path` between delivery-lens markers without touching anything else in the file.

    Returns 'created', 'appended' (file existed, block added), 'updated' (block replaced) or 'unchanged'.
    """
    block = f"{BLOCK_START}\n{text.strip()}\n{BLOCK_END}\n"
    if not path.is_file():
        path.write_text(block, encoding="utf-8")
        return "created"
    cur = path.read_text(encoding="utf-8")
    a, b = cur.find(BLOCK_START), cur.find(BLOCK_END)
    if a != -1 and b > a:
        new = cur[:a] + block + cur[b + len(BLOCK_END):].lstrip("\n")
        if new == cur:
            return "unchanged"
        path.write_text(new, encoding="utf-8")
        return "updated"
    path.write_text(cur.rstrip("\n") + "\n\n" + block, encoding="utf-8")
    return "appended"


def find_root() -> Path:
    env = os.environ.get("DL_WORKSPACE")
    if env:
        return Path(env).resolve()
    cur = Path.cwd().resolve()
    for d in (cur, *cur.parents):
        if (d / CONFIG_NAME).is_file():
            return d
    return cur


ROOT = find_root()


def config_path() -> Path:
    return ROOT / CONFIG_NAME


def load_config() -> dict:
    """Defaults deep-merged with the workspace config. Raises if the config file is missing."""
    path = config_path()
    if not path.is_file():
        raise FileNotFoundError(
            f"{CONFIG_NAME} not found in {ROOT}. Run /dl-setup, or set DL_WORKSPACE to the workspace folder."
        )
    return _deep_merge(DEFAULT_CONFIG, json.loads(path.read_text(encoding="utf-8")))


_CFG: dict | None = None


def cfg() -> dict:
    global _CFG
    if _CFG is None:
        _CFG = load_config()
    return _CFG


def reset_config() -> None:
    """For tests: drop cached config and re-resolve the workspace root."""
    global _CFG, ROOT
    _CFG = None
    ROOT = find_root()


def path_rel(key: str) -> str:
    """Workspace-relative path for a configured location (posix separators)."""
    return cfg()["paths"][key].replace("\\", "/").strip("/")


def side_internal() -> str:
    return cfg()["orgs"]["internal"]["id"]


def side_client() -> str:
    return cfg()["orgs"]["client"]["id"]


def sides() -> set[str]:
    return {side_internal(), side_client()}


def client_name() -> str:
    return cfg()["orgs"]["client"].get("name") or cfg()["project"].get("client") or "Client"


# Overlay root: when set (staging mode), reads prefer files under the overlay.
_OVERLAY: Path | None = None

MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}

NO_VALUE = {"", "—", "-", "–", "tbd", "n/a", "na", "tbc"}

CLOSED_STATUS = frozenset({"done", "dropped", "closed", "complete", "completed", "accepted"})


def set_overlay(path: Path | None) -> None:
    global _OVERLAY
    _OVERLAY = path


def get_overlay() -> Path | None:
    return _OVERLAY


def resolve(rel: str) -> Path:
    """Path to read for a repo-relative file (overlay first, then live)."""
    if _OVERLAY is not None:
        staged = _OVERLAY / rel
        if staged.is_file():
            return staged
    return ROOT / rel


def write_target(rel: str) -> Path:
    """Where generated files should be written (overlay when staging, else live)."""
    base = _OVERLAY if _OVERLAY is not None else ROOT
    return base / rel


def read_text(rel: str) -> str:
    p = resolve(rel)
    return p.read_text(encoding="utf-8") if p.is_file() else ""


# ---------------------------------------------------------------- thresholds


def load_thresholds() -> dict:
    """Flat dict used by the validator and dashboard builder, assembled from the workspace config."""
    c = cfg()
    th = dict(c["thresholds"])
    cal = c["calendar"]
    if not cal.get("engagementStart"):
        raise ValueError(f"calendar.engagementStart is not set in {CONFIG_NAME}")
    th["engagementStart"] = cal["engagementStart"]
    th["totalWeeks"] = cal["totalWeeks"]
    th["engagementStartDate"] = date.fromisoformat(cal["engagementStart"])
    th["ownerOrg"] = c.get("people") or {}
    return th


def _org_index(th: dict) -> dict[str, str]:
    idx: dict[str, str] = {}
    for org, names in (th.get("ownerOrg") or {}).items():
        if org.startswith("_"):
            continue
        for n in names:
            idx[n.strip().lower()] = org
    return idx


def split_owners(owner: str) -> list[str]:
    """'Dana (IT lead)' -> ['Dana']; 'Alex, Sam' -> ['Alex','Sam']."""
    s = re.sub(r"\([^)]*\)", "", owner or "")
    parts = re.split(r"\s*(?:,|/|&|\band\b|;)\s*", s)
    return [p.strip() for p in parts if p.strip() and p.strip() not in ("—", "-")]


def owner_orgs(owner: str, th: dict) -> tuple[list[str], list[str]]:
    """Return (orgs for each known owner token in order, unknown tokens)."""
    idx = _org_index(th)
    orgs: list[str] = []
    unknown: list[str] = []
    for tok in split_owners(owner):
        org = idx.get(tok.lower())
        if org is None:
            # try first word (e.g. "Gokul Nair" handled above; "Product team" -> Product)
            org = idx.get(tok.split()[0].lower()) if tok.split() else None
        if org:
            orgs.append(org)
        else:
            unknown.append(tok)
    return orgs, unknown


def infer_side(owner: str, th: dict) -> str | None:
    """Side from the first listed owner with a known org; None if unknown."""
    orgs, _ = owner_orgs(owner, th)
    return orgs[0] if orgs else None


# ---------------------------------------------------------------- tables


def split_row(line: str) -> list[str]:
    inner = line.strip()
    if inner.startswith("|"):
        inner = inner[1:]
    if inner.endswith("|") and not inner.endswith("\\|"):
        inner = inner[:-1]
    cells = re.split(r"(?<!\\)\|", inner)
    return [c.strip() for c in cells]


def parse_tables_from(text: str) -> list[list[dict[str, str]]]:
    lines = text.splitlines()
    tables: list[list[dict[str, str]]] = []
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line.startswith("|") and i + 1 < len(lines) and re.match(r"^\|?\s*:?-{2,}", lines[i + 1].strip()):
            headers = split_row(line)
            i += 2
            rows: list[dict[str, str]] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = split_row(lines[i])
                row = dict(zip(headers, cells))
                row["_cells"] = len(cells)  # type: ignore[assignment]
                row["_headers"] = len(headers)  # type: ignore[assignment]
                rows.append(row)
                i += 1
            tables.append(rows)
            continue
        i += 1
    return tables


def table_headers(text: str) -> list[list[str]]:
    out: list[list[str]] = []
    lines = text.splitlines()
    for i, line in enumerate(lines[:-1]):
        if line.strip().startswith("|") and re.match(r"^\|?\s*:?-{2,}", lines[i + 1].strip()):
            out.append(split_row(line))
    return out


def section_text(content: str, title: str) -> str:
    pat = re.compile(rf"^##\s*{re.escape(title)}\s*$", re.MULTILINE | re.I)
    m = pat.search(content)
    if not m:
        return ""
    rest = content[m.end():]
    nxt = re.search(r"^##\s", rest, re.MULTILINE)
    return rest[: nxt.start()] if nxt else rest


def section_table(content: str, title: str) -> list[dict[str, str]]:
    tables = parse_tables_from(section_text(content, title))
    return tables[0] if tables else []


def clean_rows(rows: list[dict]) -> list[dict[str, str]]:
    return [{k: v for k, v in r.items() if not k.startswith("_")} for r in rows]


# ---------------------------------------------------------------- dates


def year_for(month: int, day: int, engagement_start: date) -> int:
    """Year inference for 'DD Mon' with no year (plan 15.1a).

    Uses the engagement start year; months well before the engagement start
    month roll over to the following year.
    """
    year = engagement_start.year
    try:
        cand = date(year, month, day)
    except ValueError:
        return year
    if cand < engagement_start - timedelta(days=45):
        year += 1
    return year


_DATE_RE = re.compile(r"(\d{1,2})\s+([A-Za-z]{3})[a-z]*\.?(?:\s+(\d{4}))?")


def parse_date(raw: str | None, engagement_start: date, *, search: bool = True) -> date | None:
    """Parse ISO or 'DD Mon [YYYY]'. Returns None when empty/TBD/unparseable.

    With search=True, a date embedded in text ('~18 Nov 2026', '6 Nov 2026 (end of day)')
    is accepted (first match).
    """
    if raw is None:
        return None
    s = str(raw).strip()
    if s.lower() in NO_VALUE:
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        try:
            return date.fromisoformat(s)
        except ValueError:
            return None
    m = (_DATE_RE.search(s) if search else _DATE_RE.fullmatch(s))
    if not m:
        return None
    day, mon, yr = int(m.group(1)), m.group(2).lower(), m.group(3)
    month = MONTHS.get(mon)
    if not month:
        return None
    year = int(yr) if yr else year_for(month, day, engagement_start)
    try:
        return date(year, month, day)
    except ValueError:
        return None


def is_no_value(raw: str | None) -> bool:
    return (raw or "").strip().lower() in NO_VALUE


def business_days_between(a: date, b: date) -> int:
    """Weekdays after a up to and including b (matches dashboard `bdays`)."""
    n = 0
    d = a
    while d < b:
        d += timedelta(days=1)
        if d.weekday() < 5:
            n += 1
    return n


def week_sunday(d: date) -> date:
    return d + timedelta(days=6 - d.weekday())


def week_monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def fmt_dd_mon(d: date | None, with_year: bool = False) -> str:
    if d is None:
        return "—"
    s = f"{d.day} {d.strftime('%b')}"
    return f"{s} {d.year}" if with_year else s


# ---------------------------------------------------------------- statuses


def is_closed(status: str) -> bool:
    return (status or "").strip().lower() in CLOSED_STATUS


def parse_plan_weeks(raw: str) -> tuple[int, int] | None:
    """'W4-W6', 'W4–W6', 'W4 to W6', 'W4' -> (min, max); None if no integers."""
    nums = [int(x) for x in re.findall(r"W\s*(\d+)", raw or "", re.I)]
    if not nums:
        nums = [int(x) for x in re.findall(r"\d+", raw or "")]
    if not nums:
        return None
    return min(nums), max(nums)


def parse_x_of_y(raw: str) -> tuple[int, int] | None:
    """'n of m', 'n of ~m', 'n/m' -> (n, m). '—' -> (0, 0). Unparseable -> None."""
    s = (raw or "").strip()
    if s.lower() in NO_VALUE:
        return 0, 0
    m = re.search(r"(\d+)\s+of\s+~?\s*(\d+)", s, re.I)
    if m:
        return int(m.group(1)), int(m.group(2))
    m = re.search(r"(\d+)\s*/\s*~?(\d+)", s)
    if m:
        return int(m.group(1)), int(m.group(2))
    return None


# ---------------------------------------------------------------- ledger


def ledger_path() -> Path:
    return ROOT / path_rel("ledger")


def read_ledger() -> tuple[list[dict], list[str]]:
    """Return (rows, problems)."""
    path = ledger_path()
    rows: list[dict] = []
    problems: list[str] = []
    if not path.is_file():
        return rows, problems
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            problems.append(f"ledger line {n} is not valid JSON")
    return rows, problems


# ---------------------------------------------------------------- transcript streams (config: streams)

_INGEST_DATE_STEM_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def load_ingest_sessions() -> dict:
    s = cfg()["streams"]
    return {
        "defaultSession": s["defaultStream"],
        "catchUpOrder": s.get("catchUpOrder") or [],
        "sessions": s["streams"],
    }


SOURCE_TYPES = ("meeting-notes", "raw-transcript")


def source_type(session: str | None = None) -> str:
    sid = normalize_session(session)
    return load_ingest_sessions()["sessions"][sid].get("sourceType") or "meeting-notes"


def word_cap(session: str | None = None) -> int:
    lim = cfg()["limits"]
    return int(lim["maxWordsRawTranscript"] if source_type(session) == "raw-transcript" else lim["maxWordsMeetingNotes"])


def extract_mode(words: int) -> str:
    """'inline' (main agent writes the summary) for short records, else 'subagent' (fresh context)."""
    return "inline" if words < int(cfg()["extract"]["inlineBelowWords"]) else "subagent"


def default_session() -> str:
    return load_ingest_sessions()["defaultSession"]


def normalize_session(session: str | None) -> str:
    c = load_ingest_sessions()
    sid = (session or c.get("defaultSession") or "").strip()
    if sid not in c.get("sessions", {}):
        known = ", ".join(sorted(c.get("sessions", {})))
        raise ValueError(f"unknown meeting-record stream {sid!r} (known: {known})")
    return sid


def staging_id(meeting_date: str, session: str | None = None) -> str:
    sid = normalize_session(session)
    if sid == default_session():
        return meeting_date
    return f"{meeting_date}__{sid}"


def ingest_transcript_path(meeting_date: str, session: str | None = None) -> Path:
    sid = normalize_session(session)
    tmpl = load_ingest_sessions()["sessions"][sid]["pathTemplate"]
    return ROOT / tmpl.format(date=meeting_date)


def ingest_source_file(meeting_date: str, session: str | None = None) -> str:
    return ingest_transcript_path(meeting_date, session).relative_to(ROOT).as_posix()


def report_stem(meeting_date: str, session: str | None = None) -> str:
    """Filename stem for reports/daily/{stem}-ingest-summary.md etc."""
    sid = normalize_session(session)
    suffix = (load_ingest_sessions()["sessions"][sid].get("reportSuffix") or "").strip()
    return f"{meeting_date}-{suffix}" if suffix else meeting_date


def summary_report_rel(meeting_date: str, session: str | None = None) -> str:
    return f"{path_rel('reportsDaily')}/{report_stem(meeting_date, session)}-ingest-summary.md"


def wbs_changes_report_rel(meeting_date: str, session: str | None = None) -> str:
    return f"{path_rel('reportsDaily')}/{report_stem(meeting_date, session)}-wbs-changes.md"


def list_transcript_slots() -> list[tuple[str, str]]:
    """(meeting_date, stream_id) for every on-disk meeting-record file, sorted."""
    c = load_ingest_sessions()
    out: list[tuple[str, str]] = []
    for sid, meta in sorted(c.get("sessions", {}).items()):
        tmpl = meta.get("pathTemplate", "")
        if "{date}" not in tmpl:
            continue
        parent = ROOT / tmpl.split("{date}")[0].rstrip("/")
        if not parent.is_dir():
            continue
        for p in parent.glob("*.md"):
            if p.name.lower() == "readme.md":
                continue
            if _INGEST_DATE_STEM_RE.fullmatch(p.stem):
                out.append((p.stem, sid))
    order = {sid: i for i, sid in enumerate(c.get("catchUpOrder") or [])}
    return sorted(out, key=lambda it: (it[0], order.get(it[1], 99), it[1]))


def transcript_dates() -> list[str]:
    """Distinct meeting dates that have a meeting record in any stream."""
    return sorted({d for d, _ in list_transcript_slots()})
