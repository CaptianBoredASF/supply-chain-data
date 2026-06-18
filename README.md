# Supply Chain Tableau Data Pack (SKU × DC × Week)

Granular, synchronized sample data for **operational** and **executive** supply chain dashboards.

## GitHub

**Repo:** https://github.com/CaptianBoredASF/supply-chain-data.git  
**Size:** ~612 MB total — all `*.csv` files use **Git LFS** (two files are ~283 MB each; GitHub rejects files &gt;100 MB without LFS).

```powershell
git clone https://github.com/CaptianBoredASF/supply-chain-data.git
cd supply-chain-data
git lfs pull
```

Regenerate locally: `python scripts/generate_supply_chain_data.py`

---
## What's in the pack

| File | Grain | Rows (approx.) | Use |
|------|-------|----------------|-----|
| **`supply_chain_sku_master.csv`** | Week × SKU × DC | ~628K | **Start here** for WoW / SKU / DC analysis |
| `fact_sku_dc_weekly.csv` | Week × SKU × DC | ~628K | Same as master (star-schema fact) |
| `fact_sku_dc_monthly.csv` | Month × SKU × DC | ~144K | MoM dashboards |
| `sku_dc_underperformer_summary.csv` | SKU × DC (latest 4 weeks) | ~4K | Exception / priority queue |
| `supply_chain_executive_rollup.csv` | Month × Category × Region | ~900 | Executive KPI dashboard |
| `dim_sku.csv` | 400 SKUs | 400 | Product catalog master |
| `dim_sku_planning.csv` | 400 SKUs | 400 | MOQ, case pack, lead time, DOS, reorder, shelf life |
| `sku_dc_oversupply_summary.csv` | SKU × DC (latest 4 weeks) | ~4K | Oversupply exception queue |
| **`supply_chain_kpi_scorecard.csv`** | 27 KPIs × periods (wide) | 27 | **KPI scorecard — Excel template** |
| `supply_chain_kpi_scorecard_long.csv` | Metric × period (tidy) | ~350 | Scorecard in Tableau |
| `network_kpi_weekly.csv` | Week (network) | 157 | WoW scorecard / trends |
| `network_kpi_monthly.csv` | Month (network) | 36 | MoM scorecard / trends |
| `dim_dc.csv` | 10 DCs | 10 | Distribution center master |
| `dim_date_weekly.csv` | 157 weeks | 157 | WoW date spine |
| `dim_date_monthly.csv` | 36 months | 36 | MoM date spine |
| `dim_events.csv` | Events | 6 | Annotate supply disruptions |

## Scope

| Dimension | Count |
|-----------|-------|
| **SKUs** | **400** (80 phones, 70 tablets, 80 laptops, 70 wearables, 100 accessories) |
| **DCs** | **10** across 5 regions |
| **Timeline** | **Jan 2, 2023 → Dec 29, 2025** (157 ISO weeks) |

### DCs

| DC ID | Name | Region |
|-------|------|--------|
| DC01 | Edison NJ | Northeast |
| DC02 | Boston MA | Northeast |
| DC03 | Atlanta GA | Southeast |
| DC04 | Orlando FL | Southeast |
| DC05 | Chicago IL | Midwest |
| DC06 | Columbus OH | Midwest |
| DC07 | Dallas TX | Southwest |
| DC08 | Phoenix AZ | Southwest |
| DC09 | Los Angeles CA | West |
| DC10 | Seattle WA | West |

## Oversupply planning parameters (correlated)

Each SKU carries planning settings that **drive** inventory outcomes:

| Parameter | Field(s) | How it shows up in data |
|-----------|----------|-------------------------|
| MOQ | `MOQ`, `MOQ Excess Units`, `MOQ To Demand Ratio` | High MOQ → larger `Planned Order Qty`, higher `Excess Units` |
| Case Pack | `Case Pack` | Rounds orders up → lumpiness in `On Hand Units` WoW |
| Lead Time | `Lead Time Days` | Longer lead time → higher safety/reorder cover |
| Safety Stock | `Safety Stock Days`, `Safety Stock` | High vs variability → elevated `Days of Supply` |
| Target DOS | `Target DOS Days`, `DOS Gap` | Target set high → persistent `Oversupply Flag` |
| Reorder Point | `Reorder Point Days`, `Reorder Point Units` | Triggers early → extra `On Hand Units` |
| Forecast | `Forecast Bias Pct`, `Forecast Inflation Units` | Forecast > actual → over-procurement |
| Order Frequency | `Order Frequency Days` | Infrequent orders → weekly spikes in inventory |
| Supplier Fill Rate Assumption | `Supplier Fill Rate Assumption`, `Supplier Buffer Units` | Low assumption → planner buffer stock |
| Shelf Life | `Shelf Life Days`, `Expiry Risk Flag` | Short shelf life + high DOS → expiry risk |

**Primary Oversupply Driver** on each row identifies the dominant root cause for that SKU.

## Key fields for SKU tracking dashboards

| Field | Purpose |
|-------|---------|
| `Oversupply Flag` | Y when inventory overload ≥ 20% above target DOS |
| `Inventory Status` | Oversupply / Balanced / Stockout Risk |
| `Excess Value` | Dollar impact of overstock |
| `Inventory Planning Profile` | Balanced → Critical Oversupply |
| `Expiry Risk Flag` | Shelf-life exposure |
| `Planned Order Qty` | What replenishment logic ordered |
| `MOQ Excess Units` | Units forced by MOQ/case pack rounding |

## KPI scorecard (Excel template)

See **`KPI_SCORECARD.md`** for full definitions and Excel/Tableau setup.

| File | Use |
|------|-----|
| `supply_chain_kpi_scorecard.csv` | Wide layout — connect to Excel scorecard (Last Year, Current Year, YoY, Month 4–1, Week 8–1, WoW) |
| `supply_chain_kpi_scorecard_long.csv` | Tidy layout for Tableau |
| `network_kpi_weekly.csv` / `network_kpi_monthly.csv` | Validate trends and build custom charts |

All scorecard metrics roll up from `supply_chain_sku_master.csv` and stay consistent with dashboards 1–4.

## Tableau — oversupply dashboard

1. Connect **`supply_chain_sku_master.csv`** + **`dim_sku_planning.csv`** on `SKU ID`
2. Filter `Oversupply Flag = Y` or use **`sku_dc_oversupply_summary.csv`**
3. Sort by `Excess Value` descending
4. Color by `Primary Oversupply Driver`
5. WoW: `Year Week Sort` vs `Days of Supply` or `Excess Units`


| Field | Purpose |
|-------|---------|
| `Underperforming Flag` | Y when fill + service both miss target (or critically low) |
| `Below Target Fill Rate` | Y/N vs 97% target |
| `Below Target Service Level` | Y/N vs 96% target |
| `Fill Rate Gap` / `Service Level Gap` | Distance from target |
| `Performance Profile` | Strong / Average / At Risk / Chronic |
| `Backorder Units`, `Lost Sales` | Quantify impact |
| `Priority Status` | Critical / Watch / Stable (in underperformer summary) |
| `Fill Rate WoW Change` | Week-over-week movement |

## Tableau — WoW SKU dashboard

1. Connect to **`supply_chain_sku_master.csv`**
2. Set types:
   - **Dimensions:** SKU ID, SKU Name, Category, DC ID, DC Name, Region, Year Week, Year Week Sort, Year Month
   - **Measures:** Fill Rate, Service Level, Revenue, Lost Sales, etc.
3. Format rate fields as **Percentage**

### WoW trend (one SKU or top N)

- Columns: `Year Week Sort` (discrete, ascending)
- Rows: `AVG(Fill Rate)`, `AVG(Service Level)`
- Filters: SKU, DC, Category, Region
- Reference line: 97% fill / 96% service

### Underperforming SKUs across all DCs

- Source: `sku_dc_underperformer_summary.csv`
- Filter: `Priority Status` = Critical or Watch
- Sort: `Total Lost Sales` descending
- Show: SKU Name, DC Name, Avg Fill Rate, Avg Service Level, Underperforming Weeks

### MoM view

Use **`fact_sku_dc_monthly.csv`** with `Year Month Sort` on columns.

## Tableau — Executive dashboard

Use **`supply_chain_executive_rollup.csv`** (same structure as the original category-level pack).

| KPI | Aggregation |
|-----|-------------|
| Revenue | SUM |
| Lost Sales | SUM |
| Fill Rate | AVG |
| Service Level | AVG |
| Forecast Accuracy | AVG |
| WAPE | AVG |

## Star schema joins

```
fact_sku_dc_weekly.Week Start Date = dim_date_weekly.Week Start Date
fact_sku_dc_weekly.SKU ID = dim_sku.SKU ID
fact_sku_dc_weekly.DC ID = dim_dc.DC ID
```

## Regenerate

```bash
python scripts/generate_supply_chain_data.py
```

Fixed seed (`42`) — reproducible output.
