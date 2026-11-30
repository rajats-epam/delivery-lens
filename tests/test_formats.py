#!/usr/bin/env python3
"""Phase 4: own-format mapping (Excel / CSV / Markdown), sync safety, PPT + report mapping, SoW seeding.
Run: python tests/test_formats.py   (Excel tests skip if openpyxl is missing)
"""

from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

try:
    import openpyxl
    from openpyxl.styles import Font
except ImportError:  # pragma: no cover
    openpyxl = None

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = REPO / "core" / "scripts"
SAMPLE = REPO / "core" / "examples" / "sample-project"


def run(script: str, ws: Path, *args: str) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k != "DL_WORKSPACE"}
    env["DL_WORKSPACE"] = str(ws)
    return subprocess.run([sys.executable, str(SCRIPTS / script), *args], cwd=str(ws), env=env,
                          capture_output=True, text=True, encoding="utf-8")


def dm(ws: Path, *args: str) -> subprocess.CompletedProcess:
    return run("dl_map.py", ws, *args)


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="dl-fmt-"))
        self.ws = self.tmp / "ws"
        shutil.copytree(SAMPLE, self.ws)
        # empty WBS and actions so imports seed them
        self.empty_tables()

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def empty_tables(self) -> None:
        for rel, head in (("plan/wbs-working.md", "| WS"), ("logs/actions.md", "| ACT-")):
            p = self.ws / rel
            p.write_text("\n".join(ln for ln in p.read_text(encoding="utf-8").splitlines() if not ln.startswith(head)) + "\n",
                         encoding="utf-8")

    def read_md_ids(self, rel: str) -> list[str]:
        return [ln.split("|")[1].strip() for ln in (self.ws / rel).read_text(encoding="utf-8").splitlines()
                if ln.startswith("| WS") or ln.startswith("| ACT-")]

    def set_cell(self, rel: str, row_id: str, column: str, value: str) -> None:
        """Edit one cell of a canonical Markdown table row (found by its ID), unlike a blind text replace."""
        p = self.ws / rel
        lines = p.read_text(encoding="utf-8").splitlines()
        head = next(ln for ln in lines if ln.startswith("| ID |"))
        cols = [c.strip() for c in head.strip("|").split("|")]
        for i, ln in enumerate(lines):
            if ln.startswith(f"| {row_id} |"):
                cells = [c.strip() for c in ln.strip().strip("|").split("|")]
                cells[cols.index(column)] = value
                lines[i] = "| " + " | ".join(cells) + " |"
        p.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def write_mapping(self, art: str, mapping: dict) -> None:
        p = self.ws / "plan" / "formats" / f"{art}.mapping.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(mapping), encoding="utf-8")


@unittest.skipIf(openpyxl is None, "openpyxl not installed")
class ExcelWbs(Base):
    def make_xlsx(self) -> Path:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Plan"
        ws.append(["Our Project Plan"])
        ws.append(["Task ID", "Task", "Lead", "Wk", "Start Date", "Finish", "State", "Comments", "RAG"])
        for c in ws[2]:
            c.font = Font(bold=True)
        for r in (("1.1", "Set up environments", "Alex", "W1-W2", dt.date(2026, 10, 12), dt.date(2026, 10, 23), "Complete", "env verified", "G"),
                  ("2.1", "Build integration service", "Sam", "W3-W5", dt.date(2026, 10, 26), dt.date(2026, 11, 20), "WIP", "module 2 demoed", "A"),
                  ("2.2", "Data migration scripts", "Jo", "W4-W6", dt.date(2026, 11, 2), dt.date(2026, 11, 27), "Todo", "waiting on data", "A")):
            ws.append(list(r))
        for row in ws.iter_rows(min_row=3, min_col=5, max_col=6):
            for c in row:
                c.number_format = "dd/mm/yyyy"
        (self.ws / "own").mkdir()
        p = self.ws / "own" / "wbs.xlsx"
        wb.save(p)
        return p

    def setup_mapping(self) -> None:
        self.make_xlsx()
        r = dm(self.ws, "propose", "--artefact", "wbs", "own/wbs.xlsx", "--header-row", "2", "--write")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_propose_matches_columns_and_values(self) -> None:
        self.make_xlsx()
        r = dm(self.ws, "propose", "--artefact", "wbs", "own/wbs.xlsx", "--header-row", "2")
        out = json.loads(r.stdout)
        m = out["mapping"]
        self.assertEqual(m["fields"]["Work item"], "Task")
        self.assertEqual(m["fields"]["Owner"], "Lead")
        self.assertEqual(m["fields"]["Status"], "State")
        self.assertEqual(m["idPrefix"], "WS")
        self.assertEqual(m["valueMaps"]["Status"], {"Done": "Complete", "In progress": "WIP", "Not started": "Todo"})
        self.assertIn("RAG", out["unmappedTheirColumns"])
        self.assertEqual(out["validation"]["errors"], [])

    def test_import_seeds_canonical_and_export_is_idempotent(self) -> None:
        self.setup_mapping()
        dry = dm(self.ws, "import", "--artefact", "wbs")
        self.assertIn("3 new", dry.stdout)
        self.assertEqual(self.read_md_ids("plan/wbs-working.md"), [])  # dry run wrote nothing
        r = dm(self.ws, "import", "--artefact", "wbs", "--apply")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.read_md_ids("plan/wbs-working.md"), ["WS1.1", "WS2.1", "WS2.2"])
        text = (self.ws / "plan/wbs-working.md").read_text(encoding="utf-8")
        self.assertIn("| WS2.1 | Build integration service | — | Sam | W3-W5 | 26 Oct | 20 Nov | In progress |", text)
        self.assertEqual(run("validate_ingest.py", self.ws, "--no-views").returncode, 0)
        ex = dm(self.ws, "export", "--artefact", "wbs")
        self.assertIn("0 new, 0 changed, 3 unchanged", ex.stdout)

    def test_export_updates_only_mapped_cells_and_keeps_layout(self) -> None:
        self.setup_mapping()
        dm(self.ws, "import", "--artefact", "wbs", "--apply")
        p = self.ws / "plan/wbs-working.md"
        self.set_cell("plan/wbs-working.md", "WS2.1", "Status", "Done")
        s = p.read_text(encoding="utf-8")
        s = s.rstrip("\n") + "\n| WS3.1 | UAT | Test | Pat | W7 | 23 Nov | 4 Dec | Not started | 0 of 1 | — | — | — | 18 Nov |\n"
        p.write_text(s, encoding="utf-8")
        r = dm(self.ws, "export", "--artefact", "wbs", "--apply")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        wb = openpyxl.load_workbook(self.ws / "own" / "wbs.xlsx")
        sh = wb["Plan"]
        rows = [tuple(c.value for c in row) for row in sh.iter_rows()]
        self.assertEqual(rows[0][0], "Our Project Plan")                 # title row above the header kept
        self.assertTrue(sh["A2"].font.b)                                  # header formatting kept
        self.assertEqual(rows[3][6], "Complete")                          # their status word, not ours
        self.assertEqual(rows[3][8], "A")                                 # unmapped column untouched
        self.assertEqual(rows[5][0], "3.1")                               # new row, key without our prefix
        self.assertEqual(rows[5][6], "Todo")
        self.assertIsInstance(rows[5][4], dt.datetime)                    # real date cell, not text
        self.assertEqual(sh["E6"].number_format, "dd/mm/yyyy")            # formatting copied from the row above
        self.assertTrue((self.ws / "own" / "wbs.xlsx.dl-backup").is_file())

    def test_conflict_is_flagged_and_nothing_is_overwritten(self) -> None:
        self.setup_mapping()
        dm(self.ws, "import", "--artefact", "wbs", "--apply")
        wb = openpyxl.load_workbook(self.ws / "own" / "wbs.xlsx")
        wb["Plan"]["H4"] = "dm edit"
        wb.save(self.ws / "own" / "wbs.xlsx")
        p = self.ws / "plan/wbs-working.md"
        p.write_text(p.read_text(encoding="utf-8").replace("module 2 demoed", "canonical edit"), encoding="utf-8")
        imp = dm(self.ws, "import", "--artefact", "wbs", "--apply")
        self.assertIn("conflict", imp.stdout)
        self.assertIn("canonical edit", p.read_text(encoding="utf-8"))
        exp = dm(self.ws, "export", "--artefact", "wbs", "--apply")
        self.assertIn("unresolved conflict", exp.stdout)
        self.assertEqual(openpyxl.load_workbook(self.ws / "own" / "wbs.xlsx")["Plan"]["H4"].value, "dm edit")

    def test_dm_only_change_flows_in_and_canonical_only_change_flows_out(self) -> None:
        self.setup_mapping()
        dm(self.ws, "import", "--artefact", "wbs", "--apply")
        wb = openpyxl.load_workbook(self.ws / "own" / "wbs.xlsx")
        wb["Plan"]["C5"] = "Priya"                                         # DM changes an owner
        wb.save(self.ws / "own" / "wbs.xlsx")
        self.assertIn("dm-file-changed", dm(self.ws, "status").stdout)
        r = dm(self.ws, "import", "--artefact", "wbs", "--apply")
        self.assertIn("Priya", r.stdout)
        self.assertIn("| Priya |", (self.ws / "plan/wbs-working.md").read_text(encoding="utf-8"))
        p = self.ws / "plan/wbs-working.md"
        p.write_text(p.read_text(encoding="utf-8").replace("20 Nov", "25 Nov", 1), encoding="utf-8")
        dm(self.ws, "export", "--artefact", "wbs", "--apply")
        end = openpyxl.load_workbook(self.ws / "own" / "wbs.xlsx")["Plan"]["F4"].value
        self.assertEqual((end.year, end.month, end.day), (2026, 11, 25))

    def test_formula_cells_are_never_overwritten(self) -> None:
        self.setup_mapping()
        dm(self.ws, "import", "--artefact", "wbs", "--apply")
        path = self.ws / "own" / "wbs.xlsx"
        wb = openpyxl.load_workbook(path)
        wb["Plan"]["G4"] = '=IF(1=1,"WIP","x")'          # their status is a formula
        wb.save(path)
        dm(self.ws, "import", "--artefact", "wbs", "--apply")    # re-baseline (cached value is empty: nothing imported)
        self.set_cell("plan/wbs-working.md", "WS2.1", "Status", "Done")
        r = dm(self.ws, "export", "--artefact", "wbs", "--apply")
        self.assertEqual(openpyxl.load_workbook(path)["Plan"]["G4"].value, '=IF(1=1,"WIP","x")')

    def test_empty_dm_cell_never_blanks_canonical(self) -> None:
        self.setup_mapping()
        dm(self.ws, "import", "--artefact", "wbs", "--apply")
        wb = openpyxl.load_workbook(self.ws / "own" / "wbs.xlsx")
        wb["Plan"]["H4"] = None
        wb.save(self.ws / "own" / "wbs.xlsx")
        dm(self.ws, "import", "--artefact", "wbs", "--apply")
        self.assertIn("module 2 demoed", (self.ws / "plan/wbs-working.md").read_text(encoding="utf-8"))

    def test_generate_ids_when_the_dm_file_has_none(self) -> None:
        wb = openpyxl.Workbook()
        sh = wb.active
        sh.append(["Activity", "Owner", "Stream", "Finish", "Status"])
        sh.append(["Design API", "Sam", "Build", dt.date(2026, 11, 20), "Done"])
        sh.append(["Build UI", "Jo", "Build", dt.date(2026, 11, 27), "In progress"])
        sh.append(["Run UAT", "Pat", "Test", dt.date(2026, 12, 4), "Not started"])
        (self.ws / "own").mkdir()
        wb.save(self.ws / "own" / "plan.xlsx")
        out = json.loads(dm(self.ws, "propose", "--artefact", "wbs", "own/plan.xlsx", "--write").stdout)
        self.assertTrue(out["mapping"].get("generateIds"))
        dm(self.ws, "import", "--artefact", "wbs", "--apply")
        self.assertEqual(self.read_md_ids("plan/wbs-working.md"), ["WS1.1", "WS1.2", "WS2.1"])
        dm(self.ws, "export", "--artefact", "wbs", "--apply")
        rows = list(openpyxl.load_workbook(self.ws / "own" / "plan.xlsx").active.iter_rows(values_only=True))
        self.assertEqual(rows[0][-1], "ID")                                # new key column added on the right
        self.assertEqual([r[-1] for r in rows[1:]], ["WS1.1", "WS1.2", "WS2.1"])   # canonical ids written back
        self.assertEqual(len(rows), 4)                                      # no duplicate rows appended

    def test_actions_excel_dates_and_side(self) -> None:
        wb = openpyxl.Workbook()
        sh = wb.active
        sh.append(["Ref", "Action item", "Who", "Deadline", "Status"])
        sh.append([1, "Share test data", "Chris", dt.date(2026, 11, 17), "Open"])
        sh.append([2, "Confirm UAT participants", "Pat", dt.date(2026, 11, 25), "Done"])
        (self.ws / "own").mkdir()
        wb.save(self.ws / "own" / "actions.xlsx")
        m = json.loads(dm(self.ws, "propose", "--artefact", "actions", "own/actions.xlsx", "--write").stdout)["mapping"]
        self.assertEqual(m["fields"]["Due"], "Deadline")
        self.assertEqual((m["idPrefix"], m["idPad"]), ("ACT-", 3))
        r = dm(self.ws, "import", "--artefact", "actions", "--apply")
        self.assertEqual(r.returncode, 0, r.stdout)
        text = (self.ws / "logs/actions.md").read_text(encoding="utf-8")
        self.assertIn("| ACT-001 | Share test data | Chris | ACME | internal |", text)  # Side from the owner
        self.assertIn("17 Nov 2026", text)
        self.assertEqual(run("validate_ingest.py", self.ws, "--no-views").returncode, 0)

    def test_ingest_apply_exports_to_the_own_file_and_init_warns_on_dm_edits(self) -> None:
        self.setup_mapping()
        dm(self.ws, "import", "--artefact", "wbs", "--apply")
        summary = (
            "# Ingest summary — 2026-11-18\nSource: inbox/main/2026-11-18.md\n\n## Decisions\n\n## Actions (ingest)\n"
            "| Owner | Due | Line | Audience | Side | Text |\n|---|---|---|---|---|---|\n\n## WBS signals\n- WS2.1 | line L1 | done | demo\n\n"
            "## RAID / dependencies\n\n## Evidence stated\n- demo held | line L1\n\n## Uncertainties\n")
        r = run("ingest_stage.py", self.ws, "init", "2026-11-18")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        stage = self.ws / ".ingest-staging" / "2026-11-18"
        (stage / "reports" / "daily" / "2026-11-18-ingest-summary.md").write_text(summary, encoding="utf-8")
        stage_ws = self.ws
        self.ws = stage  # edit the staged copy
        self.set_cell("plan/wbs-working.md", "WS2.1", "Status", "Done")
        self.set_cell("plan/wbs-working.md", "WS2.1", "Evidence", "Demo held 18 Nov")
        self.ws = stage_ws
        a = run("ingest_stage.py", self.ws, "apply", "2026-11-18", "--no-commit")
        self.assertEqual(a.returncode, 0, a.stdout + a.stderr)
        self.assertIn("export wbs", a.stdout)
        self.assertEqual(openpyxl.load_workbook(self.ws / "own" / "wbs.xlsx")["Plan"]["G4"].value, "Complete")
        wb = openpyxl.load_workbook(self.ws / "own" / "wbs.xlsx")
        wb["Plan"]["C3"] = "Zed"
        wb.save(self.ws / "own" / "wbs.xlsx")
        (self.ws / "inbox/main/2026-11-19.md").write_text("note\n", encoding="utf-8")
        init = run("ingest_stage.py", self.ws, "init", "2026-11-19")
        self.assertIn("was edited since the last sync", init.stdout)


class CsvAndMarkdown(Base):
    def test_csv_with_semicolons_and_european_dates(self) -> None:
        (self.ws / "own").mkdir()
        (self.ws / "own" / "wbs.csv").write_text(
            "Ref;Task;Lead;Start;End;State;Notes\n1.1;Set up;Alex;12/10/2026;23/10/2026;Complete;ok\n2.1;Build;Sam;26/10/2026;20/11/2026;WIP;going\n",
            encoding="utf-8")
        out = json.loads(dm(self.ws, "propose", "--artefact", "wbs", "own/wbs.csv", "--write").stdout)
        self.assertEqual(out["mapping"]["dateFormat"], "%d/%m/%Y")
        self.assertEqual(dm(self.ws, "import", "--artefact", "wbs", "--apply").returncode, 0)
        text = (self.ws / "plan/wbs-working.md").read_text(encoding="utf-8")
        self.assertIn("| WS2.1 | Build | — | Sam | — | 26 Oct | 20 Nov | In progress |", text)
        self.set_cell("plan/wbs-working.md", "WS2.1", "Status", "Done")
        self.set_cell("plan/wbs-working.md", "WS2.1", "End", "22 Nov")
        self.assertEqual(dm(self.ws, "export", "--artefact", "wbs", "--apply").returncode, 0)
        body = (self.ws / "own" / "wbs.csv").read_text(encoding="utf-8")
        self.assertTrue(body.startswith("Ref;Task;Lead;Start;End;State;Notes"))   # delimiter and order kept
        self.assertIn("2.1;Build;Sam;26/10/2026;22/11/2026;Complete;going", body)

    def test_markdown_table_in_the_dm_file(self) -> None:
        (self.ws / "own").mkdir()
        (self.ws / "own" / "plan.md").write_text(
            "# My plan\n\nSome intro text.\n\n## Tasks\n\n| # | Task | Lead | Status |\n|---|---|---|---|\n| 1.1 | Set up | Alex | Complete |\n| 2.1 | Build | Sam | WIP |\n\nFooter.\n",
            encoding="utf-8")
        out = json.loads(dm(self.ws, "propose", "--artefact", "wbs", "own/plan.md", "--section", "Tasks", "--write").stdout)
        self.assertEqual(out["mapping"]["fields"]["ID"], "#")
        dm(self.ws, "import", "--artefact", "wbs", "--apply")
        self.set_cell("plan/wbs-working.md", "WS2.1", "Status", "Done")
        dm(self.ws, "export", "--artefact", "wbs", "--apply")
        body = (self.ws / "own" / "plan.md").read_text(encoding="utf-8")
        self.assertIn("Some intro text.", body)
        self.assertIn("Footer.", body)
        self.assertIn("| 2.1 | Build | Sam | Complete |", body)


class MappingValidation(Base):
    def test_errors_are_reported(self) -> None:
        self.write_mapping("wbs", {"artefact": "wbs", "source": {"path": "x.csv", "format": "csv"},
                                   "fields": {"Work item": "Task", "Nope": "Col", "Owner": "Task"},
                                   "valueMaps": {"Status": {"Finished": "x"}}, "dateFormat": "%Q"})
        r = dm(self.ws, "validate", "--artefact", "wbs")
        self.assertEqual(r.returncode, 1)
        for needle in ("not a canonical field", "mapped to both", "key field", "not one of", ):
            self.assertIn(needle, r.stdout)

    def test_no_mapping_means_default_format(self) -> None:
        self.assertIn("no mapping", dm(self.ws, "validate").stdout)
        self.assertIn("default formats in use", dm(self.ws, "status").stdout)

    def test_file_outside_the_workspace_is_refused(self) -> None:
        outside = self.tmp / "outside.csv"
        outside.write_text("a,b\n1,2\n", encoding="utf-8")
        r = dm(self.ws, "inspect", str(outside))
        self.assertEqual(r.returncode, 1)
        self.assertIn("outside the workspace", r.stderr)


@unittest.skipIf(openpyxl is None, "openpyxl not installed")
class Seed(Base):
    def make_docx(self, path: Path) -> None:
        w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
        body = (f'<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Scope</w:t></w:r></w:p>'
                f'<w:p><w:r><w:t>Build the integration service.</w:t></w:r></w:p>'
                f'<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Phase</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Weeks</w:t></w:r></w:p></w:tc></w:tr>'
                f'<w:tr><w:tc><w:p><w:r><w:t>Build</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>3-5</w:t></w:r></w:p></w:tc></w:tr></w:tbl>')
        xml = f'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="{w}"><w:body>{body}</w:body></w:document>'
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("word/document.xml", xml)

    def test_extract_docx_xlsx_and_unsupported(self) -> None:
        self.make_docx(self.ws / "sow.docx")
        out = run("seed_baseline.py", self.ws, "extract", "sow.docx").stdout
        self.assertIn("## Scope", out)
        self.assertIn("| Build | 3-5 |", out)
        wb = openpyxl.Workbook()
        wb.active.append(["Phase", "Weeks"])
        wb.active.append(["UAT", "7"])
        wb.save(self.ws / "plan.xlsx")
        self.assertIn("| UAT | 7 |", run("seed_baseline.py", self.ws, "extract", "plan.xlsx").stdout)
        (self.ws / "sow.pdf").write_bytes(b"%PDF")
        r = run("seed_baseline.py", self.ws, "extract", "sow.pdf")
        self.assertEqual(r.returncode, 1)
        self.assertIn("PDF is not supported", r.stderr)

    def proposal(self, rows, **extra) -> Path:
        p = self.ws / "proposal.json"
        p.write_text(json.dumps({"rows": rows, **extra}), encoding="utf-8")
        return p

    def test_apply_writes_working_and_baseline(self) -> None:
        p = self.proposal([
            {"Work item": "Set up environments", "Workstream": "Foundation", "Owner": "Alex", "Plan week": "W1-W2", "Start": "12 Oct", "End": "23 Oct"},
            {"Work item": "Build integration service", "Workstream": "Build", "Plan week": "W3-W5"},
            {"Work item": "Run UAT", "Workstream": "Test", "Owner": "Pat", "Plan week": "W7"}],
            weekTitles={"1": "Mobilise", "3": "Build"})
        dry = run("seed_baseline.py", self.ws, "apply", str(p))
        self.assertEqual(dry.returncode, 0, dry.stdout)
        self.assertIn("dry-run", dry.stdout)
        self.assertIn("no owner stated", dry.stdout)
        self.assertEqual(self.read_md_ids("plan/wbs-working.md"), [])
        r = run("seed_baseline.py", self.ws, "apply", str(p), "--apply")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(self.read_md_ids("plan/wbs-working.md"), ["WS1.1", "WS2.1", "WS3.1"])
        text = (self.ws / "plan/wbs-working.md").read_text(encoding="utf-8")
        self.assertIn("| Unowned |", text)
        self.assertIn("| W1 | Mobilise |", text)
        self.assertIn("Not started", text)
        self.assertIn("WS3.1", (self.ws / "plan/wbs-baseline.md").read_text(encoding="utf-8"))
        self.assertEqual(run("validate_ingest.py", self.ws, "--no-views").returncode, 0)

    def test_validation_and_overwrite_protection(self) -> None:
        bad = self.proposal([{"Work item": "Too late", "Plan week": "W12"}, {"Work item": "A", "ID": "WS1.1"}, {"Work item": "B", "ID": "WS1.1"}])
        r = run("seed_baseline.py", self.ws, "apply", str(bad), "--apply")
        self.assertEqual(r.returncode, 1)
        self.assertIn("outside weeks 1 to 8", r.stdout)
        self.assertIn("duplicate ids", r.stdout)
        ok = self.proposal([{"Work item": "Only item", "Plan week": "W1"}])
        self.assertEqual(run("seed_baseline.py", self.ws, "apply", str(ok), "--apply").returncode, 0)
        again = run("seed_baseline.py", self.ws, "apply", str(ok), "--apply")
        self.assertEqual(again.returncode, 1)
        self.assertIn("refusing to overwrite", again.stdout)


class PptAndReportMapping(Base):
    def test_ppt_mapping_is_proposed_and_used_for_own_template_only(self) -> None:
        try:
            import pptx  # noqa: F401
        except ImportError:
            self.skipTest("python-pptx not installed")
        tpl = self.ws / "plan" / "formats" / "weekly-template.pptx"
        tpl.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / "core" / "templates" / "weekly-template.pptx", tpl)
        r = dm(self.ws, "ppt-propose", str(tpl), "--write")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        mp = json.loads(r.stdout)
        self.assertEqual(set(mp), {"tiles", "headers", "bodies"})
        self.assertEqual(set(mp["tiles"]), {"overall", "scope", "schedule"})
        ins = dm(self.ws, "ppt-inspect", str(tpl))
        self.assertIn('"id"', ins.stdout)
        report = "reports/weekly/2026-11-20-weekly-status.md"
        out = run("fill_weekly_pptx.py", self.ws, "--report", report, "--out", str(self.tmp / "a.pptx"))
        self.assertIn("(workspace)", out.stdout)
        self.assertIn("Mapping: shape ids", out.stdout)
        # a stale id fails clearly
        mp["bodies"]["left"] = 99999
        (self.ws / "plan/formats/weekly-template.mapping.json").write_text(json.dumps(mp), encoding="utf-8")
        bad = run("fill_weekly_pptx.py", self.ws, "--report", report, "--out", str(self.tmp / "b.pptx"))
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn("not on the slide", bad.stdout + bad.stderr)
        # the bundled default ignores a workspace mapping
        tpl.unlink()
        dflt = run("fill_weekly_pptx.py", self.ws, "--report", report, "--out", str(self.tmp / "c.pptx"))
        self.assertEqual(dflt.returncode, 0, dflt.stdout + dflt.stderr)
        self.assertNotIn("Mapping: shape ids", dflt.stdout)

    def test_report_render_uses_the_dm_headings_and_drops_internal_reasons(self) -> None:
        (self.ws / "plan" / "formats").mkdir(parents=True, exist_ok=True)
        (self.ws / "plan/formats/report.mapping.json").write_text(json.dumps({
            "headings": {"RAG": "Status", "Key accomplishments": "Done this week", "Planned for next week": "Coming up",
                         "Miscellaneous": "Other", "Dependency": "Needs from {client}"},
            "ragLabels": {"Green": "On track", "Amber": "At risk", "Red": "Off track"}, "outputSuffix": "custom"}), encoding="utf-8")
        r = dm(self.ws, "report-render", "reports/weekly/2026-11-20-weekly-status.md")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        out = (self.ws / "reports/weekly/2026-11-20-weekly-status-custom.md").read_text(encoding="utf-8")
        self.assertIn("## Status", out)
        self.assertIn("Overall: At risk", out)
        self.assertIn("Scope: On track", out)
        self.assertIn("## Done this week (16–20 Nov)", out)
        self.assertIn("## Coming up (23–27 Nov)", out)
        self.assertIn("### Other", out)
        self.assertIn("### Needs from Acme", out)
        self.assertNotIn("RAG reasons", out)
        self.assertNotIn("Module 2 delivered; migration waits", out)   # the internal reasons text is gone too


if __name__ == "__main__":
    unittest.main(verbosity=2)
