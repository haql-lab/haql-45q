"""Subpart RR / 45Q reporting deadlines.

Unlike the RRC filing calendar there is no per-month production deadline here:
the relevant cadence is annual. Every deadline is transcribed from published
material:

* GHGRP Subpart RR (40 CFR part 98, subpart RR) — report of annual CO2
  injection, emissions and storage is due March 31 following each reporting
  year (40 CFR §98.167(b)).
* Construction rule for the 45Q credit — construction of the qualified
  facility must begin on or before December 31, 2032 (26 U.S.C. §45Q as
  amended by the Inflation Reduction Act, 2022).

The 12-year credit window is a *span*, not a single deadline; it is owned by
``rates.window_years``. The calendar here only answers "when is a thing due".
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Optional

from .rates import CONSTRUCTION_DEADLINE_YEAR

SOURCE = "EPA GHGRP 40 CFR §98.167(b) · 26 U.S.C. §45Q (IRA 2022)"

# (month, day) of the annual Subpart RR filing deadline.
SUBPART_RR_DUE_MONTH_DAY = (3, 31)

CONSTRUCTION_DEADLINE = date(CONSTRUCTION_DEADLINE_YEAR, 12, 31)


@dataclass(frozen=True)
class Deadline:
    """A single computed deadline anchoring a reporting year."""

    label: str
    reporting_year: int
    due: date
    note: str

    def days_remaining(self, today: Optional[date] = None) -> int:
        return (self.due - (today or date.today())).days


def subpart_rr_due(reporting_year: int) -> Deadline:
    """The Subpart RR annual report deadline for a reporting year."""
    month, day = SUBPART_RR_DUE_MONTH_DAY
    return Deadline(
        label="GHGRP-RR",
        reporting_year=reporting_year,
        due=date(reporting_year + 1, month, day),
        note="40 CFR §98.167(b): annual report due March 31 following the "
             "reporting year",
    )