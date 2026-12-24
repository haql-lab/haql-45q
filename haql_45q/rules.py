"""45Q ruleset.

Two layers run over the same inputs:

1. **Foundation layer** — delegated to :func:`haql_qc.rules.run_all` over the
   capture and injection tables (structural checks, numeric parsing, units).
   A capture number that cannot be parsed is not ready to balance, so this
   always runs first.
2. **45Q layer** — the RQ checks below. They read only *computed* facts
   (annual balances, storage, credits, coverage), never raw rows, so a RQ
   finding and the number that produced it cannot drift apart. Where a rule
   names a row it is a *trace* (e.g. the leak-event row), not a fresh parse.

A rule NEVER edits data; it reports. IDs are permanent: adding a rule never
renumbers an existing one, because certification packs referencing them are
already in other people's hands.

Severity choices follow the consequence: a rule that can invalidate the 45Q
credit or the Subpart RR report is HIGH; a gap that only weakens the
certification is MEDIUM; a paperwork smell is LOW/INFO.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Iterable

from haql_qc.rules import run_all as qc_run_all
from haql_qc.schema import Issue, Severity

from . import ingest as _ing
from .credits import CreditSchedule
from .domain.rates import CONSTRUCTION_DEADLINE_YEAR
from .ingest import FacilityData
from .massbalance import UNACCOUNTED_TOLERANCE_FRACTION, YearBalance
from .mrvplan import MonitoringReport
from .storage import StorageReport

_RQ_AVAILABILITY = ("RQ001", "RQ002", "RQ012")
_RQ_BALANCE = ("RQ010", "RQ011")
_RQ_STORAGE = ("RQ013", "RQ100", "RQ101", "RQ102", "RQ103")
_RQ_COMPLIANCE = (
    "RQ200", "RQ201", "RQ202", "RQ203", "RQ210", "RQ220",
    "RQ230", "RQ231", "RQ232",
)
_RQ_CREDITS = ("RQ300", "RQ301", "RQ304")
RQ_SECTIONS = {
    "availability": _RQ_AVAILABILITY,
    "balance": _RQ_BALANCE,
    "storage": _RQ_STORAGE,
    "compliance": _RQ_COMPLIANCE,
    "credits": _RQ_CREDITS,
}


@dataclass
class Q45Context:
    """Everything the 45Q layer reads, all computed before any rule runs."""

    data: FacilityData
    balances: dict[int, YearBalance]
    storage: StorageReport
    credits: CreditSchedule
    monitoring: MonitoringReport


RQ_RULES: dict[str, Callable[[Q45Context], Iterable[Issue]]] = {}
RQ_RULE_META: dict[str, dict[str, str]] = {}


def rq_rule(
    rule_id: str,
    *,
    description: str,
    default_severity: Severity,
) -> Callable[
    [Callable[[Q45Context], Iterable[Issue]]],
    Callable[[Q45Context], Iterable[Issue]],
]:
    def wrap(
        fn: Callable[[Q45Context], Iterable[Issue]]
    ) -> Callable[[Q45Context], Iterable[Issue]]:
        RQ_RULES[rule_id] = fn
        RQ_RULE_META[rule_id] = {
            "description": description,
            "default_severity": default_severity.value,
        }
        return fn
    return wrap


def _issue(
    rule_id: str,
    severity: Severity,
    message: str,
    *,
    source_row: int = 0,
    well_id: str | None = None,
    date: str | None = None,
    column: str | None = None,
    observed: Any = None,
    expected: str | None = None,
    suggestion: str | None = None,
    context: dict[str, Any] | None = None,
) -> Issue:
    return Issue(
        rule_id=rule_id,
        well_id=well_id,
        date=date,
        severity=severity,
        message=message,
        source_row=source_row,
        column=column,
        observed=observed,
        expected=expected,
        suggestion=suggestion,
        original_value=observed if observed is not None else "",
        context=context or {},
    )


def _unaccounted_finding(b: YearBalance) -> Issue:
    tol = UNACCOUNTED_TOLERANCE_FRACTION * b.captured_mt
    return _issue(
        "RQ010_UNACCOUNTED_CO2", Severity.HIGH,
        f"unaccounted CO2 of {b.unaccounted_mt:,.1f} mt exceeds the "
        f"{UNACCOUNTED_TOLERANCE_FRACTION:.0%} tolerance "
        f"({tol:,.1f} mt) of captured CO2",
        date=str(b.year),
        observed=f"{b.unaccounted_mt:,.1f} mt",
        expected=f"|captured − injected − emissions| ≤ "
                 f"{UNACCOUNTED_TOLERANCE_FRACTION:.0%} of captured",
        suggestion="complete or correct the injection and Subpart RR emissions "
                   "records for the year",
        context={
            "year": b.year,
            "captured_mt": b.captured_mt,
            "injected_mt": b.injected_mt,
            "emissions_mt": b.emissions_mt,
            "stored_mt": b.stored_mt,
            "unaccounted_mt": b.unaccounted_mt,
            "tolerance_mt": tol,
        },
    )


# ---------------------------------------------------------------- availability

@rq_rule("RQ001_NO_CAPTURE",
         description="No capture rows at all",
         default_severity=Severity.CRITICAL)
def rq001_no_capture(ctx: Q45Context) -> Iterable[Issue]:
    if not ctx.data.capture.rows:
        yield _issue("RQ001_NO_CAPTURE", Severity.CRITICAL,
                     "no capture rows; mass balance cannot open",
                     expected="at least one row in capture.csv",
                     context={"required_column": _ing.CAPTURE_VALUE})


@rq_rule("RQ002_NO_INJECTION",
         description="No injection rows at all",
         default_severity=Severity.CRITICAL)
def rq002_no_injection(ctx: Q45Context) -> Iterable[Issue]:
    if not ctx.data.injection.rows:
        yield _issue("RQ002_NO_INJECTION", Severity.CRITICAL,
                     "no injection rows; nothing stored and no storage claim",
                     expected="at least one row in injection.csv",
                     context={"required_column": _ing.INJECTION_VALUE})


@rq_rule("RQ012_EMISSIONS_GAP",
         description="Subpart RR monitoring exists but records no emissions",
         default_severity=Severity.LOW)
def rq012_emissions_gap(ctx: Q45Context) -> Iterable[Issue]:
    if not ctx.data.monitoring.rows:
        return
    total = sum(b.emissions_mt for b in ctx.balances.values())
    if total == 0:
        yield _issue("RQ012_EMISSIONS_GAP", Severity.LOW,
                     "monitoring rows present but no emissions recorded; a "
                     "zero-emission claim needs the monitoring records to back it",
                     expected="a recorded emissions quantity, even zero by "
                              "accounting form")


# -------------------------------------------------------------------- balance

@rq_rule("RQ010_UNACCOUNTED_CO2",
         description="Unaccounted CO2, |captured − injected − emissions| "
                     "exceeding the 5% tolerance",
         default_severity=Severity.HIGH)
def rq010_unaccounted(ctx: Q45Context) -> Iterable[Issue]:
    for b in ctx.balances.values():
        tol = UNACCOUNTED_TOLERANCE_FRACTION * b.captured_mt
        if abs(b.unaccounted_mt) > tol:
            yield _unaccounted_finding(b)


@rq_rule("RQ011_EMISSIONS_EXCEED_INJECTION",
         description="Monitored emissions exceed total injection in a year",
         default_severity=Severity.HIGH)
def rq011_emissions_exceed_injection(ctx: Q45Context) -> Iterable[Issue]:
    for b in ctx.balances.values():
        if b.stored_mt < 0:
            yield _issue("RQ011_EMISSIONS_EXCEED_INJECTION", Severity.HIGH,
                         f"emissions ({b.emissions_mt:,.1f} mt) exceed injection "
                         f"({b.injected_mt:,.1f} mt); negative storage claim",
                         date=str(b.year),
                         observed=f"{b.stored_mt:,.1f} mt stored",
                         expected="stored = injected − emissions ≥ 0",
                         context={"year": b.year,
                                  "injected_mt": b.injected_mt,
                                  "emissions_mt": b.emissions_mt})


# -------------------------------------------------------------------- storage

@rq_rule("RQ013_NO_FORMATION",
         description="Injection rows carry no formation name",
         default_severity=Severity.HIGH)
def rq013_no_formation(ctx: Q45Context) -> Iterable[Issue]:
    for r in ctx.data.injection.rows:
        if not _ing.text(r, _ing.INJECTION_FORMATION):
            yield _issue("RQ013_NO_FORMATION", Severity.HIGH,
                         "injection row carries no formation name",
                         source_row=r.line, well_id=r.well_id, date=r.date,
                         column=_ing.INJECTION_FORMATION,
                         observed="",
                         expected="a storage formation name")
            return


@rq_rule("RQ100_MULTIPLE_FORMATIONS",
         description="Injections name more than one distinct formation",
         default_severity=Severity.HIGH)
def rq100_multiple_formations(ctx: Q45Context) -> Iterable[Issue]:
    counts = ctx.storage.formation_counts
    if len(counts) <= 1:
        return
    fmt = ", ".join(f"{f} ×{n}" for f, n in counts.most_common())
    yield _issue("RQ100_MULTIPLE_FORMATIONS", Severity.HIGH,
                 f"injection rows name {len(counts)} distinct formations "
                 f"({fmt}); a storage report cites one",
                 observed=sorted(counts),
                 expected="exactly one storage formation per facility",
                 suggestion="separate the facility files or record the "
                            "principal formation",
                 context={"formations": dict(counts)})


@rq_rule("RQ101_FORMATION_INCONSISTENT",
         description="Formation on a row differs from the config formation",
         default_severity=Severity.HIGH)
def rq101_formation_inconsistent(ctx: Q45Context) -> Iterable[Issue]:
    configured = str(ctx.data.config.get("storage_formation") or "").strip()
    if not configured:
        return
    for r in ctx.data.injection.rows:
        f = _ing.text(r, _ing.INJECTION_FORMATION)
        if f and f != configured:
            yield _issue("RQ101_FORMATION_INCONSISTENT", Severity.HIGH,
                         f"formation {f!r} differs from the configured "
                         f"storage formation {configured!r}",
                         source_row=r.line, well_id=r.well_id, date=r.date,
                         column=_ing.INJECTION_FORMATION,
                         observed=f,
                         expected=configured,
                         context={"config_formation": configured})


@rq_rule("RQ102_LEAK_EVENT",
         description="Subpart RR monitoring records a leak event",
         default_severity=Severity.HIGH)
def rq102_leak_event(ctx: Q45Context) -> Iterable[Issue]:
    for r in ctx.data.monitoring.rows:
        ev = _ing.text(r, _ing.MONITORING_LEAK)
        if ev:
            mr = r.num(_ing.MONITORING_EMISSIONS)
            yield _issue("RQ102_LEAK_EVENT", Severity.HIGH,
                         f"monitoring records a leak event: {ev}",
                         source_row=r.line,
                         column=_ing.MONITORING_LEAK,
                         observed=ev,
                         expected="no leak events (or a recorded emissions "
                                  "quantity when one occurred)",
                         suggestion="quantify the leak in EMISSIONS_MT and "
                                    "review whether it violates Subpart RR",
                         context={"emissions_mt": mr})


@rq_rule("RQ103_DEPTH_UNREPORTED",
         description="Injection row without a well depth",
         default_severity=Severity.LOW)
def rq103_depth_unreported(ctx: Q45Context) -> Iterable[Issue]:
    if _ing.INJECTION_DEPTH not in ctx.data.injection.columns:
        return
    for r in ctx.data.injection.rows:
        if r.num(_ing.INJECTION_DEPTH) is None:
            yield _issue("RQ103_DEPTH_UNREPORTED", Severity.LOW,
                         "injection row carries no well depth",
                         source_row=r.line, well_id=r.well_id, date=r.date,
                         column=_ing.INJECTION_DEPTH,
                         expected="a numeric DEPTH_M")


# ---------------------------------------------------------------- compliance

def _reporting_year(ctx: Q45Context) -> int | None:
    return _ing.reporting_year(ctx.data.config)


@rq_rule("RQ200_NO_MONITORING",
         description="No Subpart RR monitoring rows at all",
         default_severity=Severity.HIGH)
def rq200_no_monitoring(ctx: Q45Context) -> Iterable[Issue]:
    if not ctx.data.monitoring.rows:
        yield _issue("RQ200_NO_MONITORING", Severity.HIGH,
                     "no Subpart RR monitoring rows; quarterly coverage cannot "
                     "be demonstrated",
                     expected="monitoring.csv rows with REPORTING_YEAR, QUARTER")


@rq_rule("RQ201_QUARTER_COVERAGE",
         description="A reporting year is missing monitoring quarters",
         default_severity=Severity.HIGH)
def rq201_quarter_coverage(ctx: Q45Context) -> Iterable[Issue]:
    yr = _reporting_year(ctx)
    if yr is None:
        return
    for cov in ctx.monitoring.coverage:
        if cov.year != yr:
            continue
        for q in cov.monitoring_missing:
            yield _issue("RQ201_QUARTER_COVERAGE", Severity.HIGH,
                         f"no Subpart RR monitoring record for {yr} Q{q}; "
                         "quarterly coverage must be demonstrated",
                         date=str(yr),
                         expected="monitoring evidence for each quarter 1-4",
                         suggestion="complete the monitoring.csv rows for the "
                                    "missing quarter",
                         context={"year": yr, "quarter": q})


@rq_rule("RQ202_NO_LAB",
         description="No lab analysis rows at all",
         default_severity=Severity.MEDIUM)
def rq202_no_lab(ctx: Q45Context) -> Iterable[Issue]:
    if not ctx.data.lab.rows:
        yield _issue("RQ202_NO_LAB", Severity.MEDIUM,
                     "no lab analysis rows; CO2 purity is never evidenced",
                     expected="lab.csv rows with REPORTING_YEAR, QUARTER, "
                              "SAMPLE_ID, CO2_PURITY_PCT")


@rq_rule("RQ203_LAB_COVERAGE",
         description="A reporting year is missing lab quarters",
         default_severity=Severity.MEDIUM)
def rq203_lab_coverage(ctx: Q45Context) -> Iterable[Issue]:
    yr = _reporting_year(ctx)
    if yr is None:
        return
    # RQ202 already reports the total absence of lab evidence.  Emitting four
    # per-quarter RQ203 findings for the same gap would inflate one data gap
    # into five findings and obscure the material issue.
    if not ctx.data.lab.rows:
        return
    for cov in ctx.monitoring.coverage:
        if cov.year != yr:
            continue
        for q in cov.lab_missing:
            yield _issue("RQ203_LAB_COVERAGE", Severity.MEDIUM,
                         f"no lab analysis for {yr} Q{q}",
                         date=str(yr),
                         expected="a purity sample for each quarter 1-4",
                         suggestion="complete the lab.csv rows for the missing "
                                    "quarter",
                         context={"year": yr, "quarter": q})


@rq_rule("RQ210_MVA_PLAN",
         description="MVA plan not adequate (missing, undated, unnamed, "
                     "or not on Subpart RR)",
         default_severity=Severity.MEDIUM)
def rq210_mva_plan(ctx: Q45Context) -> Iterable[Issue]:
    plan = ctx.monitoring.plan
    if plan is None or plan.adequate:
        return
    missing: list[str] = []
    if plan is None or not plan.plan_text:
        missing.append("plan text")
    if plan is not None and not plan.plan_dated:
        missing.append("a dated (year) plan")
    if plan is not None and not plan.plan_named:
        missing.append("a named plan")
    if plan is not None and not plan.subpart_rr:
        missing.append("Subpart RR coverage")
    yield _issue("RQ210_MVA_PLAN", Severity.MEDIUM,
                 "MVA plan is not adequate: missing "
                 + (", ".join(missing) if missing else "required parts"),
                 expected="a dated, named monitoring-verification-accounting "
                          "plan covering Subpart RR in config.mva_plan",
                 suggestion="record name, description, year and "
                            "subpart_rr: true on config.mva_plan")


@rq_rule("RQ220_REPORTING_DEADLINE",
         description="Subpart RR annual report due and not filed",
         default_severity=Severity.MEDIUM)
def rq220_reporting_deadline(ctx: Q45Context) -> Iterable[Issue]:
    yr = _reporting_year(ctx)
    if yr is None:
        return
    from .domain.calendar import subpart_rr_due
    d = subpart_rr_due(yr)
    if d.days_remaining() >= 0:
        return

    # A public annual report is filing evidence.  Without an explicit field
    # the tool must not claim a historical report was never filed merely
    # because today's date is past the deadline.  Accept either a boolean or
    # an ISO filing/report date; keep the old warning when neither is present.
    filing = ctx.data.config.get("subpart_rr_filed")
    filing_date = ctx.data.config.get("subpart_rr_filed_date")
    filed = filing is True
    if not filed and filing_date:
        try:
            from datetime import date as _date
            _date.fromisoformat(str(filing_date).strip())
            filed = True
        except (TypeError, ValueError):
            filed = False
    if filed:
        return

    yield _issue("RQ220_REPORTING_DEADLINE", Severity.MEDIUM,
                 f"Subpart RR annual report for {yr} was due {d.due.isoformat()} "
                 "and no filing evidence is recorded in config",
                 date=str(yr),
                 expected="subpart_rr_filed: true, or a valid "
                          "subpart_rr_filed_date (ISO date), once the annual "
                          "report has been submitted",
                 suggestion="record the filing evidence in config.json or "
                            "remove the stale reporting year",
                 context={"deadline": d.due.isoformat(), "note": d.note})


@rq_rule("RQ230_PRE_IRA_RATES",
         description="Facility constructed before the IRA era; pre-IRA rates apply",
         default_severity=Severity.INFO)
def rq230_pre_ira(ctx: Q45Context) -> Iterable[Issue]:
    cons = ctx.data.config.get("construction_start_year")
    if cons is None:
        return
    try:
        y = int(cons)
    except (TypeError, ValueError):
        return
    if y >= 2023:
        return
    yield _issue("RQ230_PRE_IRA_RATES", Severity.INFO,
                 f"construction began {y}; pre-IRA inflation-adjusted rates "
                 "apply for storage/utilization",
                 expected="post-IRA rates apply only when construction began "
                          "after 2022")


@rq_rule("RQ231_CONSTRUCTION_AFTER_DEADLINE",
         description="Construction begins after the statutory deadline",
         default_severity=Severity.HIGH)
def rq231_construction_after_deadline(ctx: Q45Context) -> Iterable[Issue]:
    cons = ctx.data.config.get("construction_start_year")
    if cons is None:
        return
    try:
        y = int(cons)
    except (TypeError, ValueError):
        return
    if y <= CONSTRUCTION_DEADLINE_YEAR:
        return
    yield _issue("RQ231_CONSTRUCTION_AFTER_DEADLINE", Severity.HIGH,
                 f"construction begins {y}, after the statutory deadline "
                 f"({CONSTRUCTION_DEADLINE_YEAR}); the credit is unavailable",
                 observed=str(y),
                 expected="construction beginning on or before "
                          f"{CONSTRUCTION_DEADLINE_YEAR}")


@rq_rule("RQ232_OUTSIDE_CREDIT_WINDOW",
         description="Reporting year outside the 12-year credit window",
         default_severity=Severity.HIGH)
def rq232_outside_credit_window(ctx: Q45Context) -> Iterable[Issue]:
    yr = _reporting_year(ctx)
    start = ctx.credits.window_start
    end = ctx.credits.window_end
    if yr is None or start is None or end is None:
        return
    if start <= yr <= end:
        return
    yield _issue("RQ232_OUTSIDE_CREDIT_WINDOW", Severity.HIGH,
                 f"reporting year {yr} falls outside the 12-year credit window "
                 f"({start}-{end})",
                 date=str(yr),
                 observed=str(yr),
                 expected="reporting within the window")


# -------------------------------------------------------------------- credits

@rq_rule("RQ300_NEGATIVE_QUANTITY",
         description="A negative qualified quantity reached the credit schedule",
         default_severity=Severity.HIGH)
def rq300_negative_quantity(ctx: Q45Context) -> Iterable[Issue]:
    for b in ctx.balances.values():
        for label, qty in (("captured", b.captured_mt),
                           ("stored", b.stored_mt)):
            if qty < 0:
                yield _issue("RQ300_NEGATIVE_QUANTITY", Severity.HIGH,
                             f"{label} CO2 is negative ({qty:,.1f} mt)",
                             date=str(b.year),
                             observed=f"{qty:,.1f} mt",
                             expected="non-negative quantities",
                             context={"year": b.year, label: qty})


@rq_rule("RQ301_RATE_MISSING",
         description="No published credit rate for a credit year",
         default_severity=Severity.MEDIUM)
def rq301_rate_missing(ctx: Q45Context) -> Iterable[Issue]:
    for y, reason in ctx.credits.skipped_years.items():
        if not reason.startswith("rate not published"):
            continue
        yield _issue("RQ301_RATE_MISSING", Severity.MEDIUM,
                     f"no published 45Q rate for {y}: {reason}",
                     date=str(y),
                     expected="a published inflation-adjusted rate",
                     suggestion="re-check the IRS annual adjustment when "
                                "published")


@rq_rule("RQ304_STORAGE_WITHOUT_INJECTION",
         description="Storage credits claimed with no injection evidence",
         default_severity=Severity.HIGH)
def rq304_storage_without_injection(ctx: Q45Context) -> Iterable[Issue]:
    disposition = str(ctx.data.config.get("disposition") or "").lower()
    if disposition == "utilization":
        return
    if not ctx.data.injection.rows and ctx.credits.entries:
        total = ctx.credits.total_mt
        yield _issue("RQ304_STORAGE_WITHOUT_INJECTION", Severity.HIGH,
                     f"storage credit of {total:,.1f} mt claimed with no "
                     "injection evidence",
                     observed=f"{total:,.1f} mt",
                     expected="injection rows backing the stored quantity")


# -------------------------------------------------------------------- drivers


def _build_context(data: FacilityData) -> Q45Context:
    from .credits import compute_credits
    from .massbalance import annual_balances
    from .mrvplan import MonitoringReport, coverage_for, mva_facts
    from .storage import storage_report

    year_balances = annual_balances(
        data.capture.rows, data.injection.rows, data.monitoring.rows,
    )
    storage = storage_report(year_balances, data.injection.rows)
    years = sorted(year_balances)
    if not years:
        yr = data.config.get("reporting_year")
        if yr is not None:
            try:
                years.append(int(yr))
            except (TypeError, ValueError):
                pass
    monitoring = MonitoringReport(
        coverage=coverage_for(data.monitoring.rows, data.lab.rows, years),
        plan=mva_facts(data.config),
    )
    credits = compute_credits(year_balances, data.config)
    return Q45Context(
        data=data,
        balances=year_balances,
        storage=storage,
        credits=credits,
        monitoring=monitoring,
    )


def run_all(
    data: FacilityData,
    *,
    rule_ids: list[str] | None = None,
) -> list[Issue]:
    """Foundation QC over capture+injection, then the 45Q layer."""
    issues: list[Issue] = []
    issues.extend(qc_run_all(data.capture.rows, data.capture.columns))
    issues.extend(qc_run_all(data.injection.rows, data.injection.columns))

    ctx = _build_context(data)
    selected = rule_ids or list(RQ_RULES)
    for rid in selected:
        fn = RQ_RULES.get(rid)
        if fn is None:
            raise KeyError(f"unknown 45Q rule: {rid}")
        issues.extend(fn(ctx))
    return issues


__all__ = [
    "Q45Context", "RQ_RULES", "RQ_RULE_META", "RQ_SECTIONS", "rq_rule",
    "run_all",
]