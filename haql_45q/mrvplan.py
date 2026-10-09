"""Monitored, verified, reported — the three legs of MRV.

Subpart RR requires quarterly monitoring of the monitoring areas and a
verification of each annual report by a qualified verifier (40 CFR §98.13,
§98.167(a)); the 45Q credit requires an MVA plan on file for the facility. A
*solid* plan is whatever the facility actually records; an *adequate* plan is a
minimal, dated, named one. Coverage is the set of quarters with monitoring and
lab evidence in each reporting year.

This module only measures the coverage and surfaces the plan facts. Whether the
gaps matter is the rules' decision, on top of these facts.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from . import ingest as _ing


@dataclass(frozen=True)
class Coverage:
    year: int
    monitoring_quarters: frozenset[int]
    lab_quarters: frozenset[int]

    @property
    def monitoring_missing(self) -> list[int]:
        return sorted(set(range(1, 5)) - self.monitoring_quarters)

    @property
    def lab_missing(self) -> list[int]:
        return sorted(set(range(1, 5)) - self.lab_quarters)

    @property
    def complete(self) -> bool:
        return not self.monitoring_missing and not self.lab_missing


@dataclass
class MvaFacts:
    plan_text: str
    plan_dated: bool
    plan_named: bool
    subpart_rr: bool

    @property
    def adequate(self) -> bool:
        """The minimal definition a rule can hold the operator to: the plan is a
        recorded, named, dated monitoring-verification-accounting plan for
        Subpart RR coverage."""
        return (
            bool(self.plan_text)
            and self.plan_dated
            and self.plan_named
            and self.subpart_rr
        )


@dataclass
class MonitoringReport:
    coverage: list[Coverage] = field(default_factory=list)
    plan: MvaFacts | None = None

    def missing_quarters(self, year: int) -> list[int]:
        for c in self.coverage:
            if c.year == year:
                return c.monitoring_missing
        return [1, 2, 3, 4]


def coverage_for(
    monitoring_rows: list,
    lab_rows: list,
    years: list[int],
    *,
    monitoring_year: str = _ing.MONITORING_YEAR,
    monitoring_quarter: str = _ing.MONITORING_QUARTER,
    lab_year: str = _ing.LAB_YEAR,
    lab_quarter: str = _ing.LAB_QUARTER,
) -> list[Coverage]:
    out: list[Coverage] = []
    for y in years:
        mon = _ing.quarters_for(monitoring_rows, monitoring_year, monitoring_quarter, y)
        lab = _ing.quarters_for(lab_rows, lab_year, lab_quarter, y)
        out.append(Coverage(
            year=y,
            monitoring_quarters=frozenset(mon),
            lab_quarters=frozenset(lab),
        ))
    return out


def mva_facts(config: dict[str, Any]) -> MvaFacts:
    plan = config.get("mva_plan")
    if not isinstance(plan, dict):
        return MvaFacts(
            plan_text="", plan_dated=False, plan_named=False, subpart_rr=False
        )
    plan_text = str(plan.get("description") or "")
    dated = str(plan.get("year") or "").strip() != ""
    return MvaFacts(
        plan_text=plan_text.strip(),
        plan_dated=dated,
        plan_named=bool(plan.get("name")),
        subpart_rr=bool(plan.get("subpart_rr")),
    )