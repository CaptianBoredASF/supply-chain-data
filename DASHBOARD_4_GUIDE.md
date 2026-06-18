# Dashboard 4 — Inventory & Oversupply Queue  
**Detailed Tableau Public guide (Sheet A onward)**

**Data file:** `c:\Users\CaptianBoredASF\OneDrive\Desktop\Cursor\tableau-data-v2\sku_dc_oversupply_summary.csv`  
**Optional join:** `dim_sku_planning.csv` (not required for v1 — planning fields are already on the summary)

---

## Before you start

```powershell
cd c:\Users\CaptianBoredASF\OneDrive\Desktop\Cursor\tableau-data-v2
python scripts/generate_supply_chain_data.py
```

Use **`tableau-data-v2`** only — not `tableau-data\`.

### Sanity check (current file)

| Metric | Value |
|--------|-------|
| Total SKU-DC pairs | 4,000 |
| Critical | 2,485 |
| Watch | 99 |
| Stable | 1,416 |
| Total excess value (all rows) | ~$2.06B |
| Action queue excess (Critical + Watch) | ~$1.93B |
| Expiry risk pairs (Critical) | 1,155 |
| Top row | Los Angeles CA \| Nova Smartphone 256GB 17 (SPH-0017) — ~$5.8M excess, 156 DOS, Shelf Life driver |
| Critical by region | ~489–502 per region (balanced) |
| Excess by category | Smartphones ~$929M, Laptops ~$535M lead |

**Priority logic in data:** Critical if oversupply ≥3 of last 4 weeks **or** avg DOS > 135% of target DOS; Watch if ≥1 oversupply week.

---

## Setup (once)

### 1. Connect the file
1. Open **Tableau Public**
2. Under **Connect**, click **Text file**
3. Browse to `sku_dc_oversupply_summary.csv` → **Open**
4. Click **Sheet 1** at the bottom to start building

### 2. Fix data types (Data Source tab)
1. Click **Data Source** (bottom left)
2. Set these types:

| Field | Type |
|-------|------|
| Avg Days of Supply, Target Days of Supply, Avg DOS Gap, DOS WoW Change | Number (decimal) |
| Safety Stock Days, Target DOS Days, Reorder Point Days, Lead Time Days | Number (decimal) |
| Total Excess Value, Supplier Fill Rate Assumption | Number (decimal) |
| MOQ, Case Pack, Trailing Weeks, Oversupply Weeks, Shelf Life Days, Order Frequency Days | Number (whole) |
| As Of Week | Date |
| Oversupply Flag, Expiry Risk Flag, Inventory Status, Priority Status, etc. | String |

3. Go back to a worksheet tab

### 3. Create shared calculated fields (before Sheet A)
1. **Data** pane → right-click in empty space → **Create Calculated Field**
2. Create each field below (name must match exactly):

**SKU-DC Key**
```
[SKU ID] + [DC ID]
```

**Critical Flag**
```
[Priority Status] = "Critical"
```

**Watch Flag**
```
[Priority Status] = "Watch"
```

**Action Queue Flag**
```
[Priority Status] = "Critical" OR [Priority Status] = "Watch"
```

**SKU-DC Label** *(used on Sheet F)*
```
[DC Name] + " | " + [SKU Name] + " | " + [SKU ID]
```

**Expiry Risk Flag (Calc)** *(boolean for counts)*
```
[Expiry Risk Flag] = "Y"
```

**DOS Gap Days** *(Sheet F — same as Avg DOS Gap but explicit)*
```
[Avg Days of Supply] - [Target Days of Supply]
```

3. Click **OK** after each one

---

## Sheet A — KPI: Critical SKU-DC Pairs

### A1. New sheet
1. Click the **New Worksheet** icon (bottom tab bar)
2. Double-click the tab name → rename **`A - Critical Pairs`**

### A2. Mark type
1. On the **Marks** card, open the dropdown (usually **Automatic**)
2. Select **Text**

### A3. Build the calculation on the sheet
1. In the **Data** pane, right-click **Critical Flag** → **Convert to Dimension** *(if needed)*
2. Create calculated field **`Critical Pair Count`**:
```
COUNTD(IF [Critical Flag] THEN [SKU-DC Key] END)
```
3. Drag **`Critical Pair Count`** to **Text** on the Marks card
4. Remove any other fields from **Text**, **Rows**, or **Columns**

### A4. Format the number
1. Right-click **`Critical Pair Count`** on the Marks card → **Format**
2. **Numbers** → **Number (Custom)** → **0** decimal places

### A5. Title
1. **Worksheet** menu → **Show Title** *(if hidden)*
2. Double-click title → **`Critical SKU-DC Pairs`**

### A6. Sanity check
- You should see **~2,485** (all rows, no filter yet)

---

## Sheet B — KPI: Watch SKU-DC Pairs

### B1. Duplicate Sheet A
1. Right-click tab **`A - Critical Pairs`** → **Duplicate**
2. Rename duplicate to **`B - Watch Pairs`**

### B2. Swap the measure
1. On **Marks**, remove **`Critical Pair Count`** from **Text**
2. Create calculated field **`Watch Pair Count`**:
```
COUNTD(IF [Watch Flag] THEN [SKU-DC Key] END)
```
3. Drag **`Watch Pair Count`** to **Text**

### B3. Title → **`Watch SKU-DC Pairs`**

### B4. Sanity check
- Should show **~99**

---

## Sheet C — KPI: Total Excess Value

### C1. New sheet → rename **`C - Total Excess Value`**

### C2. Mark type → **Text**

### C3. Measure
1. Drag **`Total Excess Value`** to **Text**
2. Confirm aggregation is **SUM(Total Excess Value)** on the Marks card pill

### C4. Format currency
1. Right-click **SUM(Total Excess Value)** on Marks → **Format**
2. **Numbers** → **Currency (Standard)** → **0** decimals

### C5. Title → **`Total Excess Value (4 wks)`**

### C6. Sanity check
- Unfiltered: **~$2.06B** (includes Stable rows)
- Filter to Action Queue on the **dashboard** → **~$1.93B**

---

## Sheet D — KPI: Avg Days of Supply

### D1. New sheet → rename **`D - Avg Days of Supply`**

### D2. Mark type → **Text**

### D3. Measure
1. Drag **`Avg Days of Supply`** to **Text**
2. Confirm pill says **AVG(Avg Days of Supply)** — click pill → **Measure → Average** if needed

### D4. Format
1. Right-click pill → **Format** → **Number (Standard)** → **1** decimal place
2. Add suffix **days** in title if you want

### D5. Reference line (optional)
- **Analytics** is greyed out on text-only KPIs (no axis). Put target context in the dashboard subtitle instead, e.g. *"Target DOS varies by SKU — see queue table"*.

### D6. Title → **`Avg Days of Supply`**

### D7. Sanity check
- Unfiltered avg ≈ **65 days** network-wide
- With Action Queue filter on dashboard ≈ **81 days**

---

## Sheet E — KPI: Avg DOS Gap

### E1. Duplicate **`D - Avg Days of Supply`** → rename **`E - Avg DOS Gap`**

### E2. Replace measure
1. Remove **AVG(Avg Days of Supply)** from Text
2. Drag **`Avg DOS Gap`** to **Text** → **Average**

### E3. Format → **Number (Standard)**, **1** decimal

### E4. Title → **`Avg Days Above Target DOS`**

### E5. Sanity check
- Unfiltered ≈ **21 days** above target
- Action queue ≈ **31 days** above target

---

## Sheet F — Oversupply Action Queue (main table)

### F1. New sheet → rename **`F - Oversupply Queue`**

### F2. Mark type → **Text**

### F3. Rows — flat label (important)
1. Drag **`SKU-DC Label`** to **Rows**
2. Confirm **discrete** (blue pill), not continuous (green)
3. **Do not** nest DC Name with SKU Name — one flat label per row

### F4. Text table — measures on Marks
1. Drag these to **Text** on the Marks card:
   - **`Avg Days of Supply`**
   - **`Target Days of Supply`**
   - **`Avg DOS Gap`**
   - **`Avg Excess Units`**
   - **`Total Excess Value`**
   - **`Oversupply Weeks`**
   - **`Primary Oversupply Driver`**
   - **`Inventory Planning Profile`**
2. Click the **Text** pill on Marks → **Edit**
3. Arrange on one line or two lines with separators, e.g.:
```
<Avg Days of Supply>  <Target Days of Supply>  <Avg DOS Gap>  <Avg Excess Units>  <Total Excess Value>  <Oversupply Weeks>  <Primary Oversupply Driver>  <Inventory Planning Profile>
```
4. Click **OK**

### F5. Aggregations (verify each pill on Marks)
| Field | Aggregation |
|-------|-------------|
| Avg Days of Supply | **AVG** |
| Target Days of Supply | **AVG** or **MAX** (same per row) |
| Avg DOS Gap | **AVG** |
| Avg Excess Units | **AVG** |
| Total Excess Value | **SUM** |
| Oversupply Weeks | **MAX** or **AVG** |
| Primary Oversupply Driver | **ATTR** or **MAX** |
| Inventory Planning Profile | **ATTR** or **MAX** |

### F6. Sort
1. Click **Sort Descending** on the toolbar  
   **OR**
2. Right-click **Total Excess Value** in the view → **Sort** → **Descending** → **Field** → **Total Excess Value** → **Sum**

### F7. Filter to action queue only
1. Drag **`Action Queue Flag`** to **Filters**
2. Check **True** only → **OK**

### F8. Color by priority
1. Drag **`Priority Status`** to **Color** on Marks
2. **Edit Colors:** **Critical** = red, **Watch** = orange/amber

### F9. Expiry risk highlight (optional)
1. Drag **`Expiry Risk Flag`** to **Shape** or add to **Color** with a second encoding
2. Or filter **`Expiry Risk Flag` = Y** on a duplicate sheet for a "expiry watch" view

### F10. Format columns
1. DOS fields → **Number**, 1 decimal, suffix **days**
2. Excess Value → **Currency**, 0 decimals
3. Excess Units → **Number**, 0 decimals

### F11. Limit rows (optional)
1. **Total Excess Value** → **Filters** → **Top** → Top **100** by Sum of Total Excess Value
2. Or show all Critical + Watch (~2,584 rows) and scroll on dashboard

### F12. Tooltip (optional)
Add: **Category**, **Region**, **Vendor Name**, **MOQ**, **Case Pack**, **Safety Stock Days**, **Shelf Life Days**, **DOS WoW Change**, **Expiry Risk Flag**

### F13. Sanity check
- Top row: **Los Angeles CA \| Nova Smartphone 256GB 17 \| SPH-0017** — ~$5.8M excess
- Row count ≈ **2,584** (Critical + Watch)

---

## Sheet G — Excess Value by Category

### G1. New sheet → **`G - Excess by Category`**

### G2. Chart type
1. **Show Me** → **horizontal bar**  
   **OR** **Marks** → **Bar**

### G3. Build
1. **`Category`** → **Rows**
2. **`Total Excess Value`** → **Columns** (SUM)

### G4. Filter
1. **`Action Queue Flag`** → **Filters** → **True** only

### G5. Sort descending by bar length

### G6. Title → **`Excess Value by Category (Critical + Watch)`**

### G7. Sanity check
- **Smartphones** and **Laptops** should lead

---

## Sheet H — Critical Pairs by Region

### H1. New sheet → **`H - Critical by Region`**

### H2. Build bar chart
1. Drag **`Critical Pair Count`** to **Rows**  
   *(or `COUNTD(IF [Critical Flag] THEN [SKU-DC Key] END)` on Rows)*
2. Drag **`Region`** to **Columns**
3. **Marks** → **Bar**

### H3. Sort descending by count

### H4. Title → **`Critical SKU-DC Pairs by Region`**

### H5. Sanity check
- Regions roughly balanced (~489–502 Critical each)

---

## Sheet I (optional) — Excess by Oversupply Driver

### I1. New sheet → **`I - Excess by Driver`**

### I2. Build
1. **`Primary Oversupply Driver`** → **Rows**
2. **`Total Excess Value`** → **Columns** (SUM)
3. **`Action Queue Flag`** → **Filters** → **True**
4. **Marks** → **Bar**, sort descending

### I3. Title → **`Excess Value by Primary Driver`**

### I4. Sanity check
- **Reorder Point** dominates (~$1.77B of queue excess); **Shelf Life**, **Target DOS**, **MOQ** follow

---

## Sheet J (optional) — Expiry Risk Queue

### J1. New sheet → **`J - Expiry Risk`**

### J2. Build
1. **`Expiry Risk Flag (Calc)`** → **Filters** → **True**
2. **`Action Queue Flag`** → **Filters** → **True**
3. Same table layout as Sheet F (or Top 50 by Excess Value)
4. Title → **`Expiry Risk — Action Queue`**

### J3. Sanity check
- ~**1,155** Critical rows with expiry risk

---

## Dashboard assembly

### Step 1 — New dashboard
1. Click **New Dashboard** icon (bottom)
2. Rename tab **`Inventory Oversupply Queue`**

### Step 2 — Size
1. **Dashboard** → **Size** → **Fixed size**
2. **1600** x **927** (match other site embeds)

### Step 3 — Place objects (top to bottom)
1. Drag **`A - Critical Pairs`** → top left (narrow tile)
2. Drag **`B - Watch Pairs`** next to it
3. Drag **`C - Total Excess Value`**
4. Drag **`D - Avg Days of Supply`**
5. Drag **`E - Avg DOS Gap`**
6. Arrange 5 KPIs in one horizontal row
7. Drag **`F - Oversupply Queue`** below KPIs → full width, tall
8. Drag **`G - Excess by Category`** bottom left (half width)
9. Drag **`H - Critical by Region`** bottom right (half width)
10. *(Optional)* **`I - Excess by Driver`** as third row or tab swap

### Step 4 — Hide titles on KPI tiles (optional)
1. Click each KPI sheet on dashboard → dropdown **▼** → **Hide Title**

### Step 5 — Dashboard filters
1. Drag **`Priority Status`** → **Filter** → default **Critical** + **Watch**
2. Drag **`Category`** → **Filter**
3. Drag **`Region`** → **Filter**
4. Drag **`Primary Oversupply Driver`** → **Filter**
5. *(Optional)* **`Expiry Risk Flag`** → **Filter**
6. For each: dropdown → **Apply to Worksheets** → **All using this data source**

### Step 6 — Subtitle text box
1. **Dashboard** → **Objects** → **Text**
2. Place above KPI row:
   ```
   Inventory & Oversupply Queue · As of 2026-W01 · Trailing 4 weeks
   Action: reduce DOS toward target, pause replenishment on forecast-driven excess
   ```
3. Recommended dashboard title: **Inventory & Oversupply Queue**

### Step 7 — Format table on dashboard
1. Click **`F - Oversupply Queue`** → **Fit** → **Fit Width**
2. Give the table most vertical space

### Step 8 — Publish
1. **Server** → **Save to Tableau Public**
2. Suggested workbook name: **Inventory Oversupply Queue**
3. **Share** → copy embed URL
4. Add to `resume-site/src/data/resume.js` → `tableauProjects` (after publish)

---

## Sheet build order (recommended)

```
Shared calcs → A → B → C → D → E → F → G → H → (I, J) → Dashboard
```

Start with **Sheet A** exactly as written; duplicate for **B** and **E**. **Sheet F** is the longest build — do it after KPIs validate.

---

## After publish — resume site

Add to `resume.js` → `tableauProjects`:

```javascript
{
  id: 'inventory-oversupply-queue',
  embedTitle: 'Inventory Oversupply Queue',
  url: 'https://public.tableau.com/views/YOUR_WORKBOOK/Dashboard1',
  tags: [],
  embedWidth: 1600,
  embedHeight: 927,
},
```

Update `SUPPLY_CHAIN.md` and `PROJECT.md` dashboard status to **Done, on site** when embedded.

If you get stuck on a specific sheet, note the sheet letter and what you see on screen.
