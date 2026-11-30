#!/usr/bin/env python3
"""
The public showcase page: a small, high-impact summary built from the same pipeline.

summary() returns only aggregate, rounded or already-public figures:
  - the example flat's rent (rounded) and the expected proposal
  - a market estimate from the adjustment grid (no defect deductions)
  - counts of listings tracked and lets analysed
  - each let's location- and time-adjusted rent, let month and distance band (no titles, links or text)
  - a rolling median of agreed rents, the ONS borough line, and the sensitivity grid
The detail (evidence, adjustments line by line, tribunal cases) stays in the local dashboard.
"""
import statistics
from datetime import date, datetime

import analysis
import openrent_comps as oc

ROUND_TO = 50


def _r(v):
    return round(v / ROUND_TO) * ROUND_TO if v else v


def _q(vals, p):
    v = sorted(vals)
    if not v:
        return None
    i = (len(v) - 1) * p
    lo = int(i)
    return v[lo] + (v[min(lo + 1, len(v) - 1)] - v[lo]) * (i - lo)


def summary():
    con = oc.db()
    rows = oc.load_rows(con)
    hist = [{"from": f, "rent": _r(r)} for f, r in oc.RENT_HISTORY]
    rent = hist[-1]["rent"]

    usable = [r for r in rows if not r["exclude_reason"]]
    lets_all = [r for r in usable if r["status"] == "let_agreed"]
    lets = analysis.lets_in_window((r for r in lets_all if r.get("price_loc")), oc.RADIUS_KM, 24)
    live = [r for r in usable if r["status"] == "available"]

    # Market estimate: similarity-weighted average of the adjustment grid, without the subject's defect
    # deductions, and on the cautious size assumption when comparables' floor areas are unknown.
    g = analysis.grid(rows)
    c = g.get("conclusion") or {}
    est, low, high = c.get("weighted_mean"), c.get("low"), c.get("high")
    sn = c.get("size_note")
    if sn and est:
        f = 1 + sn["pct"] / 100
        est, low, high = sn["weighted"], round(low * f), round(high * f)
    est = round(est / 10) * 10 if est else None

    sens = analysis.sensitivity(rows, rent=rent)
    cells = [{"km": x["km"], "months": x["months"], "n": x["n"], "median": x.get("median"), "gap": x.get("gap")}
             for x in sens["cells"]]

    # Rolling 6-month median and middle half of agreed rents (as let), by month, from 2023.
    by_month = []
    today = date.today()
    y, m = 2023, 1
    while (y, m) <= (today.year, today.month):
        key = f"{y:04d}-{m:02d}"
        lo_y, lo_m = (y, m - 5) if m > 5 else (y - 1, m + 7)
        lo_key = f"{lo_y:04d}-{lo_m:02d}"
        vals = [r["price_pcm"] for r in lets_all if r["let_agreed_date"] and lo_key <= r["let_agreed_date"][:7] <= key
                and r["price_pcm"]]
        if len(vals) >= 8:
            by_month.append({"m": key, "med": round(statistics.median(vals)), "q1": round(_q(vals, .25)),
                             "q3": round(_q(vals, .75)), "n": len(vals)})
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)

    # Rolling 12-month median of monthly medians: each month counts once, however many lets are on record for it.
    month_vals = {}
    for r in lets_all:
        if r["let_agreed_date"] and r["price_pcm"]:
            month_vals.setdefault(r["let_agreed_date"][:7], []).append(r["price_pcm"])
    trend_eq = []
    y, m = 2023, 1
    while (y, m) <= (today.year, today.month):
        win = []
        for k in range(12):
            yy, mm = y, m - k
            while mm < 1:
                mm += 12; yy -= 1
            key = f"{yy:04d}-{mm:02d}"
            if key in month_vals:
                win.append(statistics.median(month_vals[key]))
        if len(win) >= 6:
            trend_eq.append({"m": f"{y:04d}-{m:02d}", "med": round(statistics.median(win))})
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)

    ons = [{"m": p, "v": v} for p, v in con.execute(
        "SELECT period, price_2bed FROM ons_rents WHERE area='Lewisham' AND period >= '2023-01' ORDER BY period")]

    points = [{"m": r["let_agreed_date"][:7], "v": round(r["price_loc"]), "km": round(r["distance_km"] or 0, 1)}
              for r in lets]
    points.sort(key=lambda p: p["v"])
    cheaper = sum(p["v"] < rent for p in points)
    # Headline market rate: median of the comparable agreed lets shown (same figure the page headline uses).
    market_rate = round(statistics.median(r["price_loc"] for r in lets)) if points else None   # exact, matches the sensitivity grid

    return {
        "generated": datetime.now().strftime("%-d %b %Y"),
        "description": oc.PUBLIC_DESCRIPTION,
        "repo": oc.PUBLIC_REPO_URL,
        "rent": rent, "history": hist,
        "proposed": list(oc.PROPOSED_RENT_RANGE) if oc.PROPOSED_RENT_RANGE else None,
        "market": {"est": est, "low": low, "high": high},
        "gap": rent - market_rate if market_rate else None, "marketRate": market_rate,
        "counts": {"tracked": len(rows), "live": len(live), "lets": len(lets_all), "recent": len(lets),
                   "cheaper": cheaper, "radius": oc.RADIUS_KM},
        "points": points, "trendEq": trend_eq,
        "example": (lambda c: None if not c else {
            "m": c["let_agreed_date"][:7], "km": round(c["distance_km"], 1), "rent": round(c["price_pcm"]),
            "today": c["price_today"], "time_pct": round((c["time_factor"] - 1) * 100, 1),
            "area_pct": round((c["area_ratio"] - 1) * 100), "loc_pct": round((1 / c["loc_factor"] - 1) * 100, 1),
            "adjusted": round(c["price_loc"]), "beta": (oc.LOCATION_INFO or {}).get("beta"),
            "beta_at_min": (oc.LOCATION_INFO or {}).get("beta") == oc.LOCATION_BETA_LIMITS[0],
            "beta_est": round(((oc.LOCATION_INFO or {}).get("estimate") or {}).get("beta") or 0, 2)})(
            max((r for r in lets if r.get("loc_factor") and (r["distance_km"] or 99) <= 2), default=None,
                key=lambda r: abs(r["time_factor"] - 1) + abs(r["loc_factor"] - 1))),
        "recent": [{"d": r["let_agreed_date"][:10], "km": round(r["distance_km"], 1), "rent": round(r["price_pcm"])}
                   for r in sorted((r for r in lets_all if r["let_agreed_date"] and r["price_pcm"] and (r["distance_km"] or 99) <= 2),
                                   key=lambda r: r["let_agreed_date"], reverse=True)[:6]],
        "sens": {"cells": cells, "above": sens["above_in"], "of": sens["of"]},
        "roundedTo": ROUND_TO,
    }


if __name__ == "__main__":
    import json
    s = summary()
    print(json.dumps({k: v for k, v in s.items() if k not in ("points", "trendEq")}, indent=1))
    print(len(s["points"]), "points;", len(s["trendEq"]), "trend months")


def render():
    import json
    d = summary()
    import html as _h
    url = (oc.PUBLIC_SITE_URL or "").rstrip("/") + "/"
    title = "Rent Control JUDO: using the force of the market, against itself"
    gap = d["gap"]
    desc = "A live, open-source rent evidence dashboard."
    if gap is not None:
        comparison = (f"£{abs(gap):,} a month {'above' if gap > 0 else 'below'}"
                      if gap else "in line with")
        desc = f"This example rent is {comparison} the local median of {len(d['points'])} comparable agreed lets."
    page = TEMPLATE.replace("__URL__", _h.escape(url)).replace("__TITLE__", _h.escape(title)).replace("__DESC__", _h.escape(desc))
    return page.replace("/*__DATA__*/null", json.dumps(d).replace("</", "<\\/"))


TEMPLATE = r"""<!doctype html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Rent Control JUDO</title>
<meta name="description" content="__DESC__">
<meta name="theme-color" content="#0b0c0e">
<link rel="icon" type="image/png" sizes="32x32" href="favicon-32.png">
<link rel="icon" type="image/png" sizes="192x192" href="icon-192.png">
<link rel="apple-touch-icon" href="apple-touch-icon.png">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Rent Control JUDO">
<meta property="og:title" content="__TITLE__">
<meta property="og:description" content="__DESC__">
<meta property="og:url" content="__URL__">
<meta property="og:image" content="__URL__og.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="Rent Control JUDO: a cat logo over a glowing rent chart, with the words 'Using the force of the market, against itself'">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:image" content="__URL__og.png">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap" rel="stylesheet">
<style>
:root{
  color-scheme: light;
  --page:#f6f6f3; --surface:#ffffff; --raised:#fbfbf9; --ink:#0b0b0b; --ink2:#52514e; --muted:#676965;
  --line:#e6e5df; --grid:#ecebe5; --axis:#c3c2b7;
  --mkt:#2a78d6; --mkt-wash:rgba(42,120,214,.14); --you:#eb6834; --you-wash:rgba(235,104,52,.14); --tile:#c4552a; --prop:#d03b3b; --ok:#1baf7a;
  --glow: 0 1px 2px rgba(0,0,0,.04), 0 8px 24px rgba(0,0,0,.05);
}
@media (prefers-color-scheme: dark){ :root:not([data-theme="light"]){
  color-scheme: dark;
  --page:#0b0c0e; --surface:#131417; --raised:#17191c; --ink:#f2f1ee; --ink2:#bdbcb6; --muted:#85847e;
  --line:#24262a; --grid:#1f2124; --axis:#34363a;
  --mkt:#3987e5; --mkt-wash:rgba(57,135,229,.18); --you:#e2652f; --you-wash:rgba(217,89,38,.2); --tile:#cf5a26; --prop:#e66767; --ok:#199e70;
  --glow: 0 1px 0 rgba(255,255,255,.03) inset, 0 12px 32px rgba(0,0,0,.35);
}}
:root[data-theme="dark"]{
  color-scheme: dark;
  --page:#0b0c0e; --surface:#131417; --raised:#17191c; --ink:#f2f1ee; --ink2:#bdbcb6; --muted:#85847e;
  --line:#24262a; --grid:#1f2124; --axis:#34363a;
  --mkt:#3987e5; --mkt-wash:rgba(57,135,229,.18); --you:#e2652f; --you-wash:rgba(217,89,38,.2); --tile:#cf5a26; --prop:#e66767; --ok:#199e70;
  --glow: 0 1px 0 rgba(255,255,255,.03) inset, 0 12px 32px rgba(0,0,0,.35);
}
*{box-sizing:border-box}
body{margin:0;background:var(--page);color:var(--ink);font:15px/1.45 Inter,system-ui,-apple-system,"Segoe UI",sans-serif;-webkit-font-smoothing:antialiased;font-feature-settings:"tnum" 1,"cv11" 1}
main{max-width:1180px;margin:0 auto;padding:20px 16px 56px}
nav{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:28px}
.brand{display:flex;align-items:center;gap:10px;font-weight:700;letter-spacing:-.01em}
.mark{width:30px;height:30px;border-radius:8px;display:block;box-shadow:0 0 0 1px var(--line)}
.live{display:inline-flex;align-items:center;gap:8px;font-size:12.5px;color:var(--ink2);border:1px solid var(--line);background:var(--surface);padding:6px 10px;border-radius:999px}
.dot{width:7px;height:7px;border-radius:50%;background:var(--ok);box-shadow:0 0 0 0 var(--ok);animation:pulse 2.4s infinite}
@keyframes pulse{0%{box-shadow:0 0 0 0 rgba(27,175,122,.55)}70%{box-shadow:0 0 0 8px rgba(27,175,122,0)}100%{box-shadow:0 0 0 0 rgba(27,175,122,0)}}
@media (prefers-reduced-motion: reduce){.dot{animation:none}}
.grid{display:grid;gap:14px;grid-template-columns:repeat(12,1fr)}
.card{background:var(--surface);border:1px solid var(--line);border-radius:18px;padding:20px;box-shadow:var(--glow);min-width:0}
.s12{grid-column:span 12}.s7{grid-column:span 7}.s5{grid-column:span 5}
@media (max-width:900px){.s7,.s5{grid-column:span 12}}
.hero{display:grid;grid-template-columns:minmax(0,5fr) minmax(0,6fr);gap:32px;align-items:center;padding:32px}
.eyebrow{font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);font-weight:650}
h1{margin:14px 0 16px;font-size:clamp(22px,2.1vw,30px);line-height:1.15;letter-spacing:-.035em}
#gap{display:block;font-size:clamp(56px,7vw,88px);color:var(--you);line-height:1;letter-spacing:-.06em}
.lede{color:var(--ink2);font-size:15px;margin:0}.lede b{color:var(--ink)}
.sample::before{content:" · "}
@media (max-width:620px){.sample{display:block}.sample::before{content:none}}
.proposal{font-size:13px;color:var(--ink2);margin:12px 0 0}
.proposal::before{content:"";display:inline-block;width:10px;height:10px;background:var(--prop);border-radius:50%;margin-right:7px;vertical-align:-1px}
h2{font-size:clamp(18px,2vw,23px);font-weight:650;line-height:1.25;letter-spacing:-.028em;margin:0}
.cap{font-size:13px;color:var(--muted);margin:6px 0 14px}
@media (max-width:900px){.hero{grid-template-columns:1fr;gap:12px;padding:22px}}
@media (max-width:520px){main{padding:16px 12px 36px}nav{margin-bottom:16px}.card{padding:16px;border-radius:14px}.hero{gap:8px}.grid{gap:12px}}
.legend{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:12px;color:var(--ink2);margin:0 0 6px}
.key{display:inline-flex;align-items:center;gap:6px}.key i{display:inline-block;width:14px;height:3px;border-radius:2px}
.key i.d{width:8px;height:8px;border-radius:50%}.key i.b{width:14px;height:10px;border-radius:3px}
svg{display:block;width:100%;height:auto;overflow:visible}
svg text{fill:var(--muted);font:11.5px Inter,system-ui,sans-serif;font-variant-numeric:tabular-nums}
svg .lbl{fill:var(--ink2);font-weight:500}svg .strong{fill:var(--ink);font-weight:650}
svg .lbl,svg .strong{paint-order:stroke;stroke:var(--surface);stroke-width:4px;stroke-linejoin:round}svg .onbar{fill:#fff;stroke:none}
.gl{stroke:var(--grid);stroke-width:1}.ax{stroke:var(--axis);stroke-width:1}
.hit{fill:transparent;cursor:default}
#tip{position:fixed;pointer-events:none;z-index:9;background:var(--raised);color:var(--ink);border:1px solid var(--line);border-radius:10px;padding:8px 10px;font-size:12.5px;box-shadow:var(--glow);opacity:0;transition:opacity .08s;max-width:240px}
#tip b{font-size:14px;display:block}
.beacon{transform-box:fill-box;transform-origin:center;animation:beacon 2.2s ease-out infinite}.beacon.b2{animation-delay:1.1s}
@keyframes beacon{0%{transform:scale(1);opacity:.85}100%{transform:scale(3.4);opacity:0}}
@media (prefers-reduced-motion: reduce){.beacon{animation:none;opacity:0}}
.recent{list-style:none;margin:14px 0 0;padding:0}
.recent li{display:flex;align-items:baseline;justify-content:space-between;gap:12px;padding:10px 2px;border-top:1px solid var(--line);font-variant-numeric:tabular-nums}
.recent li:first-child{border-top:0}
.recent .when{color:var(--ink2);font-size:14px}.recent .when small{color:var(--muted);font-size:12.5px;margin-left:8px}
.recent .amt{font-weight:700;font-size:17px;letter-spacing:-.02em;text-align:right}.recent .amt small{display:block;font-weight:500;font-size:12px;color:var(--muted);letter-spacing:0}
.recent .lo{color:var(--mkt)}.recent .hi{color:var(--you)}
.mk{color:var(--mkt)}
.flow{list-style:none;counter-reset:f;margin:16px 0 0;padding:0;display:grid;gap:16px}
.flow li{counter-increment:f;display:grid;grid-template-columns:30px 1fr;gap:2px 12px}
.flow li::before{content:counter(f);grid-row:span 2;width:28px;height:28px;border-radius:50%;display:grid;place-items:center;font-size:13px;font-weight:650;color:var(--mkt);background:var(--mkt-wash)}
.flow b{font-weight:650}.flow span{color:var(--ink2);font-size:14.5px;line-height:1.5}
.more{margin-top:20px;border-top:1px solid var(--line);padding-top:14px}
.more summary{cursor:pointer;color:var(--mkt);font-weight:600;font-size:14.5px}
.more h3{font-size:14px;margin:16px 0 4px}.more p{margin:0;color:var(--ink2);font-size:14px;line-height:1.55}
.calc{width:100%;border-collapse:collapse;margin:8px 0;font-size:13.5px;font-variant-numeric:tabular-nums}
.calc td{padding:7px 0;border-bottom:1px solid var(--line);color:var(--ink2);vertical-align:top}
.calc td:last-child{text-align:right;padding-left:12px;white-space:nowrap;color:var(--ink)}
.calc tr.end td{color:var(--ink);font-weight:700;border-bottom:0}
.more .note-sm{margin-top:8px;font-size:12.5px;color:var(--muted)}.more .btn{margin-top:16px}
.dist-cap{margin:6px 0 0;text-align:center}
.how{color:var(--ink2);font-size:14.5px;line-height:1.55;margin:10px 0 0}.how:first-of-type{margin-top:14px}
#repo{margin-top:18px}
.btn{display:inline-flex;align-items:center;gap:8px;text-decoration:none;font-weight:600;font-size:13.5px;color:var(--surface);background:var(--ink);padding:10px 14px;border-radius:10px}
.btn:focus-visible{outline:2px solid var(--mkt);outline-offset:2px}
.brand,.live{white-space:nowrap}
@media (max-width:520px){.live .long{display:none}}
footer{margin-top:22px;font-size:12px;color:var(--muted);line-height:1.6}
footer a{color:var(--ink2)}
.dash-head{display:flex;align-items:center;justify-content:space-between;gap:12px;margin:8px 0 18px;scroll-margin-top:16px}
.dash-head h2{font-size:clamp(22px,2.6vw,30px);letter-spacing:-.035em}
.reveal{opacity:0;transform:translateY(18px);transition:opacity .7s ease,transform .7s cubic-bezier(.2,.7,.2,1)}
.reveal.in{opacity:1;transform:none}
@media (prefers-reduced-motion: reduce){.reveal{opacity:1;transform:none;transition:none}}
@media print{.jd{display:none}.reveal{opacity:1;transform:none}}

/* ---------- Hero ---------- */
.lp{position:relative;overflow:hidden;overflow:clip;color:#f4f2f6;background:#0a090c;isolation:isolate}
.lp-glow{position:absolute;inset:-20% -10% 0;z-index:-2;pointer-events:none;filter:blur(40px);
  background:radial-gradient(38% 40% at 26% 38%,rgba(214,74,140,.38),transparent 70%),
             radial-gradient(28% 30% at 12% 62%,rgba(235,104,52,.24),transparent 70%),
             radial-gradient(34% 36% at 74% 50%,rgba(120,64,200,.22),transparent 70%)}
.lp-grain{position:absolute;inset:0;z-index:-1;opacity:.5;pointer-events:none;
  background-image:linear-gradient(rgba(255,255,255,.03) 1px,transparent 1px),linear-gradient(90deg,rgba(255,255,255,.03) 1px,transparent 1px);background-size:3px 3px}
.lp-wrap{max-width:1240px;margin:0 auto;padding:clamp(140px,17vh,180px) 20px clamp(56px,9vh,104px);display:grid;
  grid-template-columns:minmax(0,1fr) minmax(0,1.1fr);gap:clamp(32px,4.5vw,64px);align-items:center}
.lp-badge{display:inline-flex;align-items:center;gap:10px;margin:0;padding:5px 13px 5px 5px;border-radius:999px;border:1px solid rgba(255,255,255,.14);background:rgba(255,255,255,.05);color:rgba(244,242,246,.82);font-size:12.5px}
.lp-new{background:linear-gradient(90deg,#e2652f,#d6408c);color:#fff;font-weight:650;font-size:11.5px;padding:3px 9px;border-radius:999px}
.lp-h1{margin:22px 0 0;font-weight:800;font-size:clamp(52px,5.4vw,96px);line-height:.92;letter-spacing:-.045em}
.lp-h1 span{display:block}
.lp-grad{background:linear-gradient(90deg,#ff8a4c 0%,#ef5a8a 60%,#c86bd8 100%);-webkit-background-clip:text;background-clip:text;color:transparent;padding-bottom:.06em}
.lp-sub{margin:22px 0 0;font-size:clamp(19px,1.9vw,26px);line-height:1.3;color:rgba(244,242,246,.85);font-weight:500;letter-spacing:-.015em;max-width:22ch}
.lp-shot{position:relative}
.lp-window{--surface:#141218;--raised:#1b1920;--ink:#f4f2f6;--ink2:#c9c6cf;--muted:#8d8994;--line:rgba(255,255,255,.1);--grid:rgba(255,255,255,.07);--axis:rgba(255,255,255,.18);
  --mkt:#4a93ee;--mkt-wash:rgba(74,147,238,.2);--you:#ff7d3b;--prop:#ef6b6b;--ok:#2fc28a;
  color:var(--ink);border-radius:16px;border:1px solid rgba(255,255,255,.12);background:rgba(20,18,24,.9);backdrop-filter:blur(10px);
  box-shadow:0 40px 120px rgba(0,0,0,.6),0 -1px 0 rgba(255,255,255,.06) inset;overflow:hidden}
.lp-bar{display:flex;align-items:center;gap:8px;padding:11px 14px;border-bottom:1px solid rgba(255,255,255,.08);font-size:12px;color:rgba(244,242,246,.6)}
.lp-bar i{width:11px;height:11px;border-radius:50%;background:#ff5f57}.lp-bar i:nth-child(2){background:#febc2e}.lp-bar i:nth-child(3){background:#28c840}
.lp-bar span{flex:1;text-align:center;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.lp-canvas{padding:14px 16px 8px}
.lp-cat{position:absolute;right:-26px;top:-118px;width:clamp(108px,11vw,170px);transform:rotate(8deg);pointer-events:none;
  filter:drop-shadow(3px 0 0 #fff) drop-shadow(-3px 0 0 #fff) drop-shadow(0 3px 0 #fff) drop-shadow(0 -3px 0 #fff) drop-shadow(0 18px 28px rgba(0,0,0,.55))}
@media (max-width:900px){.lp-wrap{grid-template-columns:1fr;min-height:0;gap:0;padding-top:56px}.lp-shot{margin-top:110px}.lp-cat{right:-4px}}
@media (max-width:520px){.lp-wrap{padding:36px 12px 44px}.lp-h1{font-size:clamp(46px,15vw,64px)}.lp-cat{right:2px;width:100px;top:-80px}.lp-shot{margin-top:90px}.lp-bar span{font-size:11px;text-align:left}.lp-canvas{padding:10px 8px 6px}}
@media print{.lp{display:none}}
</style>
</head>
<body>
<header class="lp" aria-label="Rent Control JUDO">
  <div class="lp-glow" aria-hidden="true"></div><div class="lp-grain" aria-hidden="true"></div>
  <div class="lp-wrap">
    <div class="lp-copy">
      <p class="lp-badge"><span class="lp-new">Live</span><span id="lp-badge-text"></span></p>
      <h1 class="lp-h1"><span>Rent Control</span><span class="lp-grad">JUDO</span></h1>
      <p class="lp-sub">Using the force of the market, against itself.</p>
    </div>
    <div class="lp-shot">
      <div class="lp-window">
        <div class="lp-bar"><i></i><i></i><i></i><span>Example tenancy · agreed rents vs this rent</span></div>
        <div class="lp-canvas"><div class="legend" id="lg-trend"></div><div id="c-trend"></div></div>
      </div>
      <img class="lp-cat" src="logo-512.png" alt="Rent Control JUDO mascot: a black and white cat">
    </div>
  </div>
</header>
<main>
  <div class="dash-head" id="evidence"><h2>The evidence</h2></div>
  <div class="grid">
    <section class="card s12 hero" aria-label="Headline">
      <div>
        <div class="eyebrow">Example tenancy · <span id="area"></span></div>
        <h1><span id="gap"></span><span id="comparison"></span></h1>
        <p class="lede" id="lede"></p>
      </div>
      <div><div id="c-dist"></div><p class="cap dist-cap">Each tick is one comparable let; the curve shows where their adjusted rents cluster.</p></div>
    </section>

    <section class="card s7" aria-labelledby="h-recent">
      <h2 id="h-recent">Recent agreed lets nearby</h2>
      <p class="cap" id="recent-sum"></p>
      <div id="recent"></div>
    </section>

    <section class="card s5" aria-labelledby="h-from">
      <h2 id="h-from">Where does <span class="mk" id="from-med"></span> come from?</h2>
      <p class="cap" id="from-intro"></p>
      <ol class="flow">
        <li><b>Start with agreed rents</b><span>Some letting sites publicly show the rent a flat was actually let for, not just the asking price. Each one is recorded with its date and details.</span></li>
        <li><b>Compare like with like</b><span>Rooms, short lets, bills-included lets and duplicates are removed, as are lets in much dearer or cheaper neighbourhoods. Each rent is adjusted to today's money and to the example flat's area.</span></li>
        <li><b>Check other distances and dates</b><span id="step3"></span></li>
      </ol>
      <details class="more"><summary>See one rent worked through, plus sources and privacy</summary>
        <h3>One let, followed through</h3><div id="worked"></div>
        <h3>Privacy</h3><p>The example flat's rent is rounded to the nearest £50 and no addresses are published.<span id="gapnote"></span> Repair records, letters and photos stay on the tenant's computer.</p>
        <h3>Sources</h3><p>Agreed rents from OpenRent, collected daily by automated crawlers. Rent index and neighbourhood prices from the ONS (Open Government Licence); the GOV.UK EPC register; © OpenStreetMap contributors.</p>
        <a class="btn" id="repo" href="#" rel="noopener">View the code on GitHub →</a>
      </details>
    </section>
  </div>

  <footer>This example is based on a real case and uses real rental data. Rents and tribunal outcomes vary from case to case.</footer>
</main>
<div id="tip" role="status" aria-live="polite"></div>
<script>
const D = /*__DATA__*/null;
(() => { const t = new URLSearchParams(location.search).get("theme"); if (t === "dark" || t === "light") document.documentElement.dataset.theme = t; })();
const $ = s => document.querySelector(s);
const gbp = v => v == null ? "–" : "£" + Math.round(v).toLocaleString("en-GB");
const NS = "http://www.w3.org/2000/svg";
const css = v => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
function el(t, a = {}, p) { const e = document.createElementNS(NS, t); for (const k in a) e.setAttribute(k, a[k]); if (p) p.appendChild(e); return e; }
function tx(p, x, y, s, cls, anchor = "start") { const t = el("text", {x, y, "text-anchor": anchor}, p); if (cls) t.setAttribute("class", cls); t.textContent = s; return t; }
function ticks(lo, hi, n) { const span = hi - lo, s0 = span / n, mag = Math.pow(10, Math.floor(Math.log10(s0)));
  const st = [1, 2, 2.5, 5, 10].map(m => m * mag).find(s => span / s <= n) || mag * 10; const o = [];
  for (let v = Math.ceil(lo / st) * st; v <= hi + 1e-9; v += st) o.push(v); return o; }
const median = a => { const v = [...a].sort((x, y) => x - y), m = v.length >> 1; return v.length % 2 ? v[m] : (v[m - 1] + v[m]) / 2; };
const quant = (a, p) => { const v = [...a].sort((x, y) => x - y), i = (v.length - 1) * p, l = Math.floor(i); return v[l] + (v[Math.min(l + 1, v.length - 1)] - v[l]) * (i - l); };
function legend(id, items) { const L = $(id); L.innerHTML = ""; items.forEach(([t, c, k]) => { const s = document.createElement("span"); s.className = "key";
  const i = document.createElement("i"); if (k) i.className = k; i.style.background = c; s.append(i, t); L.appendChild(s); }); }
const tip = $("#tip");
function show(e, lines) { tip.innerHTML = ""; lines.forEach((l, i) => { const d = document.createElement(i ? "div" : "b"); d.textContent = l; tip.appendChild(d); });
  tip.style.opacity = 1; const w = tip.offsetWidth, h = tip.offsetHeight;
  tip.style.left = Math.min(innerWidth - w - 8, Math.max(8, e.clientX + 14)) + "px"; tip.style.top = Math.max(8, e.clientY - h - 12) + "px"; }
const hide = () => tip.style.opacity = 0;
const fmtM = m => new Date(m + "-01").toLocaleDateString("en-GB", {month: "short", year: "numeric"});

const P = D.points.map(p => p.v), MKT = D.marketRate, RENT = D.rent;
const GAP = D.gap;
const signedGap = gap => (gap > 0 ? "+" : gap < 0 ? "−" : "") + gbp(Math.abs(gap));
const letCount = n => n + (n === 1 ? " let" : " lets");

function header() {
  $("#lp-badge-text").textContent = "Updated " + D.generated;
  $("#area").textContent = "SE13, south-east London";
  $("#gap").textContent = GAP == null ? "" : gbp(Math.abs(GAP));
  $("#gapnote").textContent = GAP == null ? "" : ` The ${gbp(Math.abs(GAP))} gap is the difference between the displayed rent of ${gbp(RENT)} ` +
    `and the adjusted median of ${gbp(MKT)}; the share of cheaper lets also uses ${gbp(RENT)}.`;
  $("#comparison").textContent = GAP == null ? "Local rent comparison" : GAP === 0 ? "in line with the local median"
    : ` a month ${GAP > 0 ? "above" : "below"} the local median`;
  const lede = $("#lede"); lede.replaceChildren();
  if (P.length) {
    const share = document.createElement("b"); share.textContent = Math.round(100 * D.counts.cheaper / P.length) + "%";
    lede.append(share, ` of the ${P.length} comparable lets were cheaper than this flat over the past 24 months, after adjusting for location and date.`);
  }
  if (D.repo) $("#repo").href = D.repo; else $("#repo").style.display = "none";
  $("#from-med").textContent = gbp(MKT);
  $("#from-intro").textContent = `We adjusted ${P.length} comparable rents for date and location, then ranked them from lowest to highest. ${gbp(MKT)} was the middle value.`;
  const C = D.sens.cells.filter(c => Number.isFinite(c.gap)), above = C.filter(c => c.gap > 0).length;
  $("#step3").textContent = !C.length ? "" : above === C.length
    ? `The median was below ${gbp(RENT)} at every distance and time window we tested: within 1, 2, 3 and 4 km, over 12, 24 and 36 months.`
    : `The median is below the ${gbp(RENT)} current rent in ${above} of ${C.length} combinations of distance and period.`;
  const E = D.example, w = $("#worked"); w.replaceChildren();
  if (E) {
    const sign = v => (v >= 0 ? "+" : "−") + Math.abs(v) + "%";
    const intro = document.createElement("p"); intro.textContent = `An example chosen because it shows both adjustments clearly: a two-bed let ${E.km} km away in ${fmtM(E.m)}.`;
    const t = document.createElement("table"); t.className = "calc";
    [["Agreed rent", E.rent],
     [`Updated with the Lewisham two-bed rent index (${sign(E.time_pct)})`, E.today],
     [`Adjusted for the difference between neighbourhoods (${sign(E.loc_pct)})`, E.adjusted]].forEach(([label, v], i, arr) => {
      const r = t.insertRow(); r.insertCell().textContent = label; const c = r.insertCell(); c.textContent = gbp(v); if (i === arr.length - 1) r.className = "end"; });
    const after = document.createElement("p"); after.textContent = `${gbp(E.adjusted)} is the figure used in the median.`;
    const note = document.createElement("p"); note.className = "note-sm";
    note.textContent = `Flats in its neighbourhood sell for ${Math.abs(E.area_pct)}% ${E.area_pct >= 0 ? "more" : "less"} than around the example flat. ` +
      `Rents vary less than prices, so the adjustment uses a location sensitivity of ${(E.beta || 0).toFixed(2)}` +
      (E.beta_at_min ? `, the model's minimum (the estimate from current lets, ${E.beta_est.toFixed(2)}, is just below it).` : ", estimated from current lets.");
    w.append(intro, t, after, note);
  } else { w.previousElementSibling?.remove(); w.remove(); }
}
function kde(vals, lo, hi, n = 120) {
  const sd = Math.sqrt(vals.reduce((s, v) => s + (v - median(vals)) ** 2, 0) / vals.length);
  const iqr = quant(vals, .75) - quant(vals, .25), bw = Math.max(1, 0.9 * Math.min(sd, iqr / 1.34) * Math.pow(vals.length, -0.2));
  const out = []; for (let i = 0; i <= n; i++) { const x = lo + (hi - lo) * i / n;
    out.push([x, vals.reduce((s, v) => s + Math.exp(-0.5 * ((x - v) / bw) ** 2), 0) / (vals.length * bw * Math.sqrt(2 * Math.PI))]); }
  return out; }

function dist() {
  const box = $("#c-dist"); box.innerHTML = "";
  if (!P.length) return;
  const W = Math.max(300, box.clientWidth), H = 250, m = {l: 8, r: 8, t: 30, b: 28};
  const lo = Math.floor((Math.min(...P, RENT) - 100) / 100) * 100, hi = Math.ceil((Math.max(...P, RENT) + 100) / 100) * 100;
  const x = v => m.l + (v - lo) / (hi - lo) * (W - m.l - m.r);
  const K = kde(P, lo, hi), ymax = Math.max(...K.map(k => k[1]));
  const base = H - m.b - 26, y = d => base - d / ymax * (base - m.t);
  const svg = el("svg", {viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Distribution of comparable agreed rents with the rent marked"}, box);
  const g = el("defs", {}, svg); const lg = el("linearGradient", {id: "kd", x1: 0, x2: 0, y1: 0, y2: 1}, g);
  el("stop", {offset: "0%", "stop-color": css("--mkt"), "stop-opacity": .45}, lg); el("stop", {offset: "100%", "stop-color": css("--mkt"), "stop-opacity": .04}, lg);
  el("path", {d: `M${x(K[0][0])},${base}` + K.map(k => `L${x(k[0])},${y(k[1])}`).join("") + `L${x(K[K.length - 1][0])},${base}Z`, fill: "url(#kd)"}, svg);
  el("path", {d: K.map((k, i) => (i ? "L" : "M") + x(k[0]) + "," + y(k[1])).join(""), fill: "none", stroke: "var(--mkt)", "stroke-width": 2}, svg);
  el("line", {x1: m.l, x2: W - m.r, y1: base, y2: base, class: "ax"}, svg);
  // rug of individual lets
  D.points.forEach(p => { el("line", {x1: x(p.v), x2: x(p.v), y1: base + 5, y2: base + 21, stroke: "var(--mkt)", "stroke-width": 1.5, "stroke-opacity": .55, "stroke-linecap": "round"}, svg);
    const h = el("rect", {x: x(p.v) - 4, y: base + 4, width: 8, height: 16, class: "hit"}, svg);
    h.addEventListener("pointermove", e => show(e, [gbp(p.v), `let ${fmtM(p.m)} · ${p.km} km away`, "adjusted to this location & today"]));
    h.addEventListener("pointerleave", hide); });
  const vline = (v, c, label, wgt, side) => { el("line", {x1: x(v), x2: x(v), y1: m.t - 6, y2: base, stroke: c, "stroke-width": wgt}, svg);
    tx(svg, x(v) + (side === "end" ? -6 : 6), m.t - 2, label, "strong", side); };
  vline(MKT, "var(--mkt)", `Median ${gbp(MKT)}`, 2, RENT >= MKT ? "end" : "start");
  vline(RENT, "var(--you)", `Current rent ${gbp(RENT)}`, 3, RENT >= MKT ? "start" : "end");
  ticks(lo, hi, W < 520 ? 4 : 7).forEach(t => tx(svg, x(t), H - 4, gbp(t), null, "middle"));
}

function recent() {
  const R = D.recent || [], box = $("#recent"); box.innerHTML = ""; if (!R.length) return;
  const cheaper = R.filter(r => r.rent < RENT).length;
  $("#recent-sum").textContent = `${cheaper} of the ${R.length} latest two-bed lets within 2 km were agreed below the current rent.`;
  const W = Math.max(300, box.clientWidth), narrow = W < 460, rowH = 40, m = {l: narrow ? 92 : 120, r: narrow ? 70 : 96, t: 30, b: 8};
  const H = m.t + m.b + R.length * rowH, span = Math.max(100, ...R.map(r => Math.abs(r.rent - RENT))) * 1.05;
  const x0 = m.l + (W - m.l - m.r) * (Math.max(0, ...R.map(r => RENT - r.rent)) / (Math.max(0, ...R.map(r => RENT - r.rent)) + Math.max(0, ...R.map(r => r.rent - RENT)) || 1));
  const sc = (W - m.l - m.r) / ((Math.max(0, ...R.map(r => RENT - r.rent)) + Math.max(0, ...R.map(r => r.rent - RENT))) || span);
  const svg = el("svg", {viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Latest agreed lets compared with the current rent"}, box);
  R.forEach((r, i) => { const yy = m.t + i * rowH + rowH / 2, diff = r.rent - RENT, xe = x0 + diff * sc;
    const d = new Date(r.d).toLocaleDateString("en-GB", {day: "numeric", month: "short"});
    tx(svg, m.l - 12, yy + 4, `${d} · ${r.km} km`, "lbl", "end");
    el("rect", {x: Math.min(x0, xe), y: yy - 10, width: Math.max(3, Math.abs(xe - x0)), height: 20, rx: 6, fill: diff < 0 ? "var(--mkt)" : "var(--you)"}, svg);
    // Each price sits where its bar ends: inside the tip of a cheaper (blue) bar when it fits, otherwise just outside.
    const t = tx(svg, xe + (diff < 0 ? 10 : 8), yy + 4, gbp(r.rent), "strong", "start");
    if (diff < 0) { if (t.getComputedTextLength() + 20 <= x0 - xe) t.classList.add("onbar");
      else { t.setAttribute("x", xe - 8); t.setAttribute("text-anchor", "end"); } } });
  el("line", {x1: x0, x2: x0, y1: m.t - 12, y2: H - m.b, stroke: "var(--ink2)", "stroke-dasharray": "3 3"}, svg);
  tx(svg, x0, m.t - 16, `Current rent ${gbp(RENT)}`, "strong", "middle");
}
function trend() {
  const box = $("#c-trend"); box.innerHTML = "";
  // Wide screens: label each line at its end. Narrow screens: a small legend instead.
  const wide = box.clientWidth >= 560;
  if (wide) $("#lg-trend").innerHTML = "";
  else legend("#lg-trend", [["Agreed rents nearby", css("--mkt")], ["Current rent", css("--you")], ...(D.proposed ? [["Expected new rent", css("--prop"), "d"]] : [])]);
  // One time span for every line: from the start of this tenancy to today.
  const start = D.history.length ? D.history[0].from : D.trendEq[0]?.m;
  const T = D.trendEq.filter(t => t.m >= start); if (!T.length) return;
  const now = new Date(), monthEnd = s => { const [y, mo] = s.split("-").map(Number); const d = new Date(y, mo, 0); return d > now ? now : d; };
  const t0 = monthEnd(start), t1 = now;
  // The increase would start a year after the last one (same day of the month); the chart runs on to just past it.
  const last = D.history[D.history.length - 1], [ly, lm] = last.from.split("-").map(Number);
  const tp = D.proposed ? new Date(ly + 1, lm - 1, 24) : null, tE = tp && tp > now ? new Date(+tp + 30 * 864e5) : now;
  const W = Math.max(300, box.clientWidth), H = W < 520 ? 260 : 330, m = {l: 52, r: wide ? 150 : 16, t: 14, b: 28};
  const vals = T.map(t => t.med).concat(D.history.map(h => h.rent), D.proposed || []);
  const lo = Math.floor((Math.min(...vals) - 120) / 250) * 250, hi = Math.ceil((Math.max(...vals) + 80) / 250) * 250;
  const x = d => m.l + (new Date(d) - t0) / (tE - t0) * (W - m.l - m.r), y = v => H - m.b - (v - lo) / (hi - lo) * (H - m.t - m.b);
  const svg = el("svg", {viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Typical agreed rents nearby over time against this tenancy's rent"}, box);
  ticks(lo, hi, 4).forEach(t => { el("line", {x1: m.l, x2: W - m.r, y1: y(t), y2: y(t), class: "gl"}, svg); tx(svg, m.l - 8, y(t) + 4, gbp(t), null, "end"); });
  tx(svg, m.l, H - 6, String(t0.getFullYear()), null, "start");
  for (let yr = t0.getFullYear() + 1; yr <= tE.getFullYear(); yr++) { const d = new Date(yr, 0, 1); tx(svg, x(d), H - 6, String(yr), null, "middle"); }
  const xm = s => x(monthEnd(s));
  el("path", {d: T.map((t, i) => (i ? "L" : "M") + xm(t.m) + "," + y(t.med)).join(""), fill: "none", stroke: "var(--mkt)", "stroke-width": 3, "stroke-linejoin": "round", "stroke-linecap": "round"}, svg);
  let p = ""; D.history.forEach((h, i) => { const nx = i + 1 < D.history.length ? D.history[i + 1].from + "-01" : t1; const xs = Math.max(m.l, x(h.from + "-01"));
    p += (i ? "L" : "M") + xs + "," + y(h.rent) + "L" + x(nx) + "," + y(h.rent); });
  el("path", {d: p, fill: "none", stroke: "var(--you)", "stroke-width": 3, "stroke-linejoin": "round"}, svg);
  if (D.proposed) { const cx = x(tp > now ? tp : t1), cy = y((D.proposed[0] + D.proposed[1]) / 2);
    // The rent line carries on dashed (the future) and steps up into the beacon, like the past rises.
    el("path", {d: `M${x(t1)},${y(last.rent)}H${cx}V${cy + 9}`, fill: "none", stroke: "var(--you)",
      "stroke-width": 2, "stroke-dasharray": "5 4", "stroke-opacity": .7}, svg);
    el("circle", {cx, cy, r: 6, fill: "none", stroke: "var(--prop)", "stroke-width": 2, class: "beacon"}, svg);
    el("circle", {cx, cy, r: 6, fill: "none", stroke: "var(--prop)", "stroke-width": 2, class: "beacon b2"}, svg);
    el("circle", {cx, cy, r: 6, fill: "var(--prop)", stroke: "var(--surface)", "stroke-width": 2}, svg); }
  if (wide) {
    tx(svg, x(t1) + 8, y(T[T.length - 1].med) + 4, "Agreed rents nearby", "lbl");
    tx(svg, x(t1) - 4, y(last.rent) - 9, "Current rent", "strong", "end");
    if (D.proposed) tx(svg, x(tp > now ? tp : t1) + 14, y((D.proposed[0] + D.proposed[1]) / 2) + 4, `Expected ${gbp(D.proposed[0])}–${gbp(D.proposed[1])}`, "lbl"); }
  const cross = el("line", {y1: m.t, y2: H - m.b, stroke: "var(--axis)", opacity: 0}, svg);
  const ov = el("rect", {x: m.l, y: m.t, width: x(t1) - m.l, height: H - m.t - m.b, class: "hit"}, svg);
  ov.addEventListener("pointermove", e => { const pt = svg.createSVGPoint(); pt.x = e.clientX; pt.y = e.clientY; const sx = pt.matrixTransform(svg.getScreenCTM().inverse()).x;
    const d = new Date(+t0 + (sx - m.l) / (W - m.l - m.r) * (tE - t0)), key = d.toISOString().slice(0, 7);
    const t = T.reduce((b, v) => !b || Math.abs(monthEnd(v.m) - d) < Math.abs(monthEnd(b.m) - d) ? v : b, null);
    const h = [...D.history].reverse().find(h => h.from <= key);
    cross.setAttribute("x1", sx); cross.setAttribute("x2", sx); cross.setAttribute("opacity", 1);
    show(e, [fmtM(key), `Typical agreed rent nearby ${gbp(t.med)} (12 months to ${fmtM(t.m)})`, ...(h ? [`Current rent ${gbp(h.rent)}`] : [])]); });
  ov.addEventListener("pointerleave", () => { cross.setAttribute("opacity", 0); hide(); });
}
function reveals() {
  // Fade cards up as they come into view. Robust by design: position checks on scroll (no reliance on
  // IntersectionObserver), and a safety net that shows everything after 2.5 s whatever happens.
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const els = [...document.querySelectorAll("main .card, main .dash-head")];
  els.forEach((e, i) => { if (e.getBoundingClientRect().top > innerHeight * 0.92) { e.classList.add("reveal"); e.style.transitionDelay = (i % 3) * 60 + "ms"; } });
  let ticking = false;
  const check = () => { ticking = false; const lim = innerHeight * 0.94;
    document.querySelectorAll(".reveal:not(.in)").forEach(e => { if (e.getBoundingClientRect().top < lim) e.classList.add("in"); }); };
  addEventListener("scroll", () => { if (!ticking) { ticking = true; requestAnimationFrame(check); } }, {passive: true});
  addEventListener("resize", check);
  setTimeout(() => document.querySelectorAll(".reveal").forEach(e => e.classList.add("in")), 2500);
  check();
}

function all() { header(); dist(); recent(); trend(); }
all(); reveals();
let lw = innerWidth; addEventListener("resize", () => { if (Math.abs(innerWidth - lw) > 40) { lw = innerWidth; all(); } });
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", all);
</script>
</body>
</html>
"""
