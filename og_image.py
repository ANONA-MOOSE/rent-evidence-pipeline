#!/usr/bin/env python3
"""
Render the link-preview image (docs/brand/og.png, 1200x630) in the public page's style, drawn from the
same data as the page's top chart (agreed rents nearby, current rent, expected new rent).

  python3 og_image.py        # then public_site.py --deploy copies it into the site

Uses the headless Chromium that Playwright installs (or Google Chrome / Brave if present).
"""
import glob
import os
import subprocess
import tempfile
from datetime import date

import public_page

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "docs", "brand", "og.png")
CAT = os.path.join(HERE, "docs", "brand", "logo-512.png")


def _browser():
    cands = sorted(glob.glob(os.path.expanduser("~/Library/Caches/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell")), reverse=True)
    cands += ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"]
    for c in cands:
        if os.path.exists(c):
            return c
    raise SystemExit("No headless Chromium/Chrome found (install with: npx playwright install chromium-headless-shell)")


def _chart(d, W=600, H=330):
    """SVG paths for the chart, from the tenancy start to today (same data as the page's top chart)."""
    start = d["history"][0]["from"]
    T = [t for t in d["trendEq"] if t["m"] >= start]
    def month_end(m):
        y, mo = map(int, m.split("-"))
        nxt = date(y + (mo == 12), mo % 12 + 1, 1)
        return min(date.fromordinal(nxt.toordinal() - 1), date.today())
    t0, t1 = month_end(start), date.today()
    vals = [t["med"] for t in T] + [h["rent"] for h in d["history"]] + (d["proposed"] or [])
    lo, hi = min(vals) - 120, max(vals) + 120
    m = {"l": 24, "r": 40, "t": 24, "b": 28}
    x = lambda dt: m["l"] + (dt - t0).days / max(1, (t1 - t0).days) * (W - m["l"] - m["r"])
    y = lambda v: H - m["b"] - (v - lo) / (hi - lo) * (H - m["t"] - m["b"])
    med = "M" + "L".join(f"{x(month_end(t['m'])):.1f},{y(t['med']):.1f}" for t in T)
    rent, hist = "", d["history"]
    for i, h in enumerate(hist):
        y0 = y(h["rent"]); xs = max(m["l"], x(date.fromisoformat(h["from"] + "-01")))
        xe = x(date.fromisoformat(hist[i + 1]["from"] + "-01")) if i + 1 < len(hist) else x(t1)
        rent += f"{'L' if i else 'M'}{xs:.1f},{y0:.1f}L{xe:.1f},{y0:.1f}"
    grid = "".join(f'<line x1="{m["l"]}" x2="{W - m["r"]}" y1="{gy:.1f}" y2="{gy:.1f}" stroke="rgba(255,255,255,.07)"/>'
                   for gy in (m["t"] + i * (H - m["t"] - m["b"]) / 4 for i in range(5)))
    prop = ""
    if d["proposed"]:
        px, py = x(t1) - 4, y(sum(d["proposed"]) / 2)
        prop = (f'<circle cx="{px:.1f}" cy="{py:.1f}" r="22" fill="none" stroke="#ef6b6b" stroke-opacity=".25" stroke-width="2"/>'
                f'<circle cx="{px:.1f}" cy="{py:.1f}" r="13" fill="none" stroke="#ef6b6b" stroke-opacity=".55" stroke-width="2"/>'
                f'<circle cx="{px:.1f}" cy="{py:.1f}" r="7" fill="#ef6b6b"/>')
    return f'''<svg viewBox="0 0 {W} {H}" width="{W}" height="{H}">{grid}
  <path d="{med}" fill="none" stroke="#4a93ee" stroke-width="5" stroke-linejoin="round" stroke-linecap="round" filter="url(#glow)"/>
  <path d="{rent}" fill="none" stroke="#ff7d3b" stroke-width="5" stroke-linejoin="round" filter="url(#glow)"/>{prop}
  <defs><filter id="glow" x="-10%" y="-10%" width="120%" height="120%"><feGaussianBlur stdDeviation="4" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter></defs>
</svg>'''


def html(d):
    return f'''<!doctype html><html><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@500;800&display=block" rel="stylesheet">
<style>
*{{box-sizing:border-box}}html,body{{margin:0;width:1200px;height:630px;overflow:hidden}}
body{{background:#0a090c;color:#f4f2f6;font-family:Inter,system-ui,sans-serif;position:relative}}
.glow{{position:absolute;inset:-20%;filter:blur(50px);background:
  radial-gradient(34% 40% at 24% 40%,rgba(214,74,140,.45),transparent 70%),
  radial-gradient(26% 30% at 10% 70%,rgba(235,104,52,.28),transparent 70%),
  radial-gradient(34% 40% at 78% 52%,rgba(120,64,200,.26),transparent 70%)}}
.copy{{position:absolute;left:64px;top:150px;width:560px}}
.badge{{display:inline-flex;align-items:center;gap:10px;padding:6px 14px 6px 6px;border-radius:999px;border:1px solid rgba(255,255,255,.16);
  background:rgba(255,255,255,.05);font-size:19px;color:rgba(244,242,246,.82)}}
.badge b{{background:linear-gradient(90deg,#e2652f,#d6408c);color:#fff;font-size:16px;padding:4px 12px;border-radius:999px}}
h1{{margin:26px 0 0;font-weight:800;font-size:86px;white-space:nowrap;line-height:.92;letter-spacing:-.045em}}
h1 span{{display:block;background:linear-gradient(90deg,#ff8a4c,#ef5a8a 60%,#c86bd8);-webkit-background-clip:text;background-clip:text;color:transparent;padding-bottom:6px}}
p{{margin:24px 0 0;font-size:31px;line-height:1.25;font-weight:500;color:rgba(244,242,246,.86);letter-spacing:-.01em}}
.win{{position:absolute;left:640px;top:150px;width:500px;border-radius:18px;border:1px solid rgba(255,255,255,.13);background:rgba(20,18,24,.9);
  box-shadow:0 40px 100px rgba(0,0,0,.6);overflow:hidden}}
.bar{{display:flex;gap:9px;padding:14px 16px;border-bottom:1px solid rgba(255,255,255,.08)}}
.bar i{{width:13px;height:13px;border-radius:50%;background:#ff5f57}}.bar i:nth-child(2){{background:#febc2e}}.bar i:nth-child(3){{background:#28c840}}
.win svg{{display:block;width:500px;height:auto;padding:6px}}
.cat{{position:absolute;left:1000px;top:28px;width:170px;transform:rotate(8deg);
  filter:drop-shadow(4px 0 0 #fff) drop-shadow(-4px 0 0 #fff) drop-shadow(0 4px 0 #fff) drop-shadow(0 -4px 0 #fff) drop-shadow(0 18px 28px rgba(0,0,0,.55))}}
</style></head><body><div class="glow"></div>
<div class="copy"><span class="badge"><b>Live</b>Agreed rents, tracked daily</span>
<h1>Rent Control<span>JUDO</span></h1><p>Using the force of the market,<br>against itself.</p></div>
<div class="win"><div class="bar"><i></i><i></i><i></i></div>{_chart(d)}</div>
<img class="cat" src="file://{CAT}">
</body></html>'''


def main():
    d = public_page.summary()
    with tempfile.TemporaryDirectory() as tmp:
        page = os.path.join(tmp, "og.html")
        with open(page, "w", encoding="utf-8") as f:
            f.write(html(d))
        subprocess.run([_browser(), "--headless", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
                        "--window-size=1200,630", "--virtual-time-budget=6000", "--allow-file-access-from-files",
                        f"--screenshot={OUT}", "file://" + page], check=True, capture_output=True, timeout=90)
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
