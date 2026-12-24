"""Tests for the haql-45q MRV packager.

stdlib ``unittest`` only — matches the other haql tools and runs on the
embedded (pip-less) interpreter. The demo directory is the end-to-end specimen;
rules, balances and credits are asserted against its planted imperfections.

Test inventory:
  * domain rates (post-IRA vs inflation-adjusted, missing-year refusal, window)
  * calendar (Subpart RR March 31 deadline)
  * demo write (four CSVs + config, file names)
  * rules (each planted issue fires; the quiet balance stays quiet; QC
    foundation produces no findings on the demo)
  * credits (storage $85, DAC $180, pre-IRA table, Form-8933-shaped CSV)
  * certpack + html (JSON round-trip, totals, self-contained page)
  * cli (end-to-end run, outputs written, --list-rules, --rule filter)
  * license (interactive activation mirror, non-TTY suppression,
    --require-license gate)
"""

from __future__ import annotations

import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from haql_qc.schema import Severity

from haql_45q import cli as cli_mod
from haql_45q.certpack import build_cert_pack, to_json
from haql_45q.credits import compute_credits
from haql_45q.domain.calendar import subpart_rr_due
from haql_45q.domain.rates import CREDIT_WINDOW_YEARS, credit_rate
from haql_45q.htmlreport import render_html
from haql_45q.massbalance import annual_balances
from haql_45q.storage import storage_report


def ids_of(issues) -> list[str]:
    return [i.rule_id for i in issues]


class _V:
    """Demo numbers as constants, documented in one place."""

    CAPTURE_MONTHLY = 8300.0
    INJECTION_MONTHLY = 8260.0
    EMISSIONS_QUARTERLY = 100.0
    CAPTURED = CAPTURE_MONTHLY * 12              # 99,600
    INJECTED = INJECTION_MONTHLY * 12            # 99,120
    EMISSIONS = EMISSIONS_QUARTERLY * 3          # 300 (three planted quarters)
    STORED = INJECTED - EMISSIONS                # 98,820
    UNACCOUNTED = CAPTURED - INJECTED - EMISSIONS  # 180 (quiet)
    TOLERANCE = 0.05 * CAPTURED                  # 4,980
    CREDITS = STORED * 85.0                      # 8,399,700


class TestRates(unittest.TestCase):
    def test_post_ira_tiers(self) -> None:
        self.assertEqual(credit_rate(2026, disposition="storage")[0], 85.0)
        self.assertEqual(credit_rate(2026, disposition="utilization")[0], 60.0)
        self.assertEqual(credit_rate(2026, disposition="dac")[0], 180.0)

    def test_post_ira_by_default_and_modern_construction(self) -> None:
        for cons in (None, 2023, 2030):
            rate, source = credit_rate(2026, construction_year=cons)
            self.assertEqual(rate, 85.0)
            self.assertIn("Inflation Reduction Act", source)

    def test_pre_ira_inflation_adjusted(self) -> None:
        rate, source = credit_rate(2024, construction_year=2018)
        self.assertEqual(rate, 63.71)
        self.assertIn("inflation adjustment", source)

    def test_missing_year_refuses_to_guess(self) -> None:
        self.assertIsNone(credit_rate(2016, construction_year=2018))

    def test_window_spans_twelve_years_inclusive(self) -> None:
        self.assertEqual(CREDIT_WINDOW_YEARS, 12)
        self.assertEqual(len([y for y in range(2026, 2026 + CREDIT_WINDOW_YEARS)]), 12)

    def test_unknown_disposition_rejected(self) -> None:
        with self.assertRaises(ValueError):
            credit_rate(2026, disposition="bogus")


class TestCalendar(unittest.TestCase):
    def test_subpart_rr_due_march_31(self) -> None:
        d = subpart_rr_due(2026)
        self.assertEqual(d.label, "GHGRP-RR")
        self.assertEqual(d.due.isoformat(), "2027-03-31")
        self.assertIn("§98.167", d.note)


def _demo_dir(tmp: Path) -> Path:
    from haql_45q.demo import write_demo
    return write_demo(tmp / "demo")


def _demo_data(tmp: Path):
    from haql_45q.cli import _load_facility
    return _load_facility(_demo_dir(tmp))


class TestDemo(unittest.TestCase):
    def test_writes_the_four_files_and_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d = _demo_dir(Path(tmp))
            for name in ("capture.csv", "injection.csv", "monitoring.csv",
                         "lab.csv", "config.json"):
                self.assertTrue((d / name).is_file(), name)

    def test_balances_match_the_mass_balance(self) -> None:
        data = _demo_data(Path(tempfile.gettempdir()))
        bal = annual_balances(data.capture.rows, data.injection.rows,
                              data.monitoring.rows)
        b = bal[2026]
        self.assertAlmostEqual(b.captured_mt, _V.CAPTURED)
        self.assertAlmostEqual(b.injected_mt, _V.INJECTED)
        self.assertAlmostEqual(b.emissions_mt, _V.EMISSIONS)
        self.assertAlmostEqual(b.stored_mt, _V.STORED)
        self.assertAlmostEqual(b.unaccounted_mt, _V.UNACCOUNTED)
        self.assertLess(abs(b.unaccounted_mt), _V.TOLERANCE)


class TestRules(unittest.TestCase):
    def _demo_issues(self, tmp: Path):
        from haql_45q.rules import run_all
        return run_all(_demo_data(tmp))

    def test_planted_issues_are_found(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            found = set(ids_of(self._demo_issues(Path(tmp))))
            for rid in (
                "RQ100_MULTIPLE_FORMATIONS",
                "RQ101_FORMATION_INCONSISTENT",
                "RQ102_LEAK_EVENT",
                "RQ103_DEPTH_UNREPORTED",
                "RQ201_QUARTER_COVERAGE",
                "RQ203_LAB_COVERAGE",
            ):
                self.assertIn(rid, found, rid)

    def test_clean_facility_stays_clean(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            found = set(ids_of(self._demo_issues(Path(tmp))))
            for rid in (
                "RQ001_NO_CAPTURE", "RQ002_NO_INJECTION", "RQ010_UNACCOUNTED_CO2",
                "RQ011_EMISSIONS_EXCEED_INJECTION", "RQ012_EMISSIONS_GAP",
                "RQ013_NO_FORMATION", "RQ200_NO_MONITORING", "RQ202_NO_LAB",
                "RQ210_MVA_PLAN", "RQ230_PRE_IRA_RATES",
                "RQ231_CONSTRUCTION_AFTER_DEADLINE", "RQ232_OUTSIDE_CREDIT_WINDOW",
                "RQ300_NEGATIVE_QUANTITY", "RQ301_RATE_MISSING",
                "RQ304_STORAGE_WITHOUT_INJECTION",
            ):
                self.assertNotIn(rid, found, rid)
            # the QC foundation layer has nothing to say about generated data
            clean = all(
                not i.rule_id.startswith("QC")
                for i in self._demo_issues(Path(tmp))
            )
            self.assertTrue(clean)

    def test_unaccounted_rule_weight_and_context(self) -> None:
        from haql_45q.massbalance import YearBalance
        from haql_45q.rules import _unaccounted_finding
        hot = YearBalance(2026, captured_mt=1000.0, injected_mt=100.0,
                          emissions_mt=0.0)
        i = _unaccounted_finding(hot)
        self.assertEqual(i.rule_id, "RQ010_UNACCOUNTED_CO2")
        self.assertEqual(i.severity, Severity.HIGH)
        self.assertEqual(i.context["unaccounted_mt"], 900.0)
        self.assertEqual(i.context["tolerance_mt"], 50.0)

    def test_overdue_report_with_filing_evidence_is_quiet(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = _demo_data(Path(tmp))
            data.config["reporting_year"] = 2023
            found = set(ids_of(__import__("haql_45q.rules", fromlist=["run_all"]).run_all(data)))
            self.assertIn("RQ220_REPORTING_DEADLINE", found)
            data.config["subpart_rr_filed"] = True
            found = set(ids_of(__import__("haql_45q.rules", fromlist=["run_all"]).run_all(data)))
            self.assertNotIn("RQ220_REPORTING_DEADLINE", found)

    def test_overdue_report_with_iso_filing_date_is_quiet(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = _demo_data(Path(tmp))
            data.config["reporting_year"] = 2023
            data.config["subpart_rr_filed_date"] = "2024-03-28"
            found = set(ids_of(__import__("haql_45q.rules", fromlist=["run_all"]).run_all(data)))
            self.assertNotIn("RQ220_REPORTING_DEADLINE", found)

    def test_no_lab_does_not_duplicate_quarter_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = _demo_data(Path(tmp))
            data.lab.rows = []
            found = ids_of(__import__("haql_45q.rules", fromlist=["run_all"]).run_all(data))
            self.assertIn("RQ202_NO_LAB", found)
            self.assertNotIn("RQ203_LAB_COVERAGE", found)

    def test_unknown_rule_rejected(self) -> None:
        from haql_45q.rules import run_all
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(KeyError):
                run_all(_demo_data(Path(tmp)), rule_ids=["RQ999"])


class TestCredits(unittest.TestCase):
    def test_demo_storage_total(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = _demo_data(Path(tmp))
            bal = annual_balances(data.capture.rows, data.injection.rows,
                                  data.monitoring.rows)
            sched = compute_credits(bal, data.config)
            self.assertEqual(len(sched.entries), 1)
            e = sched.entries[0]
            self.assertEqual(e.year, 2026)
            self.assertEqual(e.rate_per_mt, 85.0)
            self.assertAlmostEqual(e.quantity_mt, _V.STORED)
            self.assertAlmostEqual(e.credit_usd, _V.CREDITS)
            self.assertEqual(e.window_ordinal, 1)

    def test_dac_rate_applied_to_disposition(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = _demo_data(Path(tmp))
            bal = annual_balances(data.capture.rows, data.injection.rows,
                                  data.monitoring.rows)
            data.config["disposition"] = "dac"
            sched = compute_credits(bal, data.config)
            self.assertEqual(sched.entries[0].rate_per_mt, 180.0)

    def test_pre_ira_rate_is_credit_source(self) -> None:
        from haql_45q.massbalance import YearBalance
        bal = {2024: YearBalance(2024, 100.0, 90.0, 0.0)}
        sched = compute_credits(
            bal, {"disposition": "storage", "construction_start_year": 2018})
        self.assertEqual(len(sched.entries), 1)
        self.assertEqual(sched.entries[0].rate_per_mt, 63.71)
        self.assertAlmostEqual(sched.entries[0].credit_usd, 90.0 * 63.71)

    def test_unpublished_year_skipped_not_guessed(self) -> None:
        from haql_45q.massbalance import YearBalance
        bal = {2016: YearBalance(2016, 100.0, 90.0, 0.0)}
        sched = compute_credits(
            bal, {"disposition": "storage", "construction_start_year": 2014})
        self.assertEqual(sched.entries, [])
        self.assertIn("rate not published", sched.skipped_years[2016])

    def test_credits_csv_shape(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = _demo_data(Path(tmp))
            bal = annual_balances(data.capture.rows, data.injection.rows,
                                  data.monitoring.rows)
            sched = compute_credits(bal, data.config)
            from haql_45q.credits import credits_csv
            text = credits_csv(sched)
            lines = text.rstrip("\n").split("\n")
            self.assertEqual(lines[0].split(",")[0], "year")
            self.assertEqual(len(lines), 2)          # header + one credit year
            self.assertEqual(lines[1].split(",")[3], f"{_V.STORED:.2f}")


class TestCertPack(unittest.TestCase):
    def _pack(self, tmp: Path) -> dict:
        from haql_qc.schema import AuditReport

        from haql_45q.rules import run_all
        data = _demo_data(tmp)
        issues = run_all(data)
        bal = annual_balances(data.capture.rows, data.injection.rows,
                              data.monitoring.rows)
        storage = storage_report(bal, data.injection.rows)
        from haql_45q.mrvplan import MonitoringReport, coverage_for, mva_facts
        years = sorted(bal) or []
        mon = MonitoringReport(
            coverage=coverage_for(data.monitoring.rows, data.lab.rows, years),
            plan=mva_facts(data.config),
        )
        credits = compute_credits(bal, data.config)
        audit = AuditReport(
            tool="haql-45q", tool_version="t", input_path=str(tmp),
            input_sha256="x", run_started="2026-01-01T00:00:00+00:00",
            issues=issues,
        )
        return build_cert_pack(data, audit, bal, storage, mon, credits)

    def test_pack_json_roundtrip_and_totals(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pack = self._pack(Path(tmp))
            loaded = json.loads(to_json(pack))
            self.assertEqual(loaded["tool"], "haql-45q")
            self.assertAlmostEqual(loaded["credits"]["total_usd"], _V.CREDITS)
            self.assertAlmostEqual(loaded["credits"]["total_mt"], _V.STORED)
            self.assertAlmostEqual(loaded["storage"]["total_stored_mt"], _V.STORED)
            self.assertEqual(loaded["reporting"]["subpart_rr_due"], "2027-03-31")
            rule_ids = {i["rule_id"] for i in loaded["issues"]}
            self.assertIn("RQ102_LEAK_EVENT", rule_ids)

    def test_html_self_contained(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pack = self._pack(Path(tmp))
            html = render_html(pack)
            self.assertIn("<!doctype html>", html)
            self.assertIn("certification", html)
            self.assertIn("RQ102_LEAK_EVENT", html)
            self.assertNotIn("http://", html)
            self.assertNotIn("https://", html)


class TestCLI(unittest.TestCase):
    def _run(self, argv: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("haql_45q.cli.sys.stdin",
                        mock.Mock(isatty=lambda: False)), \
             redirect_stdout(out), redirect_stderr(err):
            code = cli_mod.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_list_rules(self) -> None:
        code, text, _err = self._run(["--list-rules"])
        self.assertEqual(code, 0)
        self.assertIn("RQ010_UNACCOUNTED_CO2", text)
        self.assertIn("RQ301_RATE_MISSING", text)

    def test_demo_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = _demo_dir(Path(tmp))
            out_dir = Path(tmp) / "out"
            code, text, _err = self._run([
                str(data_dir), "--no-open", "-o", str(out_dir),
            ])
            self.assertEqual(code, 0, text)
            self.assertIn("credits", text)
            self.assertTrue((out_dir / "cert-pack.json").is_file())
            self.assertTrue((out_dir / "cert-pack.html").is_file())
            self.assertTrue((out_dir / "credits.csv").is_file())
            pack = json.loads((out_dir / "cert-pack.json").read_text())
            self.assertAlmostEqual(pack["credits"]["total_usd"], _V.CREDITS)

    def test_rule_filter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = _demo_dir(Path(tmp))
            out_dir = Path(tmp) / "out"
            code, text, _err = self._run([
                str(data_dir), "--no-open", "-o", str(out_dir),
                "--rule", "RQ102_LEAK_EVENT",
            ])
            self.assertEqual(code, 0, text)
            pack = json.loads((out_dir / "cert-pack.json").read_text())
            ids = [i["rule_id"] for i in pack["issues"]]
            self.assertIn("RQ102_LEAK_EVENT", ids)
            self.assertNotIn("RQ101_FORMATION_INCONSISTENT", ids)

    def test_unknown_rule_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = _demo_dir(Path(tmp))
            code, _out, err = self._run([
                str(data_dir), "--no-open", "--rule", "RQ999"])
            self.assertEqual(code, 2)
            self.assertIn("unknown rule(s)", err)

    def test_missing_config_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "empty"
            d.mkdir()
            code, _out, err = self._run([str(d), "--no-open"])
            self.assertEqual(code, 2)
            self.assertIn("config", err)

    def test_fail_on_high_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = _demo_dir(Path(tmp))
            out_dir = Path(tmp) / "out"
            code, text, _err = self._run([
                str(data_dir), "--no-open", "-o", str(out_dir),
                "--fail-on", "high",
            ])
            self.assertEqual(code, 1, text)


class TestInteractiveLicenseActivation(unittest.TestCase):
    """First-run activation: same flow as haql-qc and haql-rrc, gated on TTY."""

    SEED = b"\x5a" * 32

    def _run(self, argv: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli_mod.main(argv)
        return code, out.getvalue(), err.getvalue()

    def _patched_license_env(self) -> "object":
        import contextlib

        from haql_qc import licensing

        saved = {}
        for k in ("HAQL_LICENSE", "HAQL_LICENSE_FILE"):
            saved[k] = os.environ.get(k)
            os.environ.pop(k, None)

        @contextlib.contextmanager
        def _ctx():
            root = tempfile.TemporaryDirectory()
            patched = tuple(Path(root.name) / f"license_{i}.key" for i in range(2))
            try:
                with mock.patch.object(
                    licensing, "DEFAULT_LICENSE_PATHS", patched
                ), mock.patch.object(
                    licensing, "EMBEDDED_PUBLIC_KEY",
                    _license_public_key(self.SEED),
                ):
                    yield patched
            finally:
                root.cleanup()
                for k, v in saved.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v

        return _ctx()

    @staticmethod
    def _fake_tty(text: str) -> "object":
        import contextlib

        @contextlib.contextmanager
        def _ctx():
            stdin = mock.Mock()
            stdin.isatty.return_value = True
            with mock.patch("haql_45q.cli.sys.stdin", stdin), mock.patch(
                "haql_45q.cli.input", side_effect=[text]
            ):
                yield
        return _ctx()

    def _token(self, **over) -> str:
        import secrets

        from tests.test_licensing import good_payload, mint

        over.setdefault("prods", ["45q"])
        over.setdefault("lic_id", secrets.token_hex(16))
        over.setdefault("nonce", secrets.token_hex(16))
        return mint(good_payload(**over), seed=self.SEED)

    def _facility(self) -> str:
        d = tempfile.mkdtemp()
        from haql_45q.demo import write_demo
        write_demo(Path(d) / "demo")
        self.addCleanup(
            lambda: shutil.rmtree(d, ignore_errors=True)
            if os.path.exists(d)
            else None
        )
        return str(Path(d) / "demo")

    def test_first_run_prompts_and_saves_pasted_key(self) -> None:
        with self._patched_license_env() as default_paths, self._fake_tty(
            self._token()
        ):
            code, output, _err = self._run(
                [self._facility(), "--no-open", "-o",
                 tempfile.mkdtemp()])
            self.assertEqual(code, 0, output)
            self.assertIn("License saved", output)
            self.assertTrue(default_paths[0].exists())
            self.assertTrue(
                default_paths[0].read_text(encoding="utf-8").startswith("HAQL2.")
            )

    def test_invalid_key_rejected_and_still_runs(self) -> None:
        with self._patched_license_env() as default_paths, self._fake_tty(
            "HAQL1.junk.garbage"
        ):
            code, output, _err = self._run(
                [self._facility(), "--no-open", "-o", tempfile.mkdtemp()])
            self.assertEqual(code, 0, output)
            self.assertIn("rejected", output)
            self.assertFalse(default_paths[0].exists())

    def test_enter_continues_in_evaluation_mode(self) -> None:
        with self._patched_license_env() as default_paths, self._fake_tty(""):
            code, output, _err = self._run(
                [self._facility(), "--no-open", "-o", tempfile.mkdtemp()])
            self.assertEqual(code, 0, output)
            self.assertIn("evaluation mode", output)
            self.assertFalse(default_paths[0].exists())

    def test_non_tty_never_prompts(self) -> None:
        with self._patched_license_env() as default_paths, mock.patch(
            "haql_45q.cli.sys.stdin", mock.Mock(isatty=lambda: False)
        ), mock.patch(
            "haql_45q.cli.input",
            side_effect=AssertionError("must not prompt on a non-TTY"),
        ):
            code, output, _err = self._run(
                [self._facility(), "--no-open", "-o", tempfile.mkdtemp()])
            self.assertEqual(code, 0, output)
            self.assertNotIn("Paste your license", output)
            self.assertFalse(default_paths[0].exists())

    def test_require_license_blocks_without_one(self) -> None:
        with self._patched_license_env(), mock.patch(
            "haql_45q.cli.sys.stdin", mock.Mock(isatty=lambda: False)
        ):
            code, _out, err = self._run(
                [self._facility(), "--no-open", "--require-license",
                 "-o", tempfile.mkdtemp()])
            self.assertEqual(code, 3)
            self.assertIn("license required", err)

    def test_require_license_allows_valid_one(self) -> None:
        with self._patched_license_env() as default_paths, self._fake_tty(
            self._token()
        ):
            code, output, _err = self._run(
                [self._facility(), "--no-open", "--require-license",
                 "-o", tempfile.mkdtemp()])
            self.assertEqual(code, 0, output)
            self.assertTrue(default_paths[0].exists())


def _license_public_key(seed: bytes) -> bytes:
    from tests.test_licensing import public_key
    return public_key(seed)


if __name__ == "__main__":
    unittest.main()