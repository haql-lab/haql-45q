"""Domain constants for the 45Q layer: statutory credit structure and the
Subpart RR reporting calendar. Nothing here opens a file or does IO."""

from .calendar import Deadline, subpart_rr_due
from .rates import (
    CONSTRUCTION_DEADLINE_YEAR,
    CREDIT_WINDOW_YEARS,
    INFLATION_ADJUSTED,
    POST_IRA_RATES,
    RATE_TYPES,
    credit_rate,
    window_years,
)

__all__ = [
    "Deadline",
    "subpart_rr_due",
    "RATE_TYPES",
    "POST_IRA_RATES",
    "INFLATION_ADJUSTED",
    "CONSTRUCTION_DEADLINE_YEAR",
    "CREDIT_WINDOW_YEARS",
    "credit_rate",
    "window_years",
]