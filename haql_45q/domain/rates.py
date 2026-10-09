"""45Q credit rates and the statutory structure around them.

Two rate worlds coexist, and *which* one applies is a construction-date
question, not a credit-date one:

Post-IRA tiers (26 U.S.C. §45Q as amended by the Inflation Reduction Act,
2022): for facilities whose construction begins after January 1, 2023 and on
or before December 31, 2032, the credit is $85/ton disposed in secure
geological storage, $60/ton used as a tertiary injectant in a qualified EOR
project or otherwise utilized, and $180/ton captured from direct air capture
(DAC) and disposed in secure geological storage.

Pre-IRA tiers: for facilities whose construction began on or before the
Amendment took effect (and that are not electing the new rates), the former
$50/$35 base applies, inflation-adjusted per §45Q(b) from 2009, published
annually by the IRS. The yearly published values are transcribed here and are
re-reviewed at each IRS publication; any year without a published value makes
``credit_rate`` return ``None`` rather than guess.

A deliberate refusal to guess runs through this module and through the rules
that consume it: the tool will report "rate not yet published for year YYYY"
instead of inventing a number.
"""

from __future__ import annotations

from typing import Optional, Tuple

RATE_TYPES = ("storage", "utilization", "dac")

# Post-IRA statutory tiers (per metric ton of qualified carbon oxide).
POST_IRA_RATES: dict[str, float] = {
    "storage": 85.0,
    "utilization": 60.0,
    "dac": 180.0,
}

POST_IRA_SOURCE = (
    "26 U.S.C. §45Q as amended by the Inflation Reduction Act (2022)"
)

# Construction must begin on or before this year's December 31.
CONSTRUCTION_DEADLINE_YEAR = 2032

# Credit window length once the qualified facility is placed in service.
CREDIT_WINDOW_YEARS = 12

# Facilities constructed before the IRA rates apply fall back to the former
# $50/$35 bases, inflation-adjusted. The IRS publishes the adjusted yearly
# rate in a notice; the table below is the transcribed published value for
# each year and is re-reviewed annually.
INFLATION_ADJUSTED: dict[int, dict[str, float]] = {
    2023: {"storage": 60.60, "utilization": 42.42},
    2024: {"storage": 63.71, "utilization": 44.60},
    2025: {"storage": 65.74, "utilization": 46.02},
}
INFLATION_ADJUSTED_SOURCE = (
    "26 U.S.C. §45Q(b)(3) inflation adjustment, IRS annual notice"
)

_POST_IRA_CONSTRUCTION_AFTER = 2022


def credit_rate(
    year: int,
    *,
    disposition: str = "storage",
    construction_year: Optional[int] = None,
) -> Optional[Tuple[float, str]]:
    """The per-ton credit rate for ``year``, or ``None`` when no published rate
    exists.

    Returns ``(rate, source)``. ``construction_year = None`` means "assume a
    modern post-IRA facility" (the scaffold's default for configs that do not
    record the construction date yet); RQ230 asks the operator to pin one.
    """
    if disposition not in RATE_TYPES:
        raise ValueError(
            f"unknown disposition {disposition!r}; expected one of {RATE_TYPES}"
        )
    if construction_year is None or construction_year > _POST_IRA_CONSTRUCTION_AFTER:
        return POST_IRA_RATES[disposition], POST_IRA_SOURCE
    published = INFLATION_ADJUSTED.get(year)
    if published is None:
        return None
    rate = published.get(disposition)
    if rate is None:
        return None
    return rate, INFLATION_ADJUSTED_SOURCE


def window_years(placed_in_service_year: int) -> list[int]:
    """The 12 calendar years over which credits may be claimed, starting with
    the placed-in-service year."""
    return list(range(placed_in_service_year,
                       placed_in_service_year + CREDIT_WINDOW_YEARS))