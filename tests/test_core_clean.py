#!/usr/bin/env python3
"""Phase 1 exit checks: no client-specific content in core/, and the config checker enforces the data policy.
Run: python tests/test_core_clean.py
"""

from __future__ import annotations

import copy
import os
import re
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CORE = REPO / "core"
os.environ["DL_WORKSPACE"] = str(CORE / "examples" / "sample-project")
sys.path.insert(0, str(CORE / "scripts"))
import check_config as cc  # noqa: E402
import dl_common as mc  # noqa: E402

# Strings from the source (VitalEdge) project that must never appear in the product core.
FORBIDDEN = re.compile(
    r"vitaledge|vital edge|maestro|komal|vikas|piyush|manideep|manveer|swaraj|chintan|graphify|intellidealer|"
    r"inbox/loop|01-plan|\.cursor|pilot ?[123]|ve-status",
    re.I,
)
FORBIDDEN_PPT = re.compile(FORBIDDEN.pattern + r"|textron|codegraph|deep ?seek|lansa|rajat", re.I)
TEXT_SUFFIXES = {".py", ".md", ".json", ".html", ".txt", ".ps1"}


class CoreIsClientFree(unittest.TestCase):
    def test_no_source_project_terms_in_core(self) -> None:
        hits: list[str] = []
        for p in CORE.rglob("*"):
            if not p.is_file() or p.suffix not in TEXT_SUFFIXES or "__pycache__" in p.parts:
                continue
            for n, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                m = FORBIDDEN.search(line)
                if m:
                    hits.append(f"{p.relative_to(REPO)}:{n}: {m.group(0)}")
        self.assertEqual(hits, [], "\n".join(hits[:20]))


    def test_default_pptx_template_is_client_free(self) -> None:
        import zipfile

        hits: list[str] = []
        for p in CORE.rglob("*.pptx"):
            with zipfile.ZipFile(p) as z:
                for name in z.namelist():
                    if name.endswith((".xml", ".rels")):
                        for m in FORBIDDEN_PPT.finditer(z.read(name).decode("utf-8", "ignore")):
                            hits.append(f"{p.relative_to(REPO)}:{name}: {m.group(0)}")
        self.assertEqual(hits, [], "\n".join(hits[:20]))


class ConfigChecker(unittest.TestCase):
    def good(self) -> dict:
        return copy.deepcopy(mc.load_config())

    def test_sample_config_is_valid(self) -> None:
        errs, warns = cc.check(self.good())
        self.assertEqual(errs, [])
        self.assertEqual(warns, [])

    def test_missing_licence_basis_is_an_error(self) -> None:
        cfg = self.good()
        cfg["dataPolicy"]["licenceBasis"] = ""
        errs, _ = cc.check(cfg)
        self.assertTrue(any("licenceBasis" in e for e in errs))

    def test_epam_licence_without_nda_reference_warns(self) -> None:
        cfg = self.good()
        cfg["dataPolicy"] = {"licenceBasis": "epam-with-nda", "ndaReference": ""}
        errs, warns = cc.check(cfg)
        self.assertEqual(errs, [])
        self.assertTrue(any("ndaReference" in w for w in warns))

    def test_unknown_org_and_bad_stream_template(self) -> None:
        cfg = self.good()
        cfg["people"]["NOPE"] = ["X"]
        cfg["streams"]["streams"]["main"]["pathTemplate"] = "inbox/main/file.md"
        errs, _ = cc.check(cfg)
        self.assertTrue(any("unknown org id" in e for e in errs))
        self.assertTrue(any("pathTemplate" in e for e in errs))


if __name__ == "__main__":
    unittest.main(verbosity=2)
