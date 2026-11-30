#!/usr/bin/env python3
"""Staging, diff review gate, save and local commit for daily ingest. No model calls.

Flow:
  init DATE       copy managed living files into .ingest-staging/DATE/ (agent edits ONLY these copies)
  diff DATE       unified diff: staged vs live (this is the review gate)
  dry-run DATE    record diff + dry-run ledger entry, discard staging (Phase 1 default)
  apply DATE      validate staged set, copy staged -> live, ledger 'save' entry, optional local git commit
  discard DATE    drop staging without a ledger entry

Staged tree mirrors the repo layout, so new files (reports/daily/DATE-ingest-summary.md,
reports/daily/DATE-wbs-changes.md) are written to .ingest-staging/DATE/reports/daily/.
"""

from __future__ import annotations

import argparse
import difflib
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ingest_ledger as il  # noqa: E402
import dl_common as mc  # noqa: E402

ROOT = mc.ROOT
STAGING_ROOT = ROOT / mc.path_rel("stagingDir")
DRY_RUN_DIR = ROOT / mc.path_rel("dryRun")

MANAGED = (
    mc.path_rel("wbsWorking"),
    mc.path_rel("actions"),
    mc.path_rel("raid"),
    mc.path_rel("unconfirmed"),
)


def stage_dir(d: str) -> Path:
    """Staging key: YYYY-MM-DD or YYYY-MM-DD__session."""
    return STAGING_ROOT / d


def resolve_stage_key(meeting_date: str, session: str | None) -> str:
    return mc.staging_id(meeting_date, session)


def staged_files(d: str) -> list[Path]:
    base = stage_dir(d)
    if not base.is_dir():
        return []
    return sorted(p for p in base.rglob("*") if p.is_file())


def rel_of(d: str, p: Path) -> str:
    return p.relative_to(stage_dir(d)).as_posix()


def cmd_init(meeting_date: str, force: bool, session: str | None) -> int:
    stage_key = resolve_stage_key(meeting_date, session)
    st = il.date_state(meeting_date, session=session)
    if st["state"] == "no-transcript":
        print(f"error: {st.get('sourceFile', 'meeting record')} not found", file=sys.stderr)
        return 1
    if st["state"] == "unchanged" and not force:
        label = st.get("session", mc.default_session())
        print(f"skip: {meeting_date} session={label} already ingested with the same hash (use --force to reprocess)")
        return 2
    warn_if_own_files_changed()
    src = mc.ingest_transcript_path(meeting_date, session)
    words = len(src.read_text(encoding="utf-8", errors="replace").split())
    cap = mc.word_cap(session)
    stype = mc.source_type(session)
    if words > cap:
        print(f"WARN  {stype} has {words} words (cap {cap}, config limits). Very long records are often several days merged: split by day, or raise the cap knowingly. Extraction quality and cost degrade on long files.")
    print(f"extract-mode: {mc.extract_mode(words)} ({words} words, {stype})")
    base = stage_dir(stage_key)
    if base.exists():
        shutil.rmtree(base)
    for rel in MANAGED:
        src = ROOT / rel
        if src.is_file():
            dst = base / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
    (base / "reports" / "daily").mkdir(parents=True, exist_ok=True)
    print(f"state: {st['state']}")
    print(f"stream: {st.get('session', mc.default_session())}")
    print(f"source: {st.get('sourceFile')}")
    print(f"staging: {base.relative_to(ROOT).as_posix()}")
    return 0


def build_diff(d: str) -> str:
    chunks: list[str] = []
    for p in staged_files(d):
        rel = rel_of(d, p)
        if rel.startswith("logs/views/"):
            continue
        live = ROOT / rel
        new = p.read_text(encoding="utf-8").splitlines(keepends=True)
        old = live.read_text(encoding="utf-8").splitlines(keepends=True) if live.is_file() else []
        if old == new:
            continue
        label_old = f"a/{rel}" if live.is_file() else "/dev/null"
        diff = difflib.unified_diff(old, new, fromfile=label_old, tofile=f"b/{rel}", n=2)
        chunks.append("".join(diff))
    return "\n".join(chunks)


def changed_rels(d: str) -> list[str]:
    out = []
    for p in staged_files(d):
        rel = rel_of(d, p)
        live = ROOT / rel
        if not live.is_file() or live.read_bytes() != p.read_bytes():
            out.append(rel)
    return out


def cmd_diff(d: str) -> int:
    if not stage_dir(d).is_dir():
        print(f"error: no staging for {d}; run init", file=sys.stderr)
        return 1
    diff = build_diff(d)
    print(diff if diff else "(no changes staged)")
    return 0


def run_validator(stage_key: str, meeting_date: str) -> tuple[int, str]:
    proc = subprocess.run(
        [
            sys.executable,
            str(Path(__file__).resolve().parent / "validate_ingest.py"),
            "--staging",
            stage_key,
            "--date",
            meeting_date,
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    return proc.returncode, proc.stdout + proc.stderr


def cmd_dry_run(stage_key: str, meeting_date: str, session: str | None) -> int:
    if not stage_dir(stage_key).is_dir():
        print(f"error: no staging for {stage_key}; run init", file=sys.stderr)
        return 1
    code, out = run_validator(stage_key, meeting_date)
    print(out)
    diff = build_diff(stage_key)
    DRY_RUN_DIR.mkdir(parents=True, exist_ok=True)
    sid = mc.normalize_session(session)
    diff_name = f"{meeting_date}-{sid}-ingest.diff" if sid != mc.default_session() else f"{meeting_date}-ingest.diff"
    (DRY_RUN_DIR / diff_name).write_text(diff or "(no changes staged)\n", encoding="utf-8")
    files = changed_rels(stage_key)
    entry = il.build_entry(meeting_date, "dry-run", files, session=session, note=f"validator exit {code}")
    il.append_entry(entry)
    shutil.rmtree(stage_dir(stage_key), ignore_errors=True)
    print(diff if diff else "(no changes staged)")
    print(f"\nDry-run recorded: logs/dry-run/{diff_name}; ledger entry mode=dry-run; staging discarded.")
    return 0


def is_git_repo() -> bool:
    try:
        r = subprocess.run(
            ["git", "rev-parse", "--is-inside-work-tree"],
            cwd=str(ROOT), capture_output=True, text=True,
        )
        return r.returncode == 0 and r.stdout.strip() == "true"
    except FileNotFoundError:
        return False


def export_to_own_formats() -> None:
    """After a save: write the changes into the delivery manager's own files (only where a mapping exists)."""
    try:
        import dl_formats as fm
        for st in fm.sync_status():
            if st["state"] == "missing-file":
                print(f"WARN  own-format file {st['file']} not found; {st['artefact']} not exported")
                continue
            res = fm.sync_export(st["artefact"], apply=True)
            print("\n".join(res.lines()))
    except Exception as e:  # never undo a saved ingest because an export failed
        print(f"WARN  export to the own-format file failed ({e}); the standard files are saved. Run dl_map.py export --apply after fixing it")


def warn_if_own_files_changed() -> None:
    try:
        import dl_formats as fm
        for st in fm.sync_status():
            if st["state"] == "dm-file-changed":
                print(f"WARN  {st['file']} was edited since the last sync. Run: dl_map.py import --artefact {st['artefact']}  (dry-run first), then continue")
            elif st["state"] == "never-synced":
                print(f"WARN  {st['file']} has a mapping but was never synced. Run: dl_map.py import --artefact {st['artefact']} --apply")
    except Exception:
        pass


def cmd_apply(
    stage_key: str,
    meeting_date: str,
    session: str | None,
    allow_errors: bool,
    no_commit: bool,
    actions_rows: int | None,
    wbs_rows: int | None,
) -> int:
    if not stage_dir(stage_key).is_dir():
        print(f"error: no staging for {stage_key}; run init", file=sys.stderr)
        return 1
    code, out = run_validator(stage_key, meeting_date)
    print(out)
    if code != 0 and not allow_errors:
        print("error: validator reported errors; fix staged files or pass --allow-errors", file=sys.stderr)
        return 1
    rels = changed_rels(stage_key)
    for p in staged_files(stage_key):
        rel = rel_of(stage_key, p)
        dst = ROOT / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, dst)
    entry = il.build_entry(
        meeting_date, "save", rels, session=session, actions_rows=actions_rows, wbs_rows=wbs_rows,
    )
    il.append_entry(entry)
    shutil.rmtree(stage_dir(stage_key), ignore_errors=True)
    print(f"Saved {len(rels)} file(s); ledger entry mode=save.")
    export_to_own_formats()
    if entry.get("tokenCheck"):
        print(f"tokenCheck: {entry['tokenCheck']} {entry.get('tokenFailReasons', '')}")
    if no_commit:
        return 0
    if not is_git_repo():
        print("note: not a git repository; local commit skipped (run `git init` to enable one commit per ingest).")
        return 0
    paths = rels + [mc.path_rel("ledger")]
    subprocess.run(["git", "add", "--", *paths], cwd=str(ROOT), check=False)
    sid = mc.normalize_session(session)
    subj = f"ingest: {meeting_date} meeting record" if sid == mc.default_session() else f"ingest: {meeting_date} {sid} meeting record"
    r = subprocess.run(
        ["git", "commit", "-m", subj, "--", *paths],
        cwd=str(ROOT), capture_output=True, text=True,
    )
    print(r.stdout.strip() or r.stderr.strip())
    return 0


def cmd_discard(d: str) -> int:
    shutil.rmtree(stage_dir(d), ignore_errors=True)
    print(f"discarded staging for {d}")
    return 0


def add_session_arg(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--session", "--stream",
        default=None,
        help="meeting-record stream id (default: streams.defaultStream in the workspace config)",
    )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("init")
    i.add_argument("date")
    i.add_argument("--force", action="store_true")
    add_session_arg(i)
    for name in ("diff", "dry-run", "discard"):
        p = sub.add_parser(name)
        p.add_argument("date")
        add_session_arg(p)
    a = sub.add_parser("apply")
    a.add_argument("date")
    a.add_argument("--allow-errors", action="store_true")
    a.add_argument("--no-commit", action="store_true")
    a.add_argument("--actions-rows-read", type=int)
    a.add_argument("--wbs-rows-read", type=int)
    add_session_arg(a)
    args = ap.parse_args()
    stage_key = resolve_stage_key(args.date, args.session)
    if args.cmd == "init":
        return cmd_init(args.date, args.force, args.session)
    if args.cmd == "diff":
        return cmd_diff(stage_key)
    if args.cmd == "dry-run":
        return cmd_dry_run(stage_key, args.date, args.session)
    if args.cmd == "apply":
        return cmd_apply(
            stage_key, args.date, args.session,
            args.allow_errors, args.no_commit, args.actions_rows_read, args.wbs_rows_read,
        )
    return cmd_discard(stage_key)


if __name__ == "__main__":
    sys.exit(main())
