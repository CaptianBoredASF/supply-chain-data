# Supply Chain Data & Tableau — Project Context

Use `@PROJECT.md` (this file) or `@SUPPLY_CHAIN.md` in `resume-site` in a new Cursor chat to restore context.

**Last updated:** 2026-06-16  
**Synced with:** `../resume-site/SUPPLY_CHAIN.md` (update both when status changes)

---

## Overview

| Item | Value |
|------|--------|
| **Data folder** | `c:\Users\CaptianBoredASF\OneDrive\Desktop\Cursor\tableau-data-v2\` |
| **Generator** | `scripts/generate_supply_chain_data.py` |
| **Regenerate** | `python scripts/generate_supply_chain_data.py` |
| **Manifest** | `LAST_UPDATED.txt` (written on each generate) |
| **Resume site** | `../resume-site/` → https://www.nathanielnelsond.com |
| **GitHub (site)** | https://github.com/CaptianBoredASF/Website.git |
| **GitHub (this data pack)** | https://github.com/CaptianBoredASF/supply-chain-data.git — CSVs via **Git LFS** (~612 MB) |

**Clone with data:** `git clone <url>` then `git lfs pull`

## Do NOT use

| Path | Why |
|------|-----|
| `tableau-data\` (no `-v2`) | Stale / no COVID shock |
| `tableau-data.zip` | Outdated archive |

---

## Data pack

| File | Grain | Use |
|------|-------|-----|
| `supply_chain_sku_master.csv` | Week × SKU × DC (~628K) | Forecast review, SKU/DC dashboards |
| `supply_chain_executive_rollup.csv` | Month × Category × Region (~900) | Executive dashboard |
| `sku_dc_underperformer_summary.csv` | SKU × DC (latest 4 wks) | **Dashboard 3** fill/service queue |
| `sku_dc_oversupply_summary.csv` | SKU × DC (latest 4 wks) | **Dashboard 4** oversupply queue |
| `supply_chain_kpi_scorecard.csv` | 27 network KPIs (wide) | **KPI scorecard** — Excel template |
| `supply_chain_kpi_scorecard_long.csv` | Metric × period (tidy) | Scorecard in Tableau |
| `network_kpi_weekly.csv` | Week (network rollup) | WoW scorecard trends |
| `network_kpi_monthly.csv` | Month (network rollup) | MoM scorecard trends |
| `sku_dc_forecast_offenders_top25.csv` | Top 25 SKU-DC × week | Optional; pre-ranked for Tableau Public |
| `dim_sku.csv`, `dim_dc.csv`, `dim_sku_planning.csv` | Dimensions | Joins |

**Scope:** 400 SKUs, 10 DCs, 157 weeks (Jan 2023 – Dec 2025)

### Q4 2025 executive metrics (Oct–Dec)

| Metric | Q4 2025 | Q3 2025 | Q4 2024 |
|--------|---------|---------|---------|
| Fill Rate | 96.6% | 96.9% | 88.3% |
| Service Level | 96.6% | 96.8% | 88.9% |
| WAPE | 6.5% | 5.5% | 15.4% |
| Lost Sales | ~$45M | ~$37M | ~$230M |

See `../resume-site/SUPPLY_CHAIN.md` for full sanity checks, dashboard build notes, and executive writeup text.

---

## Dashboard status

| # | Title | Source | Status |
|---|-------|--------|--------|
| 1 | Supply Chain Executive Dashboard | `supply_chain_executive_rollup.csv` | Done, on site |
| 2 | Forecast Accuracy Dashboard | `supply_chain_sku_master.csv` | Done, on site |
| 3 | Fill Service Exception Queue | `sku_dc_underperformer_summary.csv` | Done, on site |
| 4 | Inventory & Oversupply Queue | `sku_dc_oversupply_summary.csv` | **Guide ready — build in Tableau** |

---

## KPI Scorecard (NEW)

**Guide:** `KPI_SCORECARD.md`  
**Primary file:** `supply_chain_kpi_scorecard.csv` — wide layout matching Excel template (27 metrics × Last Year / Current Year / YoY / Month 4–1 / Week 8–1 / WoW)

Derived from `supply_chain_sku_master.csv` — same COVID → recovery → 2025 normal narrative as executive dashboards.

| Metric | 2024 | 2025 |
|--------|------|------|
| Fill Rate | ~82% | ~96% |
| Revenue | ~$5.6B | ~$7.6B |
| Inventory $ (EOY) | ~$1.56B | ~$1.70B |

---

## Dashboard 4 — Inventory & Oversupply (IN PROGRESS)

**Source:** `sku_dc_oversupply_summary.csv` (+ optional `dim_sku_planning.csv`)  
**Build guide:** `DASHBOARD_4_GUIDE.md` (Sheet A onward, same format as Dashboard 3)

Key fields: `Total Excess Value`, `Avg Days of Supply`, `Primary Oversupply Driver`, `Priority Status`, `Oversupply Weeks`

### Sanity check — oversupply summary

| Metric | Value |
|--------|-------|
| As-of week | 2026-W01 |
| Critical pairs | 2,485 |
| Watch pairs | 99 |
| Action queue excess (4 wks) | ~$1.93B |
| Total excess (all rows) | ~$2.06B |
| Expiry risk (Critical) | 1,155 |
| Top row | Los Angeles CA \| Nova Smartphone 256GB 17 — ~$5.8M excess, 156 DOS |
| Primary drivers (by $) | Reorder Point, Shelf Life, Target DOS, MOQ |

---

## Agent instructions

- **Update this file** and `resume-site/SUPPLY_CHAIN.md` at end of significant sessions.
- **Do not commit** without user request.
- CSVs stay local (too large for git).

## Regenerate data

```powershell
cd c:\Users\CaptianBoredASF\OneDrive\Desktop\Cursor\tableau-data-v2
python scripts/generate_supply_chain_data.py
```

Then in Tableau: **Data → Replace Data Source** → point at v2 CSVs.
