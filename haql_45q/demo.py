"""``haql-45q demo``: a synthetic facility to see the tool end to end.

The specimen is deliberately *deliberately imperfect*: it plants the four gaps
a first 45Q season typically has (a formation mismatch, a leak event, a missing
monitoring quarter, a missing lab quarter) so the rules have something to say,
while keeping the mass balance inside tolerance — the bleed of 180 mt/year is
quiet, the stories are loud. Nothing asserts a real operator or a real site:
identifiers are synthetic and every file is generated, so a demo cannot
collide with a real reporting system.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

YEAR = 2026
FACILITY_ID = "FAC-45Q-DEMO"
FORMATION_PRIME = "Wingate"
FORMATION_INTRUDER = "Weber"
CAPTURE_MONTHLY_MT = 8300.0
INJECTION_MONTHLY_MT = 8260.0
MONITORING_EMISSIONS_QUARTERLY_MT = 100.0

CONFIG = {
    "facility_name": "Demo Salt Dome Carbon Storage Site",
    "operator": "Haql Demonstration Co (synthetic)",
    "region": "onshore",
    "reporting_year": YEAR,
    "storage_formation": FORMATION_PRIME,
    "construction_start_year": 2023,
    "placed_in_service_year": YEAR,
    "disposition": "storage",
    "mva_plan": {
        "name": "DEMO-45Q-MVA-2026",
        "description": "Quarterly monitoring of injection and the monitoring "
                       "area, keyed to the December formation logs.",
        "year": YEAR,
        "subpart_rr": True,
    },
}


def _months() -> list[tuple[int, int, int]]:
    """(year, month, day truncated to 1st) for the twelve months of ``YEAR``."""
    return [(YEAR, m, 1) for m in range(1, 13)]


def write_demo(target: str | Path | None = None) -> Path:
    """Write the four CSVs and config.json into ``target`` (default
    ``demo_45q/``), returning the directory."""
    out = Path(target or "demo_45q")
    out.mkdir(parents=True, exist_ok=True)

    with (out / "capture.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["FACILITY_ID", "MONTH", "CO2_CAPTURED_MT"])
        for y, m, d in _months():
            w.writerow([FACILITY_ID, f"{y:04d}-{m:02d}-{d:02d}",
                        f"{CAPTURE_MONTHLY_MT:.2f}"])

    with (out / "injection.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["FACILITY_ID", "MONTH", "CO2_INJECTED_MT", "FORMATION", "DEPTH_M"])
        for i, (y, m, d) in enumerate(_months(), start=1):
            formation = FORMATION_INTRUDER if i == 6 else FORMATION_PRIME
            depth = "" if i == 12 else str(2870)
            w.writerow([FACILITY_ID, f"{y:04d}-{m:02d}-{d:02d}",
                        f"{INJECTION_MONTHLY_MT:.2f}", formation, depth])

    with (out / "monitoring.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["REPORTING_YEAR", "QUARTER", "LEAK_EVENT", "EMISSIONS_MT"])
        for q in (1, 2, 3):
            leak = ("packing gland vent observed; resumed after adjustment"
                    if q == 2 else "")
            w.writerow([str(YEAR), str(q), leak,
                        f"{MONITORING_EMISSIONS_QUARTERLY_MT:.2f}"])

    with (out / "lab.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["REPORTING_YEAR", "QUARTER", "SAMPLE_ID", "CO2_PURITY_PCT"])
        for q, purity in ((1, 99.1), (2, 99.2), (3, 99.0)):
            w.writerow([str(YEAR), str(q), f"{FACILITY_ID}-S{q}", f"{purity:.1f}"])

    (out / "config.json").write_text(
        json.dumps(CONFIG, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    return out