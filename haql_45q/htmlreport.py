"""Self-contained HTML render of the certification pack.

One file, no assets, dark scheme, safe to email or to drop onto an air-gapped
machine. Mirrors the other haql tools' report page: same palette, same
diff-friendly tables.
"""

from __future__ import annotations

from html import escape as _esc
from typing import Any

_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
  :root {{ color-scheme: dark; }}
  body {{ font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
         background: #101418; color: #dfe6ec; margin: 2rem auto; max-width: 64rem;
         padding: 0 1rem; }}
  h1, h2 {{ color: #e9eef4; }}
  h2 {{ margin-top: 2.2rem; border-bottom: 1px solid #27313b; padding-bottom: .3rem; }}
  table {{ border-collapse: collapse; width: 100%; margin: .6rem 0 1.2rem;
          font-size: .85rem; }}
  th, td {{ border: 1px solid #27313b; padding: .3rem .5rem; text-align: left;
           vertical-align: top; }}
  th {{ background: #1b222a; color: #9fb3c1; font-weight: 600; }}
  .num {{ text-align: right; }}
  td.critical {{ color: #ff8a8a; }} td.high {{ color: #ffb36b; }}
  td.medium {{ color: #ffd479; }} td.low {{ color: #9fd67f; }}
  td.info {{ color: #8fc5ff; }}
  .muted {{ color: #70828f; }}
  .big {{ font-size: 1.3rem; }}
</style>
</head>
<body>
{body}
</body>
</html>
"""


def _esc_num(v: Any, nd: int = 3) -> str:
    if v is None:
        return "–"
    return f"{v:,.{nd}f}"


def _table(headers: list[str], rows: list[list[str]]) -> str:
    out = ["<table><thead><tr>"]
    out.extend(f"<th>{_esc(h)}</th>" for h in headers)
    out.append("</tr></thead><tbody>")
    for row in rows:
        out.append("<tr>")
        out.extend(f"<td>{cell}</td>" for cell in row)
        out.append("</tr>")
    out.append("</tbody></table>")
    return "".join(out)


def render_html(pack: dict[str, Any]) -> str:
    f = pack.get("facility", {})
    year = pack.get("reporting_year")
    title = f"45Q certification pack · {_esc(str(f.get('name') or 'facility'))}"
    if pack.get("tool_version"):
        title += f" · {_esc(str(pack['tool_version']))}"

    parts: list[str] = []
    parts.append(f"<h1>{_esc(str(f.get('name') or 'facility'))}</h1>")
    parts.append(
        "<p class='muted'>operator {op} · {region} · disposition {disp}"
        " · formation {fm} · reporting year {yr}</p>".format(
            op=_esc(str(f.get("operator") or "–")),
            region=_esc(str(f.get("region") or "–")),
            disp=_esc(str(f.get("disposition") or "storage")),
            fm=_esc(str(f.get("storage_formation") or "–")),
            yr=_esc(str(year or "–")),
        )
    )

    rep = pack.get("reporting", {})
    parts.append("<h2>Reporting clock</h2>")
    due = rep.get("subpart_rr_due")
    remaining = rep.get("days_remaining")
    if isinstance(remaining, int) and remaining < 0:
        clock = "OVERDUE"
    elif remaining is None:
        clock = ""
    else:
        clock = f"{remaining} day(s)"
    parts.append(
        "<p>Subpart RR annual report due "
        f"<b>{_esc(str(due or 'not set'))}</b>"
        f"<span class='muted'> · {clock}</span></p>"
    )

    parts.append("<h2>Mass balance</h2>")
    bal_rows = []
    for b in pack.get("balance", []):
        bal_rows.append([
            str(b["year"]),
            _esc_num(b["captured_mt"]), _esc_num(b["injected_mt"]),
            _esc_num(b["emissions_mt"]), _esc_num(b["stored_mt"]),
            _esc_num(b["unaccounted_mt"]),
        ])
    parts.append(_table(
        ["year", "captured", "injected", "emissions", "stored", "unaccounted"],
        bal_rows,
    ))

    parts.append("<h2>Storage</h2>")
    st = pack.get("storage", {})
    parts.append(f"<p class='big'>{_esc_num(st.get('total_stored_mt', 0))} mt stored "
                 f"<span class='muted'>across "
                 f"{st.get('injection_rows', 0)} injection rows</span></p>")
    parts.append(_table(
        ["formation", "rows"],
        [
            [ _esc(str(fm)), str(n) ]
            for fm, n in (st.get("formations") or {}).items()
        ],
    ))

    parts.append("<h2>Credits</h2>")
    cr = pack.get("credits", {})
    parts.append(f"<p class='big'>$ {cr.get('total_usd', 0.0):,.2f}"
                 f" <span class='muted'>over {_esc_num(cr.get('total_mt', 0))} mt · "
                 f"window {cr.get('window_start')}–{cr.get('window_end')}</span></p>")
    entry_rows = []
    for e in cr.get("entries", []):
        entry_rows.append([
            str(e["year"]), _esc(str(e["disposition"])),
            _esc_num(e["rate_per_mt"], 2), _esc_num(e["quantity_mt"]),
            _esc_num(e["credit_usd"], 2), str(e["window_ordinal"]),
        ])
    parts.append(_table(
        ["year", "disposition", "rate/mt", "quantity mt", "credit $", "ord"],
        entry_rows,
    ))

    parts.append("<h2>Findings</h2>")
    issue_rows: list[list[str]] = []
    for i in pack.get("issues", []):
        sev = str(i.get("severity", "info"))
        msg = str(i.get("message", ""))
        loc = [str(i.get("source_row", "0"))]
        if i.get("well_id"):
            loc.append(str(i["well_id"]))
        if i.get("date"):
            loc.append(str(i["date"]))
        issue_rows.append([
            _esc(str(i.get("rule_id", ""))),
            _esc(sev),
            _esc(msg),
            _esc(":".join(loc)),
        ])
    if issue_rows:
        parts.append(_table(["rule", "severity", "message", "at"], issue_rows))
    else:
        parts.append("<p class='muted'>no findings</p>")

    parts.append(f"<p class='muted'>ruleset {_esc(str(pack.get('ruleset_version')))}"
                 f" · {pack.get('issue_count', len(pack.get('issues', [])))} issues · "
                 f"generated {_esc(str(pack.get('generated')))}</p>")

    return _PAGE.format(title=title, body="\n".join(parts))