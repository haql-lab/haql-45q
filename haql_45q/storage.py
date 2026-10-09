"""Storage quantification.

Once injection and monitored emissions are reconciled the storage claim is the
CO2 retained in the subsurface: injected minus monitored emissions. Storage is
only a *qualified* claim piggybacking deposits in a closed class of reservoir.
This module computes the retained quantities and surfaces the formation facts
the storage rules need; it does not decide qualification (that is the rules'
job, on top of these facts).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from haql_qc.loader import Row

from . import ingest as _ing
from .massbalance import YearBalance


@dataclass
class StorageReport:
    year_stored: dict[int, float] = field(default_factory=dict)
    formation_counts: Counter = field(default_factory=Counter)
    injections: int = 0

    @property
    def total_stored_mt(self) -> float:
        return sum(self.year_stored.values())


def formation_counts(
    injection_rows: list[Row],
    column: str = _ing.INJECTION_FORMATION,
) -> Counter:
    out: Counter = Counter()
    for r in injection_rows:
        v = _ing.text(r, column)
        if v:
            out[v] += 1
    return out


def storage_report(
    balances: dict[int, YearBalance],
    injection_rows: list[Row],
    *,
    formation_column: str = _ing.INJECTION_FORMATION,
) -> StorageReport:
    rep = StorageReport()
    for y, b in balances.items():
        if b.stored_mt > 0:
            rep.year_stored[y] = b.stored_mt
    rep.formation_counts = formation_counts(injection_rows, formation_column)
    rep.injections = len(injection_rows)
    return rep