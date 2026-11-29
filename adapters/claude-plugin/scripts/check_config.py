#!/usr/bin/env python3
"""Validate delivery-lens.config.json (no third-party libraries). Exit 1 on errors.

Usage: python check_config.py            (from the workspace root, or with DL_WORKSPACE set)
Checks required keys, org ids, people -> org ids, stream path templates, calendar date, the data
policy (licence basis) and claimsToAvoid regexes.
"""

from __future__ import annotations

import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dl_common as mc  # noqa: E402

LICENCE_BASES = {"client", "epam-with-nda"}


def check(cfg: dict) -> tuple[list[str], list[str]]:
    errs: list[str] = []
    warns: list[str] = []
    orgs = cfg.get("orgs", {})
    ids = [orgs.get(k, {}).get("id") for k in ("internal", "client")]
    if not all(ids):
        errs.append("orgs.internal.id and orgs.client.id are required")
    elif ids[0] == ids[1]:
        errs.append("orgs.internal.id and orgs.client.id must differ")
    for org_id in (cfg.get("people") or {}):
        if org_id not in ids:
            errs.append(f"people: unknown org id {org_id!r} (must be one of {ids})")
    if not (cfg.get("people") or {}):
        warns.append("people is empty: Side cannot be derived from owners (validator will warn for every owner)")
    cal = cfg.get("calendar", {})
    try:
        date.fromisoformat(cal.get("engagementStart", ""))
    except ValueError:
        errs.append("calendar.engagementStart must be an ISO date (YYYY-MM-DD)")
    streams = cfg.get("streams", {})
    sdefs = streams.get("streams", {})
    if streams.get("defaultStream") not in sdefs:
        errs.append("streams.defaultStream must name an entry in streams.streams")
    for sid, meta in sdefs.items():
        if "{date}" not in meta.get("pathTemplate", ""):
            errs.append(f"streams.{sid}.pathTemplate must contain {{date}}")
        st = meta.get("sourceType", "meeting-notes")
        if st not in mc.SOURCE_TYPES:
            errs.append(f"streams.{sid}.sourceType must be one of {list(mc.SOURCE_TYPES)}")
        elif st == "raw-transcript":
            warns.append(f"streams.{sid}.sourceType is raw-transcript: reserved, extract rules for raw transcripts are not built in v1")
    policy = (cfg.get("dataPolicy") or {}).get("licenceBasis", "")
    if policy not in LICENCE_BASES:
        errs.append("dataPolicy.licenceBasis must be 'client' or 'epam-with-nda' (confirm the licence/NDA basis before ingesting meeting records)")
    elif policy == "epam-with-nda" and not (cfg["dataPolicy"].get("ndaReference") or "").strip():
        warns.append("dataPolicy.ndaReference is empty (record the NDA reference for epam-with-nda)")
    for i, item in enumerate(cfg.get("claimsToAvoid") or []):
        try:
            re.compile(item.get("pattern", ""))
        except re.error as e:
            errs.append(f"claimsToAvoid[{i}].pattern is not a valid regex: {e}")
    return errs, warns


def main() -> int:
    try:
        cfg = mc.load_config()
    except FileNotFoundError as e:
        print(f"ERROR {e}")
        return 1
    errs, warns = check(cfg)
    for w in warns:
        print(f"WARN  {w}")
    for e in errs:
        print(f"ERROR {e}")
    print(f"{len(errs)} error(s), {len(warns)} warning(s)")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
