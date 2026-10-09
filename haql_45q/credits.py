"""45Q credit schedule computation.

The credit is a per-ton rate times a qualified quantity, per credit year. The
qualified quantity depends on the disposition:

* storage / dac — the CO2 disposed in secure geological storage after
  monitored emissions are netted out (the storage claim);
* utilization — the CO2 actually used (tertiary EOR injectant, feedstock, or
  fuel), which the capture-side measurement quantifies.

Which rate applies is a construction-date question owned by ``rates.credit_rate``
and described there. A year whose rate is not yet published is skipped here and
reported by the rules, never guessed.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from typing import Any, Callable, Optional, Tuple

from . import ingest as _ing
from .domain.rates import CREDIT_WINDOW_YEARS, RATE_TYPES
from .domain.rates import credit_rate as _default_rate

RateLookup = Callable[[int], Optional[Tuple[float, str]]]

DEFAULT_DISPOSITION = "storage"


@dataclass(frozen=True)
class CreditEntry:
    year: int
    disposition: str
    rate_per_mt: float
    quantity_mt: float
    credit_usd: float
    window_ordinal: int
    source: str


@dataclass
class CreditSchedule:
    entries: list[CreditEntry] = field(default_factory=list)
    window_start: Optional[int] = None
    window_end: Optional[int] = None
    skipped_years: dict[int, str] = field(default_factory=dict)

    @property
    def total_usd(self) -> float:
        return sum(e.credit_usd for e in self.entries)

    @property
    def total_mt(self) -> float:
        return sum(e.quantity_mt for e in self.entries)


def _window(config: dict[str, Any], balance_years: list[int]) -> Tuple[int, int]:
    """Credit window start/end from the config, falling back to the earliest
    balance year when placed_in_service_year is not recorded."""
    placed = _ing.reporting_year(
        {"reporting_year": config.get("placed_in_service_year")}
    )
    if placed is None:
        placed = min(balance_years) if balance_years else 0
    return placed, placed + CREDIT_WINDOW_YEARS - 1


def compute_credits(
    balances: dict[int, Any],
    config: dict[str, Any],
    *,
    rate_lookup: Optional[RateLookup] = None,
) -> CreditSchedule:
    """Annual credit schedule from the per-year balances.

    ``rate_lookup(year)`` should return ``(rate, source)`` or ``None``; the
    default closes over the config's construction year and disposition.
    """
    if rate_lookup is None:
        disposition = str(config.get("disposition") or DEFAULT_DISPOSITION)
        construction = config.get("construction_start_year")

        def _lookup(year: int) -> Optional[Tuple[float, str]]:
            cons: Optional[int] = None
            if construction is not None:
                try:
                    cons = int(construction)
                except (TypeError, ValueError):
                    cons = None
            return _default_rate(
                year, disposition=disposition, construction_year=cons
            )

        rate_lookup = _lookup

    disposition = str(config.get("disposition") or DEFAULT_DISPOSITION)
    if disposition not in RATE_TYPES:
        raise ValueError(
            f"unknown disposition {disposition!r}; expected one of {RATE_TYPES}"
        )

    years = sorted(balances)
    start, end = _window(config, years)
    schedule = CreditSchedule(window_start=start, window_end=end)

    for year in years:
        if year < start or year > end:
            schedule.skipped_years[year] = "outside the 12-year credit window"
            continue
        b = balances[year]
        if disposition == "utilization":
            qty = b.captured_mt
        else:
            qty = b.stored_mt
        if qty <= 0:
            schedule.skipped_years[year] = "no qualified quantity"
            continue
        res = rate_lookup(year)
        if res is None:
            schedule.skipped_years[year] = "rate not published for this year"
            continue
        rate, source = res
        schedule.entries.append(CreditEntry(
            year=year,
            disposition=disposition,
            rate_per_mt=rate,
            quantity_mt=qty,
            credit_usd=qty * rate,
            window_ordinal=year - start + 1,
            source=source,
        ))
    return schedule


def credits_csv(schedule: CreditSchedule) -> str:
    """Render the schedule as the Form-8933-shaped credits.csv."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "year", "disposition", "rate_per_mt", "quantity_mt", "credit_usd",
        "window_ordinal", "source",
    ])
    for e in schedule.entries:
        writer.writerow([
            e.year, e.disposition, f"{e.rate_per_mt:.2f}", f"{e.quantity_mt:.2f}",
            f"{e.credit_usd:.2f}", e.window_ordinal, e.source,
        ])
    return buf.getvalue()