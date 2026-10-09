"""The certification pack payload: the facility, its numbers, and the same
findings that fed the audit — in one place.

Everything in the pack is derived from the inputs and the audit issues, so a
pack can only age, never desync: regenerate from the same directory and the
pack re-derives. The four outputs of a run are written by the CLI; this module
only decides *what a certification pack is* and serialises it.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any

from haql_qc.schema import AuditReport

from . import __version__
from ._version import RULESET_VERSION
from .credits import CreditSchedule, credits_csv
from .domain.calendar import subpart_rr_due
from .ingest import FacilityData, reporting_year
from .massbalance import YearBalance
from .mrvplan import MonitoringReport
from .storage import StorageReport

CREDITS_FILENAME = "credits.csv"
JSON_FILENAME = "cert-pack.json"
HTML_FILENAME = "cert-pack.html"


def _balance_row(b: YearBalance) -> dict[str, float]:
    return {
        "year": b.year,
        "captured_mt": round(b.captured_mt, 3),
        "injected_mt": round(b.injected_mt, 3),
        "emissions_mt": round(b.emissions_mt, 3),
        "stored_mt": round(b.stored_mt, 3),
        "unaccounted_mt": round(b.unaccounted_mt, 3),
    }


def build_cert_pack(
    data: FacilityData,
    audit: AuditReport,
    balances: dict[int, YearBalance],
    storage: StorageReport,
    monitoring: MonitoringReport,
    credits: CreditSchedule,
) -> dict[str, Any]:
    """Assemble the pack as a plain dict, ready for JSON and for the HTML."""
    cfg = data.config
    yr = reporting_year(cfg)
    deadline = subpart_rr_due(yr) if yr is not None else None

    return {
        "tool": "haql-45q",
        "tool_version": __version__,
        "ruleset_version": RULESET_VERSION,
        "facility": {
            "name": cfg.get("facility_name"),
            "operator": cfg.get("operator"),
            "region": cfg.get("region"),
            "disposition": cfg.get("disposition", "storage"),
            "storage_formation": cfg.get("storage_formation"),
            "construction_start_year": cfg.get("construction_start_year"),
            "placed_in_service_year": cfg.get("placed_in_service_year"),
        },
        "reporting_year": yr,
        "reporting": {
            "subpart_rr_due": deadline.due.isoformat() if deadline else None,
            "days_remaining": deadline.days_remaining() if deadline else None,
        },
        "balance": [
            _balance_row(b) for b in sorted(balances.values(), key=lambda b: b.year)
        ],
        "storage": {
            "total_stored_mt": round(storage.total_stored_mt, 3),
            "year_stored_mt": {
                str(y): round(v, 3) for y, v in sorted(storage.year_stored.items())
            },
            "formations": dict(storage.formation_counts),
            "injection_rows": storage.injections,
        },
        "coverage": {
            "monitoring_quarters": {
                str(c.year): sorted(c.monitoring_quarters)
                for c in monitoring.coverage
            },
            "lab_quarters": {
                str(c.year): sorted(c.lab_quarters) for c in monitoring.coverage
            },
            "complete": all(c.complete for c in monitoring.coverage),
        },
        "mva_plan": {
            "adequate": monitoring.plan.adequate if monitoring.plan else False,
        },
        "credits": {
            "window_start": credits.window_start,
            "window_end": credits.window_end,
            "entries": [
                {
                    "year": e.year,
                    "disposition": e.disposition,
                    "rate_per_mt": e.rate_per_mt,
                    "quantity_mt": round(e.quantity_mt, 3),
                    "credit_usd": round(e.credit_usd, 2),
                    "window_ordinal": e.window_ordinal,
                    "source": e.source,
                }
                for e in credits.entries
            ],
            "total_mt": round(credits.total_mt, 3),
            "total_usd": round(credits.total_usd, 2),
            "skipped_years": credits.skipped_years,
        },
        "summary": audit.summary(),
        "issues": [i.to_dict() for i in audit.issues],
        "generated": date.today().isoformat(),
    }


def credits_csv_for(credits: CreditSchedule) -> str:
    return credits_csv(credits)


def to_json(pack: dict[str, Any]) -> str:
    return json.dumps(pack, indent=2, sort_keys=False, default=str)