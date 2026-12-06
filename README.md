<p align="center">
  <img src="docs/brand/icon-192.png" width="96" height="96" alt="Rent Control JUDO logo: a black-and-white cat">
</p>

<h1 align="center">Rent Control JUDO</h1>

<p align="center"><i>Using the force of the market, against itself.</i></p>

<p align="center"><b>Gather your own evidence to challenge a rent increase at the First-tier Tribunal: automatically, every day.</b></p>

<p align="center"><a href="https://rent-evidence-demo.pages.dev"><b>Live demo →</b></a></p>

<p align="center">
  <a href="https://rent-evidence-demo.pages.dev"><img src="docs/screenshots/hero-dark.jpg" width="820" alt="Rent Control JUDO: the cat mascot perched on a chart of agreed rents nearby, the current rent above them, and the expected new rent pulsing in March 2027"></a>
</p>

Since 1 May 2026 (the Renters' Rights Act 2025), a private landlord in England can only raise the rent with a
Section 13 notice (Form 4A), and the tenant can ask the First-tier Tribunal (Property Chamber) to decide the
open-market rent. The landlord's proposal caps the new rent, and the tribunal can set it below the current rent.
If it decides after the notice's start date, the new rent isn't backdated. [HM Courts & Tribunals Service guidance](https://www.gov.uk/guidance/apply-for-an-open-market-rent-determination) · [Example of a decision below the existing rent](https://assets.publishing.service.gov.uk/media/6aeb50fec3f85a848b0bcb89/261030_Panel_Decision.pdf)

What wins these cases is good evidence: comparable lets that really are comparable, adjusted openly, and dated
proof of the flat's condition.

This project builds that evidence for one flat, keeps it up to date every day, and publishes an anonymised
copy (the live demo: a two-bed flat in south-east London) so others can see how it works.

## The public page

- **Top chart:** agreed rents nearby (a 12-month rolling median) against the example tenancy's rent since it began.
  The rent line carries on dashed to the expected new rent, which pulses at its likely start date.
- **The headline:** how far the rent sits above the median of comparable agreed lets, adjusted for date and
  location, and what share of those lets were cheaper. Each let is a tick under the curve.
- **Recent agreed lets nearby:** the six latest two-bed lets within 2 km, each shown above or below the current rent.
- **Where does the median come from?** Three plain steps, a check that the answer holds at every distance (1–4 km)
  and period (12–36 months), and one let worked through from agreed rent to adjusted figure.

Every figure is drawn from the database on each rebuild, and each appears once. Hover any chart for the numbers
behind it. The page follows the viewer's light or dark setting and works on a phone.

<p align="center">
  <img src="docs/screenshots/evidence-light.jpg" width="560" alt="Light mode: the gap above the local median, the distribution of comparable lets, recent agreed lets nearby, and where the median comes from">
  &nbsp;
  <img src="docs/screenshots/mobile-dark.jpg" width="240" alt="Phone view: the hero with the cat and the chart, the rent line stepping up to the expected new rent">
</p>

The full working (evidence log, every adjustment line by line, tribunal decisions, a spreadsheet laid out for the
tribunal forms) stays in a private dashboard on the tenant's own computer.

## How it works

![How the daily pipeline works](docs/pipeline.svg)

## What it does

| Step | Detail |
|---|---|
| **Collect** | OpenRent area searches embed every listing nearby, including recently let-agreed ones. Each listing page gives the let-agreed date; each landlord's page lists their past lets. Polite request rate, saved snapshots. |
| **Official data** | ONS Price Index of Private Rents (to bring older lets to today's money); ONS median flat prices by neighbourhood (MSOA) to adjust for location; EPC ratings and floor areas; railway stations from OpenStreetMap; published tribunal rent decisions nearby (via Rent Rise Check), each re-checked against the GOV.UK decision text. |
| **Clean** | Drops bills-included lets, rooms and HMOs, short lets, duplicate adverts, neighbourhoods that are a different price market, and statistical outliers. Comparables are chosen by similarity rules, **never by price**. |
| **Adjust** | An adjustment grid in the style a surveyor would use: time (ONS index), location (each let is scaled to the local price level by how strongly rents follow neighbourhood flat prices, *estimated from the data*), building type, station access, layout, energy rating, size, garden, parking, and the subject flat's open defects. Every percentage is shown line by line. |
| **Test** | A sensitivity table gives the median under every reasonable distance and period, with bootstrap intervals, so the conclusion doesn't depend on one filter. |
| **Evidence log** | Drop photos, saved emails and notes into `evidence/defects/<issue>/`; dates are read from the files themselves and a dated condition log is built. Optional AI review (Anthropic API) describes photos and pulls dated events out of correspondence. |
| **Outputs** | A private dashboard and a spreadsheet laid out for the tribunal forms (MR1/MR3), a public, privacy-checked page, and its link-preview image (`og_image.py`). |
| **Fail loudly** | Waits up to 15 minutes for a connection after the computer wakes, retries at midday and evening if the morning run failed, and stops without rebuilding (with a notification) if most searches fail. The last good update is shown on the dashboard. |

## Privacy by design

- Everything about your own flat (address, rent, defects, correspondence, names) lives in `config_local.py`,
  `evidence/` and `notes/`. **None of it can be committed**: `.gitignore` is an allow-list of code files only.
- The public page (`public_site.py`) drops the evidence log, key dates, listing text, AI notes and full postcodes,
  then a privacy check scans the finished page for your blocklist words, email addresses and full UK postcodes.
  If anything is found, nothing is published and you get a notification.

## Run it for your own flat

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp config_example.py config_local.py      # then edit: your postcode, rent history, flat details
.venv/bin/python openrent_comps.py crawl  # first collection (takes a while; polite delays)
.venv/bin/python ons_index.py             # ONS rent index
.venv/bin/python area_prices.py           # neighbourhood prices + station distances
.venv/bin/python tribunal_decisions.py    # nearby tribunal decisions
.venv/bin/python openrent_comps.py export # spreadsheet + openrent_data/dashboard.html
```

Daily: `run_daily.sh` runs tribunal decisions, the crawl, checks and the export. On a Mac, schedule
it with a LaunchAgent (`StartCalendarInterval` at, say, 07:15, 12:15 and 18:15: later runs do nothing once the day's
update has succeeded), or use cron elsewhere. `og_image.py` redraws the link-preview image when you want it refreshed. Publish the public page by hand with `public_site.py --deploy`.

`backup.py` (run by `run_daily.sh`) copies the database, saved listing pages and evidence to iCloud Drive (or `BACKUP_DIR`),
because let-agreed listings vanish from OpenRent and can't be collected again later.

Optional keys (plain files next to the code, all git-ignored): `anthropic_key.txt` for AI review,
`epc_token.txt` for EPC floor areas, `cloudflare_token.txt` + `cloudflare_account.txt` (+ optional
`cloudflare_project.txt`) to publish the public page with `public_site.py --deploy` (uses Wrangler: `npm install`; or sign in once with `npx wrangler login` instead of a token).

The ONS rent index uses the Lewisham series; change the area name in `ons_index.py` / `dashboard.py` for another borough.

## Caveats

- Not legal advice. Check your notice and your options with Shelter or Citizens Advice.
- Adjustment percentages are judgement calls; they're visible so they can be challenged and changed.
- Use OpenRent data for your own research at a low request rate, and don't republish listing text or photos.
- ONS data: Open Government Licence v3.0. Stations: © OpenStreetMap contributors (ODbL).

MIT licence.
