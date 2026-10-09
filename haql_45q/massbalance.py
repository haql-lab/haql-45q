"""Annual CO2 mass balance.

The whole MRV product rests on one accounting identity:

    captured − injected − emissions ≈ 0

``captured`` is what the capture plant measured; ``injected`` is what the
injection wells measured; ``emissions`` is what Subpart RR monitoring measured.
The remainder is CO2 that left the system some other way — vented, leaked, or
simply not reported. The rules turn a large remainder into an unaccounted-CO2
finding; the numbers here stay pure arithmetic so the rules and the report can
never disagree about what the balance was.
"""

from __future__ import annotations

from dataclasses import dataclass

from haql_qc.loader import Row

from . import ingest as _ing

# A balance gap is material once it exceeds this share of captured CO2.
UNACCOUNTED_TOLERANCE_FRACTION = 0.05


@dataclass(frozen=True)
class YearBalance:
    year: int
    captured_mt: float
    injected_mt: float
    emissions_mt: float

    @property
    def stored_mt(self) -> float:
        """CO2 retained in the reservoir after monitored emissions."""
        return self.injected_mt - self.emissions_mt

    @property
    def unaccounted_mt(self) -> float:
        """Captured CO2 not accounted for by injection or emissions."""
        return self.captured_mt - self.injected_mt - self.emissions_mt


def annual_balances(
    capture_rows: list[Row],
    injection_rows: list[Row],
    monitoring_rows: list[Row],
    *,
    capture_value: str = _ing.CAPTURE_VALUE,
    injection_value: str = _ing.INJECTION_VALUE,
    emissions_year: str = _ing.MONITORING_YEAR,
    emissions_quarter: str = _ing.MONITORING_QUARTER,
    emissions_value: str = _ing.MONITORING_EMISSIONS,
) -> dict[int, YearBalance]:
    captured = _ing.sum_by_year(capture_rows, _ing.CAPTURE_MONTH, capture_value)
    injected = _ing.sum_by_year(injection_rows, _ing.INJECTION_MONTH, injection_value)
    emitted = _ing.sum_by_int(monitoring_rows, emissions_year, emissions_value)

    years = sorted(set(captured) | set(injected) | set(emitted))
    out: dict[int, YearBalance] = {}
    for y in years:
        out[y] = YearBalance(
            year=y,
            captured_mt=captured.get(y, 0.0),
            injected_mt=injected.get(y, 0.0),
            emissions_mt=emitted.get(y, 0.0),
        )
    return out


def format_balance(b: YearBalance) -> str:
    return (
        f"{b.year}: captured {b.captured_mt:,.0f} · injected {b.injected_mt:,.0f} "
        f"· emitted {b.emissions_mt:,.0f} · stored {b.stored_mt:,.0f} · "
        f"unaccounted {b.unaccounted_mt:,.0f} mt"
    )