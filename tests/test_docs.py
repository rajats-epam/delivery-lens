#!/usr/bin/env python3
"""Phase 6: the delivery manager docs stay consistent with the product.
Run: python tests/test_docs.py
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DOCS = REPO / "docs"
SKILLS = sorted(p.name for p in (REPO / "core" / "skills").iterdir() if p.is_dir())


class DocsTest(unittest.TestCase):
    def test_guide_covers_every_command(self):
        text = (DOCS / "DM-GUIDE.md").read_text(encoding="utf-8")
        for name in SKILLS:
            self.assertRegex(text, r"`" + re.escape(name) + r"[ `]", f"DM-GUIDE missing command {name}")

    def test_pilot_docs_exist_and_link(self):
        for f in ("DM-GUIDE.md", "PILOT.md", "SECURITY-CHECK.md"):
            self.assertTrue((DOCS / f).is_file(), f)
        self.assertIn("SECURITY-CHECK.md", (DOCS / "PILOT.md").read_text(encoding="utf-8"))
        self.assertIn("SECURITY-CHECK.md", (DOCS / "DM-GUIDE.md").read_text(encoding="utf-8"))

    def test_security_doc_says_unconfirmed(self):
        self.assertIn("not confirmed", (DOCS / "SECURITY-CHECK.md").read_text(encoding="utf-8").lower())

    def test_no_network_claim_holds(self):
        for p in (REPO / "core" / "scripts").glob("*.py"):
            src = p.read_text(encoding="utf-8")
            self.assertNotRegex(src, r"^\s*(import|from)\s+(urllib|requests|socket|http)\b", p.name)


if __name__ == "__main__":
    unittest.main()
