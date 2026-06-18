"""
Generate granular SKU x DC x Week supply chain datasets for Tableau.

Primary grain: Week x SKU x DC (~125K rows)
Includes underperformer flags, inventory health, and MoM rollups.
"""

from __future__ import annotations

import csv
import random
from calendar import month_abbr
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RANDOM = random.Random(42)

TARGET_FILL_RATE = 0.97
TARGET_SERVICE_LEVEL = 0.96

CATEGORIES = {
    "Smartphones": {"asp": 780, "sku_count": 80, "prefix": "SPH", "brand": "Nova"},
    "Tablets": {"asp": 520, "sku_count": 70, "prefix": "TAB", "brand": "Nova"},
    "Laptops": {"asp": 1150, "sku_count": 80, "prefix": "LTP", "brand": "Apex"},
    "Wearables": {"asp": 310, "sku_count": 70, "prefix": "WBL", "brand": "Pulse"},
    "Accessories": {"asp": 45, "sku_count": 100, "prefix": "ACC", "brand": "Mix"},
}

DCS = [
    {"dc_id": "DC01", "dc_name": "Edison NJ", "region": "Northeast", "state": "NJ", "dc_type": "Primary", "capacity_tier": "Large"},
    {"dc_id": "DC02", "dc_name": "Boston MA", "region": "Northeast", "state": "MA", "dc_type": "Overflow", "capacity_tier": "Medium"},
    {"dc_id": "DC03", "dc_name": "Atlanta GA", "region": "Southeast", "state": "GA", "dc_type": "Primary", "capacity_tier": "Large"},
    {"dc_id": "DC04", "dc_name": "Orlando FL", "region": "Southeast", "state": "FL", "dc_type": "Overflow", "capacity_tier": "Medium"},
    {"dc_id": "DC05", "dc_name": "Chicago IL", "region": "Midwest", "state": "IL", "dc_type": "Primary", "capacity_tier": "Large"},
    {"dc_id": "DC06", "dc_name": "Columbus OH", "region": "Midwest", "state": "OH", "dc_type": "Overflow", "capacity_tier": "Medium"},
    {"dc_id": "DC07", "dc_name": "Dallas TX", "region": "Southwest", "state": "TX", "dc_type": "Primary", "capacity_tier": "Large"},
    {"dc_id": "DC08", "dc_name": "Phoenix AZ", "region": "Southwest", "state": "AZ", "dc_type": "Overflow", "capacity_tier": "Medium"},
    {"dc_id": "DC09", "dc_name": "Los Angeles CA", "region": "West", "state": "CA", "dc_type": "Primary", "capacity_tier": "Large"},
    {"dc_id": "DC10", "dc_name": "Seattle WA", "region": "West", "state": "WA", "dc_type": "Primary", "capacity_tier": "Medium"},
]

REGION_MULTIPLIER = {
    "Northeast": 1.08,
    "Southeast": 1.12,
    "Midwest": 0.96,
    "Southwest": 1.05,
    "West": 1.18,
}

# Persistent category / region performance tiers (>=5% spread when rolled up for dashboards).
CATEGORY_METRICS_BIAS = {
    "Laptops": {"fill": 0.032, "service": 0.030, "forecast": -0.034},
    "Smartphones": {"fill": 0.016, "service": 0.014, "forecast": -0.012},
    "Tablets": {"fill": 0.004, "service": 0.003, "forecast": 0.0},
    "Wearables": {"fill": -0.018, "service": -0.016, "forecast": 0.022},
    "Accessories": {"fill": -0.038, "service": -0.036, "forecast": 0.042},
}

REGION_METRICS_BIAS = {
    "West": {"fill": 0.036, "service": 0.034, "forecast": -0.036},
    "Southwest": {"fill": 0.014, "service": 0.012, "forecast": -0.010},
    "Northeast": {"fill": 0.004, "service": 0.003, "forecast": 0.004},
    "Southeast": {"fill": -0.016, "service": -0.014, "forecast": 0.018},
    "Midwest": {"fill": -0.038, "service": -0.036, "forecast": 0.038},
}

# 2023 COVID-style supply chain collapse — category-specific, recovery ramps 2024→2025.
COVID_2023_CATEGORY = {
    "Smartphones": {"fill": -0.72, "service": -0.70, "forecast": 0.92},
    "Laptops": {"fill": -0.68, "service": -0.65, "forecast": 0.78},
    "Tablets": {"fill": -0.54, "service": -0.50, "forecast": 0.58},
    "Wearables": {"fill": -0.40, "service": -0.36, "forecast": 0.42},
    "Accessories": {"fill": -0.16, "service": -0.12, "forecast": 0.22},
}


def covid_recovery_blend(year: int, month: int) -> float:
    """Return 1.0 when fully recovered, 0.0 at peak disruption."""
    if year >= 2025:
        return 1.0
    if year == 2024:
        return 0.18 + 0.72 * ((month - 1) / 11.0)
    if year == 2023:
        return min(0.10, max(0.0, (month - 8) * 0.025))
    return 1.0


# Month-level events applied to all weeks in that month.
EVENTS = {
    (2023, 1): {"label": "COVID Supply Shock", "fill_delta": -0.06, "service_delta": -0.05, "forecast_noise": 0.12},
    (2023, 2): {"label": "Factory Closures", "fill_delta": -0.08, "service_delta": -0.07, "forecast_noise": 0.14},
    (2023, 3): {"label": "Logistics Collapse", "fill_delta": -0.07, "service_delta": -0.06, "forecast_noise": 0.12},
    (2023, 4): {"label": "Component Shortage", "fill_delta": -0.05, "service_delta": -0.04, "forecast_noise": 0.10},
    (2023, 5): {"label": "Port Gridlock", "fill_delta": -0.04, "service_delta": -0.035, "forecast_noise": 0.09},
    (2023, 6): {"label": "Labor Shortage", "fill_delta": -0.03, "service_delta": -0.025, "forecast_noise": 0.08},
    (2024, 2): {"label": "Port Congestion", "fill_delta": -0.04, "service_delta": -0.03, "forecast_noise": 0.07},
    (2024, 3): {"label": "Port Congestion", "fill_delta": -0.03, "service_delta": -0.025, "forecast_noise": 0.05},
    (2024, 6): {"label": "Supplier Quality Hold", "fill_delta": -0.02, "service_delta": -0.018, "forecast_noise": 0.04},
    (2024, 11): {"label": "Holiday Surge", "fill_delta": -0.015, "service_delta": -0.012, "forecast_noise": 0.045},
    (2025, 2): {"label": "New Product Launch", "fill_delta": -0.018, "service_delta": -0.015, "forecast_noise": 0.08},
    (2025, 11): {"label": "Holiday Surge", "fill_delta": -0.012, "service_delta": -0.01, "forecast_noise": 0.04},
}

WEEKLY_SEASONALITY = {
    1: 0.92,
    2: 0.94,
    3: 0.96,
    4: 0.98,
    5: 1.0,
    6: 1.02,
    7: 1.04,
    8: 1.06,
    9: 1.08,
    10: 1.1,
    11: 1.22,
    12: 1.18,
}

PERFORMANCE_PROFILES = {
    "Strong": {"fill_bias": 0.012, "service_bias": 0.010, "demand_share": 1.15, "forecast_bias": 0.01},
    "Average": {"fill_bias": 0.0, "service_bias": 0.0, "demand_share": 1.0, "forecast_bias": 0.025},
    "At Risk": {"fill_bias": -0.025, "service_bias": -0.022, "demand_share": 0.92, "forecast_bias": 0.05},
    "Chronic": {"fill_bias": -0.055, "service_bias": -0.045, "demand_share": 0.85, "forecast_bias": 0.07},
}

PROFILE_MIX = ["Strong"] * 140 + ["Average"] * 200 + ["At Risk"] * 40 + ["Chronic"] * 20
INVENTORY_PROFILE_MIX = ["Balanced"] * 180 + ["Moderate Risk"] * 120 + ["High Oversupply Risk"] * 70 + ["Critical Oversupply"] * 30

VENDORS = [
    {"vendor_id": "V001", "vendor_name": "Nova Electronics Ltd", "fill_assumption_bias": 0.0},
    {"vendor_id": "V002", "vendor_name": "Apex Components Inc", "fill_assumption_bias": -0.03},
    {"vendor_id": "V003", "vendor_name": "Pulse Wearables Co", "fill_assumption_bias": -0.02},
    {"vendor_id": "V004", "vendor_name": "Global Accessory Partners", "fill_assumption_bias": -0.05},
    {"vendor_id": "V005", "vendor_name": "Pacific OEM Supply", "fill_assumption_bias": -0.04},
]

OVERSUPPLY_DRIVERS = [
    "MOQ",
    "Case Pack",
    "Lead Time",
    "Safety Stock",
    "Target DOS",
    "Reorder Point",
    "Forecast",
    "Order Frequency",
    "Supplier Fill Rate Assumption",
    "Shelf Life",
]


@dataclass(frozen=True)
class SkuCatalog:
    sku_id: str
    sku_name: str
    category: str
    brand: str
    asp: float
    lifecycle: str
    launch_date: date
    performance_profile: str
    planning_family: str
    upc: str
    vendor_id: str
    vendor_name: str
    product_tier: str
    inventory_planning_profile: str
    primary_oversupply_driver: str
    moq: int
    case_pack: int
    lead_time_days: int
    safety_stock_days: float
    target_dos_days: float
    reorder_point_days: float
    order_frequency_days: int
    supplier_fill_rate_assumption: float
    shelf_life_days: int
    demand_variability_cv: float


@dataclass(frozen=True)
class Week:
    week_start: date
    year: int
    iso_week: int
    month: int
    quarter: str
    year_week: str
    year_week_sort: int
    year_month: str
    year_month_sort: int


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def quarter_for_month(month: int) -> str:
    if month <= 3:
        return "Q1"
    if month <= 6:
        return "Q2"
    if month <= 9:
        return "Q3"
    return "Q4"


def write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def build_weeks(start: date, end: date) -> list[Week]:
    rows: list[Week] = []
    current = start
    while current <= end:
        iso = current.isocalendar()
        year, iso_week, _ = iso[0], iso[1], iso[2]
        month = current.month
        rows.append(
            Week(
                week_start=current,
                year=year,
                iso_week=iso_week,
                month=month,
                quarter=quarter_for_month(month),
                year_week=f"{year}-W{iso_week:02d}",
                year_week_sort=year * 100 + iso_week,
                year_month=f"{month_abbr[month]} {current.year}",
                year_month_sort=current.year * 100 + month,
            )
        )
        current += timedelta(days=7)
    return rows


def inventory_profile_params(profile: str, category: str, lifecycle: str) -> dict:
    """Planning parameter ranges by inventory risk profile."""
    base = {
        "Balanced": {
            "moq_mult": (0.8, 1.4),
            "case_pack": (6, 12),
            "lead_time": (14, 28),
            "safety_stock_days": (7, 14),
            "target_dos": (28, 35),
            "reorder_point_buffer": (0, 5),
            "order_frequency": (7, 14),
            "fill_assumption": (0.94, 0.98),
            "shelf_life": (365, 730),
            "demand_cv": (0.08, 0.18),
            "forecast_inflation": (0.01, 0.04),
        },
        "Moderate Risk": {
            "moq_mult": (1.5, 2.5),
            "case_pack": (12, 24),
            "lead_time": (28, 45),
            "safety_stock_days": (14, 24),
            "target_dos": (35, 49),
            "reorder_point_buffer": (4, 10),
            "order_frequency": (14, 21),
            "fill_assumption": (0.88, 0.94),
            "shelf_life": (180, 365),
            "demand_cv": (0.15, 0.28),
            "forecast_inflation": (0.04, 0.08),
        },
        "High Oversupply Risk": {
            "moq_mult": (2.5, 4.5),
            "case_pack": (24, 48),
            "lead_time": (45, 75),
            "safety_stock_days": (21, 35),
            "target_dos": (49, 70),
            "reorder_point_buffer": (8, 18),
            "order_frequency": (21, 35),
            "fill_assumption": (0.82, 0.90),
            "shelf_life": (90, 180),
            "demand_cv": (0.22, 0.38),
            "forecast_inflation": (0.08, 0.14),
        },
        "Critical Oversupply": {
            "moq_mult": (4.0, 7.0),
            "case_pack": (48, 96),
            "lead_time": (60, 95),
            "safety_stock_days": (30, 45),
            "target_dos": (63, 90),
            "reorder_point_buffer": (14, 28),
            "order_frequency": (28, 45),
            "fill_assumption": (0.75, 0.85),
            "shelf_life": (60, 120),
            "demand_cv": (0.30, 0.45),
            "forecast_inflation": (0.12, 0.20),
        },
    }[profile]

    if lifecycle == "End of Life":
        base["target_dos"] = (base["target_dos"][0] + 10, base["target_dos"][1] + 20)
        base["forecast_inflation"] = (base["forecast_inflation"][0] + 0.05, base["forecast_inflation"][1] + 0.10)
    if category == "Accessories":
        base["shelf_life"] = (max(45, base["shelf_life"][0] // 2), base["shelf_life"][1] // 2)
    return base


def pick_primary_oversupply_driver(
    moq_ratio: float,
    case_pack_ratio: float,
    lead_time_days: int,
    safety_stock_days: float,
    target_dos_days: float,
    reorder_point_days: float,
    forecast_inflation: float,
    order_frequency_days: int,
    fill_assumption: float,
    shelf_life_days: int,
    days_of_supply: float,
) -> str:
    scores = {
        "MOQ": moq_ratio,
        "Case Pack": case_pack_ratio,
        "Lead Time": lead_time_days / 30.0,
        "Safety Stock": safety_stock_days / 14.0,
        "Target DOS": target_dos_days / 21.0,
        "Reorder Point": reorder_point_days / 21.0,
        "Forecast": forecast_inflation * 8.0,
        "Order Frequency": order_frequency_days / 14.0,
        "Supplier Fill Rate Assumption": max(0, (0.95 - fill_assumption) * 10.0),
        "Shelf Life": max(0, (days_of_supply / max(shelf_life_days, 1)) * 5.0),
    }
    return max(scores, key=scores.get)


def build_skus() -> list[SkuCatalog]:
    skus: list[SkuCatalog] = []
    profile_pool = PROFILE_MIX.copy()
    inventory_pool = INVENTORY_PROFILE_MIX.copy()
    RANDOM.shuffle(profile_pool)
    RANDOM.shuffle(inventory_pool)
    profile_index = 0
    inventory_index = 0

    category_base_units = {
        "Smartphones": 420,
        "Tablets": 210,
        "Laptops": 175,
        "Wearables": 285,
        "Accessories": 980,
    }

    for category, meta in CATEGORIES.items():
        brand = meta["brand"] if category != "Accessories" else "Nova"
        for idx in range(1, meta["sku_count"] + 1):
            sku_num = idx
            sku_id = f"{meta['prefix']}-{sku_num:04d}"
            variant = ["128GB", "256GB", "512GB", "1TB", "Standard", "Pro", "Mini", "Plus"][idx % 8]
            sku_name = f"{brand} {category[:-1]} {variant} {sku_num:02d}".replace("ie ", "y ")
            asp_multiplier = 0.75 + (idx % 6) * 0.08
            asp = round(meta["asp"] * asp_multiplier, 2)
            lifecycle = "Active"
            launch_year = 2022 + (idx % 3)
            launch_month = ((idx * 2) % 12) + 1
            launch_date = date(launch_year, launch_month, 1)
            if launch_date > date(2025, 6, 1):
                lifecycle = "New Launch"
            elif idx % 11 == 0:
                lifecycle = "End of Life"

            profile = profile_pool[profile_index % len(profile_pool)]
            inventory_profile = inventory_pool[inventory_index % len(inventory_pool)]
            profile_index += 1
            inventory_index += 1
            family = "Attach" if category == "Accessories" else "Core Devices"
            product_tier = ["A", "A", "B", "B", "C", "C", "D"][idx % 7]
            vendor = VENDORS[idx % len(VENDORS)]
            upc = f"019{abs(hash(sku_id)) % 10_000_000_000:010d}"

            params = inventory_profile_params(inventory_profile, category, lifecycle)
            weekly_demand = category_base_units[category]
            moq = max(24, round(weekly_demand * RANDOM.uniform(*params["moq_mult"])))
            case_pack = RANDOM.choice([6, 12, 24, 48]) if params["case_pack"][1] <= 24 else RANDOM.choice([24, 48, 96])
            case_pack = max(6, min(case_pack, moq))
            lead_time_days = RANDOM.randint(int(params["lead_time"][0]), int(params["lead_time"][1]))
            safety_stock_days = round(RANDOM.uniform(*params["safety_stock_days"]), 1)
            target_dos_days = round(RANDOM.uniform(*params["target_dos"]), 1)
            reorder_point_days = round(lead_time_days + safety_stock_days + RANDOM.uniform(*params["reorder_point_buffer"]), 1)
            order_frequency_days = RANDOM.randint(int(params["order_frequency"][0]), int(params["order_frequency"][1]))
            fill_assumption = round(
                clamp(
                    RANDOM.uniform(*params["fill_assumption"]) + vendor["fill_assumption_bias"],
                    0.72,
                    0.99,
                ),
                3,
            )
            shelf_life_days = RANDOM.randint(int(params["shelf_life"][0]), int(params["shelf_life"][1]))
            demand_cv = round(RANDOM.uniform(*params["demand_cv"]), 3)
            forecast_inflation = round(RANDOM.uniform(*params["forecast_inflation"]), 3)

            daily_demand = weekly_demand / 7.0
            moq_ratio = moq / max(weekly_demand, 1)
            case_pack_ratio = case_pack / max(weekly_demand * 0.5, 1)
            primary_driver = pick_primary_oversupply_driver(
                moq_ratio,
                case_pack_ratio,
                lead_time_days,
                safety_stock_days,
                target_dos_days,
                reorder_point_days,
                forecast_inflation,
                order_frequency_days,
                fill_assumption,
                shelf_life_days,
                target_dos_days,
            )

            skus.append(
                SkuCatalog(
                    sku_id=sku_id,
                    sku_name=sku_name,
                    category=category,
                    brand=brand if category != "Accessories" else ["Nova", "Apex", "Pulse"][idx % 3],
                    asp=asp,
                    lifecycle=lifecycle,
                    launch_date=launch_date,
                    performance_profile=profile,
                    planning_family=family,
                    upc=upc,
                    vendor_id=vendor["vendor_id"],
                    vendor_name=vendor["vendor_name"],
                    product_tier=product_tier,
                    inventory_planning_profile=inventory_profile,
                    primary_oversupply_driver=primary_driver,
                    moq=moq,
                    case_pack=case_pack,
                    lead_time_days=lead_time_days,
                    safety_stock_days=safety_stock_days,
                    target_dos_days=target_dos_days,
                    reorder_point_days=reorder_point_days,
                    order_frequency_days=order_frequency_days,
                    supplier_fill_rate_assumption=fill_assumption,
                    shelf_life_days=shelf_life_days,
                    demand_variability_cv=demand_cv,
                )
            )
    return skus


def build_dim_sku(skus: list[SkuCatalog]) -> list[dict]:
    return [
        {
            "SKU ID": sku.sku_id,
            "SKU Name": sku.sku_name,
            "Category": sku.category,
            "Brand": sku.brand,
            "ASP": sku.asp,
            "UPC": sku.upc,
            "Vendor ID": sku.vendor_id,
            "Vendor Name": sku.vendor_name,
            "Product Tier": sku.product_tier,
            "Lifecycle Status": sku.lifecycle,
            "Launch Date": sku.launch_date.isoformat(),
            "Performance Profile": sku.performance_profile,
            "Inventory Planning Profile": sku.inventory_planning_profile,
            "Planning Family": sku.planning_family,
        }
        for sku in skus
    ]


def build_dim_sku_planning(skus: list[SkuCatalog]) -> list[dict]:
    rows: list[dict] = []
    for sku in skus:
        weekly_demand_proxy = {
            "Smartphones": 420,
            "Tablets": 210,
            "Laptops": 175,
            "Wearables": 285,
            "Accessories": 980,
        }[sku.category]
        moq_to_demand_ratio = round(sku.moq / weekly_demand_proxy, 2)
        dc_moq = max(sku.case_pack, round(sku.moq / len(DCS)))
        rows.append(
            {
                "SKU ID": sku.sku_id,
                "SKU Name": sku.sku_name,
                "Category": sku.category,
                "Vendor ID": sku.vendor_id,
                "Vendor Name": sku.vendor_name,
                "Product Tier": sku.product_tier,
                "Inventory Planning Profile": sku.inventory_planning_profile,
                "Primary Oversupply Driver": sku.primary_oversupply_driver,
                "MOQ": sku.moq,
                "DC Allocated MOQ": dc_moq,
                "Case Pack": sku.case_pack,
                "Lead Time Days": sku.lead_time_days,
                "Safety Stock Days": sku.safety_stock_days,
                "Target DOS Days": sku.target_dos_days,
                "Reorder Point Days": sku.reorder_point_days,
                "Order Frequency Days": sku.order_frequency_days,
                "Supplier Fill Rate Assumption": sku.supplier_fill_rate_assumption,
                "Shelf Life Days": sku.shelf_life_days,
                "Demand Variability CV": sku.demand_variability_cv,
                "MOQ To Weekly Demand Ratio": moq_to_demand_ratio,
                "MOQ Exceeds Demand": "Y" if moq_to_demand_ratio > 1.0 else "N",
                "Case Pack Exceeds Half Week Demand": "Y" if sku.case_pack > weekly_demand_proxy * 0.5 else "N",
                "Long Lead Time Flag": "Y" if sku.lead_time_days >= 45 else "N",
                "High Safety Stock Flag": "Y" if sku.safety_stock_days >= 21 else "N",
                "High Target DOS Flag": "Y" if sku.target_dos_days >= 49 else "N",
                "Early Reorder Flag": "Y" if sku.reorder_point_days > sku.lead_time_days + sku.safety_stock_days + 5 else "N",
                "Infrequent Order Flag": "Y" if sku.order_frequency_days >= 21 else "N",
                "Low Supplier Fill Assumption Flag": "Y" if sku.supplier_fill_rate_assumption < 0.90 else "N",
                "Short Shelf Life Flag": "Y" if sku.shelf_life_days <= 120 else "N",
            }
        )
    return rows


def build_dim_dc() -> list[dict]:
    return [
        {
            "DC ID": dc["dc_id"],
            "DC Name": dc["dc_name"],
            "Region": dc["region"],
            "State": dc["state"],
            "DC Type": dc["dc_type"],
            "Capacity Tier": dc["capacity_tier"],
        }
        for dc in DCS
    ]


def build_dim_date_weekly(weeks: list[Week]) -> list[dict]:
    return [
        {
            "Week Start Date": week.week_start.isoformat(),
            "Year": week.year,
            "ISO Week": week.iso_week,
            "Year Week": week.year_week,
            "Year Week Sort": week.year_week_sort,
            "Month": week.month,
            "Month Name": month_abbr[week.month],
            "Quarter": week.quarter,
            "Year Month": week.year_month,
            "Year Month Sort": week.year_month_sort,
        }
        for week in weeks
    ]


def build_dim_date_monthly(weeks: list[Week]) -> list[dict]:
    seen: set[int] = set()
    rows: list[dict] = []
    for week in weeks:
        if week.year_month_sort in seen:
            continue
        seen.add(week.year_month_sort)
        rows.append(
            {
                "Date Key": f"{week.year}-{week.month:02d}-01",
                "Year": week.year,
                "Month": week.month,
                "Month Name": month_abbr[week.month],
                "Quarter": week.quarter,
                "Year Month": week.year_month,
                "Year Month Sort": week.year_month_sort,
            }
        )
    return sorted(rows, key=lambda row: row["Year Month Sort"])


def build_chronic_dc_pairs(skus: list[SkuCatalog]) -> set[tuple[str, str]]:
    """Specific SKU-DC combinations with persistent service issues."""
    chronic_skus = [sku.sku_id for sku in skus if sku.performance_profile in {"At Risk", "Chronic"}]
    pairs: set[tuple[str, str]] = set()
    for sku_id in chronic_skus:
        dc = RANDOM.choice(DCS)
        pairs.add((sku_id, dc["dc_id"]))
        if RANDOM.random() > 0.5:
            pairs.add((sku_id, RANDOM.choice(DCS)["dc_id"]))
    return pairs


def sku_weekly_base_units(sku: SkuCatalog, week: Week) -> int:
    category_base = {
        "Smartphones": 420,
        "Tablets": 210,
        "Laptops": 175,
        "Wearables": 285,
        "Accessories": 980,
    }[sku.category]
    seasonal = WEEKLY_SEASONALITY[week.month]
    growth = 1.0 + (week.year - 2023) * 0.09
    profile = PERFORMANCE_PROFILES[sku.performance_profile]
    lifecycle_factor = 0.55 if sku.lifecycle == "End of Life" else (1.25 if sku.lifecycle == "New Launch" else 1.0)
    noise = RANDOM.uniform(-0.08, 0.08)
    units = category_base * seasonal * growth * profile["demand_share"] * lifecycle_factor * (1 + noise)
    return max(8, round(units))


def compute_inventory_position(
    sku: SkuCatalog,
    actual_units: int,
    forecast_units: int,
    week_index: int,
    fill_rate: float,
) -> dict:
    """Express inventory as target cover plus parameter-driven overload (correlated to root causes)."""
    daily_demand = max(actual_units / 7.0, 1.0)
    weekly_demand = actual_units
    dc_moq = max(sku.case_pack, round(sku.moq / len(DCS)))
    moq_ratio = dc_moq / max(weekly_demand, 1)

    lead_time_demand = daily_demand * sku.lead_time_days
    safety_stock_units = daily_demand * sku.safety_stock_days * (1 + sku.demand_variability_cv * 0.5)
    reorder_point_units = daily_demand * sku.reorder_point_days
    target_inventory_units = daily_demand * sku.target_dos_days

    raw_replenishment = lead_time_demand + safety_stock_units
    case_rounded = max(sku.case_pack, ((raw_replenishment + sku.case_pack - 1) // sku.case_pack) * sku.case_pack)
    planned_order_qty = max(dc_moq, case_rounded)
    moq_excess_units = max(0, planned_order_qty - raw_replenishment)
    supplier_buffer_units = round(planned_order_qty * max(0, (1 / sku.supplier_fill_rate_assumption) - 1) * 0.5)
    forecast_inflation_units = max(0, round((forecast_units - actual_units) * 0.2))

    overload_pct = 0.0
    overload_pct += max(0, moq_ratio - 1.0) * 0.06
    overload_pct += max(0, sku.case_pack / max(weekly_demand, 1)) * 0.04
    overload_pct += max(0, sku.lead_time_days - 21) / 180.0
    overload_pct += max(0, sku.safety_stock_days - 10) / 70.0
    overload_pct += max(0, sku.reorder_point_days - sku.lead_time_days - sku.safety_stock_days) / 60.0
    overload_pct += max(0, (forecast_units - actual_units) / max(actual_units, 1)) * 0.30
    overload_pct += max(0, sku.order_frequency_days - 10) / 120.0
    overload_pct += max(0, (0.95 - sku.supplier_fill_rate_assumption) * 0.35)

    profile_add = {
        "Balanced": 0.0,
        "Moderate Risk": 0.08,
        "High Oversupply Risk": 0.18,
        "Critical Oversupply": 0.32,
    }[sku.inventory_planning_profile]
    overload_pct += profile_add

    if sku.lifecycle == "End of Life":
        overload_pct += 0.14

    cycle_weeks = max(1, sku.order_frequency_days // 7)
    cycle_position = (week_index % cycle_weeks) / cycle_weeks
    if cycle_position < 0.2:
        overload_pct += 0.04
    else:
        overload_pct -= cycle_position * 0.02

    if fill_rate < 0.94:
        overload_pct -= (0.94 - fill_rate) * 0.8

    overload_pct = clamp(overload_pct * RANDOM.uniform(0.94, 1.06), -0.08, 0.75)

    on_hand_units = max(round(target_inventory_units * (1 + overload_pct)), round(daily_demand * 5))
    days_of_supply = on_hand_units / daily_demand
    in_transit_units = round(planned_order_qty * (0.18 if cycle_position < 0.2 else 0.07))
    safety_stock = round(safety_stock_units)
    weeks_of_supply = days_of_supply / 7.0
    dos_gap = days_of_supply - sku.target_dos_days
    excess_units = max(0, round(on_hand_units - target_inventory_units))
    excess_value = round(excess_units * sku.asp, 2)
    forecast_bias_pct = (forecast_units - actual_units) / max(actual_units, 1)

    oversupply_flag = "Y" if overload_pct >= 0.20 else "N"
    expiry_risk_flag = "Y" if days_of_supply > sku.shelf_life_days * 0.45 else "N"

    if fill_rate < 0.94 and overload_pct < 0.0:
        inventory_status = "Stockout Risk"
    elif oversupply_flag == "Y":
        inventory_status = "Oversupply"
    else:
        inventory_status = "Balanced"

    return {
        "Planned Order Qty": planned_order_qty,
        "Reorder Point Units": round(reorder_point_units),
        "MOQ Excess Units": round(moq_excess_units),
        "Supplier Buffer Units": supplier_buffer_units,
        "Forecast Inflation Units": forecast_inflation_units,
        "On Hand Units": on_hand_units,
        "In Transit Units": in_transit_units,
        "Safety Stock": safety_stock,
        "Days of Supply": round(days_of_supply, 1),
        "Weeks of Supply": round(weeks_of_supply, 2),
        "Target Days of Supply": sku.target_dos_days,
        "DOS Gap": round(dos_gap, 1),
        "Excess Units": excess_units,
        "Excess Value": excess_value,
        "Forecast Bias Pct": round(forecast_bias_pct, 4),
        "MOQ To Demand Ratio": round(moq_ratio, 2),
        "Oversupply Flag": oversupply_flag,
        "Expiry Risk Flag": expiry_risk_flag,
        "Inventory Status": inventory_status,
        "Primary Oversupply Driver": sku.primary_oversupply_driver,
    }


def build_weekly_facts(skus: list[SkuCatalog], weeks: list[Week]) -> list[dict]:
    chronic_pairs = build_chronic_dc_pairs(skus)
    rows: list[dict] = []

    for week_index, week in enumerate(weeks):
        event = EVENTS.get((week.year, week.month), {})
        event_label = event.get("label", "")
        fill_delta = event.get("fill_delta", 0.0)
        service_delta = event.get("service_delta", 0.0)
        forecast_noise = event.get("forecast_noise", 0.0)

        for sku in skus:
            profile = PERFORMANCE_PROFILES[sku.performance_profile]
            for dc in DCS:
                region_factor = REGION_MULTIPLIER[dc["region"]] / 5.5
                dc_factor = 1.12 if dc["dc_type"] == "Primary" else 0.88
                base_units = max(5, round(sku_weekly_base_units(sku, week) * region_factor * dc_factor))

                forecast_bias = profile["forecast_bias"] + forecast_noise + RANDOM.uniform(-0.03, 0.03)
                if sku.inventory_planning_profile in {"High Oversupply Risk", "Critical Oversupply"}:
                    forecast_bias += 0.04
                if sku.lifecycle == "End of Life":
                    forecast_bias += 0.06

                cat_bias = CATEGORY_METRICS_BIAS[sku.category]
                reg_bias = REGION_METRICS_BIAS[dc["region"]]
                forecast_bias += cat_bias["forecast"] + reg_bias["forecast"]
                actual_units = base_units

                recovery = covid_recovery_blend(week.year, week.month)
                covid_strength = 1.0 - recovery
                covid = COVID_2023_CATEGORY[sku.category] if covid_strength > 0 else None

                if covid:
                    forecast_bias += covid["forecast"] * covid_strength * RANDOM.uniform(0.85, 1.15)
                forecast_units = max(5, round(base_units * (1 + forecast_bias)))

                fill_bias = profile["fill_bias"] + cat_bias["fill"] + reg_bias["fill"]
                service_bias = profile["service_bias"] + cat_bias["service"] + reg_bias["service"]
                if (sku.sku_id, dc["dc_id"]) in chronic_pairs:
                    fill_bias -= 0.035
                    service_bias -= 0.03
                if dc["dc_type"] == "Overflow":
                    fill_bias -= 0.008
                    service_bias -= 0.006

                fill_floor = 0.08 if week.year == 2023 else (0.72 if week.year == 2024 else 0.82)
                service_floor = 0.06 if week.year == 2023 else (0.70 if week.year == 2024 else 0.80)
                fill_rate = clamp(0.985 + fill_bias + fill_delta + RANDOM.uniform(-0.015, 0.01), fill_floor, 0.998)
                service_level = clamp(0.982 + service_bias + service_delta + RANDOM.uniform(-0.015, 0.01), service_floor, 0.998)

                if covid:
                    fill_rate = clamp(
                        fill_rate + covid["fill"] * covid_strength + RANDOM.uniform(-0.05, 0.02) * covid_strength,
                        fill_floor,
                        0.998,
                    )
                    service_level = clamp(
                        service_level + covid["service"] * covid_strength + RANDOM.uniform(-0.05, 0.02) * covid_strength,
                        service_floor,
                        0.998,
                    )

                ordered_units = max(actual_units, round(actual_units * RANDOM.uniform(1.0, 1.03)))
                shipped_units = max(0, round(ordered_units * fill_rate))
                backorder_units = max(0, ordered_units - shipped_units)
                total_orders = max(shipped_units, round(shipped_units / service_level)) if service_level else shipped_units
                on_time_shipments = max(0, round(total_orders * service_level))
                cancelled_units = max(0, round(backorder_units * RANDOM.uniform(0.05, 0.18)))

                asp = sku.asp * (1 + (week.year - 2023) * 0.015)
                revenue = round(shipped_units * asp, 2)
                lost_sales = round(backorder_units * asp, 2)

                abs_error = abs(forecast_units - actual_units)
                wape = abs_error / actual_units if actual_units else 0.0
                forecast_accuracy = 1 - wape

                fill_gap = fill_rate - TARGET_FILL_RATE
                service_gap = service_level - TARGET_SERVICE_LEVEL
                below_fill = "Y" if fill_rate < TARGET_FILL_RATE else "N"
                below_service = "Y" if service_level < TARGET_SERVICE_LEVEL else "N"
                underperforming = "Y" if (below_fill == "Y" and below_service == "Y") or fill_rate < 0.93 or service_level < 0.93 else "N"

                inventory = compute_inventory_position(sku, actual_units, forecast_units, week_index, fill_rate)
                stockout_risk = clamp((1 - fill_rate) + (1 - service_level) * 0.5 + max(0, -inventory["DOS Gap"] / 30) * 0.05 + RANDOM.uniform(0, 0.01), 0.002, 0.15)
                days_late_avg = round(RANDOM.uniform(0.1, 2.5) * max(0, TARGET_SERVICE_LEVEL - service_level) * 20, 2)

                rows.append(
                    {
                        "Week Start Date": week.week_start.isoformat(),
                        "Year": week.year,
                        "ISO Week": week.iso_week,
                        "Year Week": week.year_week,
                        "Year Week Sort": week.year_week_sort,
                        "Month": week.month,
                        "Month Name": month_abbr[week.month],
                        "Quarter": week.quarter,
                        "Year Month": week.year_month,
                        "Year Month Sort": week.year_month_sort,
                        "SKU ID": sku.sku_id,
                        "SKU Name": sku.sku_name,
                        "UPC": sku.upc,
                        "Category": sku.category,
                        "Brand": sku.brand,
                        "Vendor ID": sku.vendor_id,
                        "Vendor Name": sku.vendor_name,
                        "Product Tier": sku.product_tier,
                        "Lifecycle Status": sku.lifecycle,
                        "Performance Profile": sku.performance_profile,
                        "Inventory Planning Profile": sku.inventory_planning_profile,
                        "Primary Oversupply Driver": inventory["Primary Oversupply Driver"],
                        "MOQ": sku.moq,
                        "Case Pack": sku.case_pack,
                        "Lead Time Days": sku.lead_time_days,
                        "Safety Stock Days": sku.safety_stock_days,
                        "Target DOS Days": sku.target_dos_days,
                        "Reorder Point Days": sku.reorder_point_days,
                        "Order Frequency Days": sku.order_frequency_days,
                        "Supplier Fill Rate Assumption": sku.supplier_fill_rate_assumption,
                        "Shelf Life Days": sku.shelf_life_days,
                        "Demand Variability CV": sku.demand_variability_cv,
                        "DC ID": dc["dc_id"],
                        "DC Name": dc["dc_name"],
                        "Region": dc["region"],
                        "State": dc["state"],
                        "DC Type": dc["dc_type"],
                        "Forecast Units": forecast_units,
                        "Actual Units": actual_units,
                        "Ordered Units": ordered_units,
                        "Shipped Units": shipped_units,
                        "Backorder Units": backorder_units,
                        "Cancelled Units": cancelled_units,
                        "Total Orders": total_orders,
                        "On Time Shipments": on_time_shipments,
                        "Planned Order Qty": inventory["Planned Order Qty"],
                        "Reorder Point Units": inventory["Reorder Point Units"],
                        "MOQ Excess Units": inventory["MOQ Excess Units"],
                        "Supplier Buffer Units": inventory["Supplier Buffer Units"],
                        "Forecast Inflation Units": inventory["Forecast Inflation Units"],
                        "Revenue": revenue,
                        "Lost Sales": lost_sales,
                        "Fill Rate": round(fill_rate, 4),
                        "Service Level": round(service_level, 4),
                        "Forecast Accuracy": round(forecast_accuracy, 4),
                        "WAPE": round(wape, 4),
                        "Forecast Bias Pct": inventory["Forecast Bias Pct"],
                        "Target Fill Rate": TARGET_FILL_RATE,
                        "Target Service Level": TARGET_SERVICE_LEVEL,
                        "Fill Rate Gap": round(fill_gap, 4),
                        "Service Level Gap": round(service_gap, 4),
                        "Below Target Fill Rate": below_fill,
                        "Below Target Service Level": below_service,
                        "Underperforming Flag": underperforming,
                        "On Hand Units": inventory["On Hand Units"],
                        "In Transit Units": inventory["In Transit Units"],
                        "Safety Stock": inventory["Safety Stock"],
                        "Days of Supply": inventory["Days of Supply"],
                        "Weeks of Supply": inventory["Weeks of Supply"],
                        "Target Days of Supply": inventory["Target Days of Supply"],
                        "DOS Gap": inventory["DOS Gap"],
                        "Excess Units": inventory["Excess Units"],
                        "Excess Value": inventory["Excess Value"],
                        "MOQ To Demand Ratio": inventory["MOQ To Demand Ratio"],
                        "Oversupply Flag": inventory["Oversupply Flag"],
                        "Expiry Risk Flag": inventory["Expiry Risk Flag"],
                        "Inventory Status": inventory["Inventory Status"],
                        "Stockout Risk": round(stockout_risk, 4),
                        "Days Late Avg": days_late_avg,
                        "Event Label": event_label,
                    }
                )
    return rows


def aggregate_monthly(weekly_rows: list[dict]) -> list[dict]:
    buckets: dict[tuple, dict] = {}

    for row in weekly_rows:
        key = (row["Year Month Sort"], row["SKU ID"], row["DC ID"])
        if key not in buckets:
            buckets[key] = {
                "Date Key": f"{row['Year']}-{row['Month']:02d}-01",
                "Year": row["Year"],
                "Month": row["Month"],
                "Month Name": row["Month Name"],
                "Quarter": row["Quarter"],
                "Year Month": row["Year Month"],
                "Year Month Sort": row["Year Month Sort"],
                "SKU ID": row["SKU ID"],
                "SKU Name": row["SKU Name"],
                "Category": row["Category"],
                "Brand": row["Brand"],
                "Lifecycle Status": row["Lifecycle Status"],
                "Performance Profile": row["Performance Profile"],
                "DC ID": row["DC ID"],
                "DC Name": row["DC Name"],
                "Region": row["Region"],
                "State": row["State"],
                "DC Type": row["DC Type"],
                "Forecast Units": 0,
                "Actual Units": 0,
                "Ordered Units": 0,
                "Shipped Units": 0,
                "Backorder Units": 0,
                "Cancelled Units": 0,
                "Total Orders": 0,
                "On Time Shipments": 0,
                "Revenue": 0.0,
                "Lost Sales": 0.0,
                "Fill Rate Total": 0.0,
                "Service Level Total": 0.0,
                "Forecast Accuracy Total": 0.0,
                "WAPE Total": 0.0,
                "Week Count": 0,
                "Underperforming Weeks": 0,
                "On Hand Units Total": 0,
                "Excess Units Total": 0,
                "Excess Value Total": 0.0,
                "DOS Gap Total": 0.0,
                "Oversupply Weeks": 0,
                "Stockout Risk Total": 0.0,
                "Primary Oversupply Driver": row["Primary Oversupply Driver"],
                "Inventory Planning Profile": row["Inventory Planning Profile"],
                "Event Labels": set(),
            }

        bucket = buckets[key]
        bucket["Forecast Units"] += row["Forecast Units"]
        bucket["Actual Units"] += row["Actual Units"]
        bucket["Ordered Units"] += row["Ordered Units"]
        bucket["Shipped Units"] += row["Shipped Units"]
        bucket["Backorder Units"] += row["Backorder Units"]
        bucket["Cancelled Units"] += row["Cancelled Units"]
        bucket["Total Orders"] += row["Total Orders"]
        bucket["On Time Shipments"] += row["On Time Shipments"]
        bucket["Revenue"] += row["Revenue"]
        bucket["Lost Sales"] += row["Lost Sales"]
        bucket["Fill Rate Total"] += row["Fill Rate"]
        bucket["Service Level Total"] += row["Service Level"]
        bucket["Forecast Accuracy Total"] += row["Forecast Accuracy"]
        bucket["WAPE Total"] += row["WAPE"]
        bucket["Week Count"] += 1
        bucket["Underperforming Weeks"] += 1 if row["Underperforming Flag"] == "Y" else 0
        bucket["On Hand Units Total"] += row["On Hand Units"]
        bucket["Excess Units Total"] += row["Excess Units"]
        bucket["Excess Value Total"] += row["Excess Value"]
        bucket["DOS Gap Total"] += row["DOS Gap"]
        bucket["Oversupply Weeks"] += 1 if row["Oversupply Flag"] == "Y" else 0
        bucket["Stockout Risk Total"] += row["Stockout Risk"]
        if row["Event Label"]:
            bucket["Event Labels"].add(row["Event Label"])

    rows: list[dict] = []
    for bucket in buckets.values():
        week_count = bucket["Week Count"]
        avg_fill = bucket["Fill Rate Total"] / week_count
        avg_service = bucket["Service Level Total"] / week_count
        below_fill = "Y" if avg_fill < TARGET_FILL_RATE else "N"
        below_service = "Y" if avg_service < TARGET_SERVICE_LEVEL else "N"
        underperforming = "Y" if bucket["Underperforming Weeks"] >= max(2, week_count // 2) else "N"
        oversupply = "Y" if bucket["Oversupply Weeks"] >= max(2, week_count // 2) else "N"
        avg_dos_gap = bucket["DOS Gap Total"] / week_count

        rows.append(
            {
                "Date Key": bucket["Date Key"],
                "Year": bucket["Year"],
                "Month": bucket["Month"],
                "Month Name": bucket["Month Name"],
                "Quarter": bucket["Quarter"],
                "Year Month": bucket["Year Month"],
                "Year Month Sort": bucket["Year Month Sort"],
                "SKU ID": bucket["SKU ID"],
                "SKU Name": bucket["SKU Name"],
                "Category": bucket["Category"],
                "Brand": bucket["Brand"],
                "Lifecycle Status": bucket["Lifecycle Status"],
                "Performance Profile": bucket["Performance Profile"],
                "Inventory Planning Profile": bucket["Inventory Planning Profile"],
                "Primary Oversupply Driver": bucket["Primary Oversupply Driver"],
                "DC ID": bucket["DC ID"],
                "DC Name": bucket["DC Name"],
                "Region": bucket["Region"],
                "State": bucket["State"],
                "DC Type": bucket["DC Type"],
                "Forecast Units": bucket["Forecast Units"],
                "Actual Units": bucket["Actual Units"],
                "Ordered Units": bucket["Ordered Units"],
                "Shipped Units": bucket["Shipped Units"],
                "Backorder Units": bucket["Backorder Units"],
                "Cancelled Units": bucket["Cancelled Units"],
                "Total Orders": bucket["Total Orders"],
                "On Time Shipments": bucket["On Time Shipments"],
                "Revenue": round(bucket["Revenue"], 2),
                "Lost Sales": round(bucket["Lost Sales"], 2),
                "Fill Rate": round(avg_fill, 4),
                "Service Level": round(avg_service, 4),
                "Forecast Accuracy": round(bucket["Forecast Accuracy Total"] / week_count, 4),
                "WAPE": round(bucket["WAPE Total"] / week_count, 4),
                "Target Fill Rate": TARGET_FILL_RATE,
                "Target Service Level": TARGET_SERVICE_LEVEL,
                "Fill Rate Gap": round(avg_fill - TARGET_FILL_RATE, 4),
                "Service Level Gap": round(avg_service - TARGET_SERVICE_LEVEL, 4),
                "Below Target Fill Rate": below_fill,
                "Below Target Service Level": below_service,
                "Underperforming Flag": underperforming,
                "Underperforming Weeks": bucket["Underperforming Weeks"],
                "Oversupply Flag": oversupply,
                "Oversupply Weeks": bucket["Oversupply Weeks"],
                "Weeks in Month": week_count,
                "On Hand Units": round(bucket["On Hand Units Total"] / week_count),
                "Excess Units": round(bucket["Excess Units Total"] / week_count),
                "Excess Value": round(bucket["Excess Value Total"] / week_count, 2),
                "DOS Gap": round(avg_dos_gap, 1),
                "Stockout Risk": round(bucket["Stockout Risk Total"] / week_count, 4),
                "Event Label": "; ".join(sorted(bucket["Event Labels"])),
            }
        )

    return sorted(rows, key=lambda row: (row["Year Month Sort"], row["SKU ID"], row["DC ID"]))


def build_forecast_offenders_top25(
    weekly_rows: list[dict],
    top_n: int = 25,
    wape_threshold: float = 0.10,
) -> list[dict]:
    """Pre-ranked network top-N SKU-DC forecast offenders per week (Tableau Public friendly)."""
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in weekly_rows:
        grouped[row["Year Week"]].append(row)

    rows: list[dict] = []
    for year_week in sorted(grouped):
        week_rows = grouped[year_week]
        offenders = [row for row in week_rows if row["WAPE"] > wape_threshold]
        offenders.sort(key=lambda row: row["WAPE"], reverse=True)
        for rank, row in enumerate(offenders[:top_n], start=1):
            abs_error = abs(row["Forecast Units"] - row["Actual Units"])
            rows.append(
                {
                    "Week Start Date": row["Week Start Date"],
                    "Year": row["Year"],
                    "Year Week": row["Year Week"],
                    "Year Week Sort": row["Year Week Sort"],
                    "Network Rank": rank,
                    "SKU ID": row["SKU ID"],
                    "SKU Name": row["SKU Name"],
                    "Category": row["Category"],
                    "Performance Profile": row["Performance Profile"],
                    "DC ID": row["DC ID"],
                    "DC Name": row["DC Name"],
                    "Region": row["Region"],
                    "Forecast Units": row["Forecast Units"],
                    "Actual Units": row["Actual Units"],
                    "Abs Forecast Error Units": abs_error,
                    "WAPE": row["WAPE"],
                    "Forecast Accuracy": row["Forecast Accuracy"],
                    "Forecast Bias Pct": row["Forecast Bias Pct"],
                    "Forecast Bias Direction": (
                        "Over-Forecast"
                        if row["Forecast Bias Pct"] > 0.05
                        else ("Under-Forecast" if row["Forecast Bias Pct"] < -0.05 else "On Target")
                    ),
                    "Event Label": row["Event Label"],
                    "High Error Flag": "Y",
                }
            )

    return sorted(rows, key=lambda row: (row["Year Week Sort"], row["Network Rank"]))


def build_underperformer_summary(weekly_rows: list[dict], trailing_weeks: int = 4) -> list[dict]:
    """Latest trailing window per SKU-DC for exception dashboards."""
    grouped: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for row in weekly_rows:
        grouped[(row["SKU ID"], row["DC ID"])].append(row)

    rows: list[dict] = []
    for (sku_id, dc_id), series in grouped.items():
        series.sort(key=lambda row: row["Year Week Sort"])
        window = series[-trailing_weeks:]
        if not window:
            continue

        latest = window[-1]
        avg_fill = sum(item["Fill Rate"] for item in window) / len(window)
        avg_service = sum(item["Service Level"] for item in window) / len(window)
        total_lost = sum(item["Lost Sales"] for item in window)
        under_weeks = sum(1 for item in window if item["Underperforming Flag"] == "Y")
        fill_wow = latest["Fill Rate"] - window[-2]["Fill Rate"] if len(window) > 1 else 0.0
        service_wow = latest["Service Level"] - window[-2]["Service Level"] if len(window) > 1 else 0.0

        priority = "Critical" if under_weeks >= 3 or avg_fill < 0.93 else ("Watch" if under_weeks >= 1 else "Stable")

        rows.append(
            {
                "As Of Week": latest["Week Start Date"],
                "Year Week": latest["Year Week"],
                "SKU ID": sku_id,
                "SKU Name": latest["SKU Name"],
                "Category": latest["Category"],
                "Performance Profile": latest["Performance Profile"],
                "DC ID": dc_id,
                "DC Name": latest["DC Name"],
                "Region": latest["Region"],
                "Trailing Weeks": len(window),
                "Avg Fill Rate": round(avg_fill, 4),
                "Avg Service Level": round(avg_service, 4),
                "Total Lost Sales": round(total_lost, 2),
                "Underperforming Weeks": under_weeks,
                "Fill Rate WoW Change": round(fill_wow, 4),
                "Service Level WoW Change": round(service_wow, 4),
                "Priority Status": priority,
                "Below Target Fill Rate": "Y" if avg_fill < TARGET_FILL_RATE else "N",
                "Below Target Service Level": "Y" if avg_service < TARGET_SERVICE_LEVEL else "N",
            }
        )

    return sorted(rows, key=lambda row: (row["Priority Status"], -row["Total Lost Sales"]))


def build_oversupply_summary(weekly_rows: list[dict], trailing_weeks: int = 4) -> list[dict]:
    grouped: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for row in weekly_rows:
        grouped[(row["SKU ID"], row["DC ID"])].append(row)

    rows: list[dict] = []
    for (sku_id, dc_id), series in grouped.items():
        series.sort(key=lambda row: row["Year Week Sort"])
        window = series[-trailing_weeks:]
        if not window:
            continue

        latest = window[-1]
        avg_dos = sum(item["Days of Supply"] for item in window) / len(window)
        avg_excess = sum(item["Excess Units"] for item in window) / len(window)
        total_excess_value = sum(item["Excess Value"] for item in window)
        oversupply_weeks = sum(1 for item in window if item["Oversupply Flag"] == "Y")
        dos_wow = latest["Days of Supply"] - window[-2]["Days of Supply"] if len(window) > 1 else 0.0

        priority = (
            "Critical"
            if oversupply_weeks >= 3 or avg_dos > latest["Target DOS Days"] * 1.35
            else ("Watch" if oversupply_weeks >= 1 else "Stable")
        )

        rows.append(
            {
                "As Of Week": latest["Week Start Date"],
                "Year Week": latest["Year Week"],
                "SKU ID": sku_id,
                "SKU Name": latest["SKU Name"],
                "Category": latest["Category"],
                "Vendor Name": latest["Vendor Name"],
                "Product Tier": latest["Product Tier"],
                "Inventory Planning Profile": latest["Inventory Planning Profile"],
                "Primary Oversupply Driver": latest["Primary Oversupply Driver"],
                "DC ID": dc_id,
                "DC Name": latest["DC Name"],
                "Region": latest["Region"],
                "MOQ": latest["MOQ"],
                "Case Pack": latest["Case Pack"],
                "Lead Time Days": latest["Lead Time Days"],
                "Safety Stock Days": latest["Safety Stock Days"],
                "Target DOS Days": latest["Target DOS Days"],
                "Reorder Point Days": latest["Reorder Point Days"],
                "Order Frequency Days": latest["Order Frequency Days"],
                "Supplier Fill Rate Assumption": latest["Supplier Fill Rate Assumption"],
                "Shelf Life Days": latest["Shelf Life Days"],
                "Trailing Weeks": len(window),
                "Avg Days of Supply": round(avg_dos, 1),
                "Target Days of Supply": latest["Target Days of Supply"],
                "Avg DOS Gap": round(avg_dos - latest["Target DOS Days"], 1),
                "Avg Excess Units": round(avg_excess),
                "Total Excess Value": round(total_excess_value, 2),
                "Oversupply Weeks": oversupply_weeks,
                "DOS WoW Change": round(dos_wow, 1),
                "Oversupply Flag": latest["Oversupply Flag"],
                "Expiry Risk Flag": latest["Expiry Risk Flag"],
                "Inventory Status": latest["Inventory Status"],
                "Priority Status": priority,
            }
        )

    return sorted(rows, key=lambda row: (row["Priority Status"], -row["Total Excess Value"]))


def build_executive_rollup(monthly_rows: list[dict]) -> list[dict]:
    """Category x Region x Month for high-level dashboard compatibility."""
    buckets: dict[tuple, dict] = {}

    for row in monthly_rows:
        key = (row["Year Month Sort"], row["Category"], row["Region"])
        if key not in buckets:
            buckets[key] = {
                "Date Key": row["Date Key"],
                "Year": row["Year"],
                "Month": row["Month"],
                "Month Name": row["Month Name"],
                "Quarter": row["Quarter"],
                "Year Month": row["Year Month"],
                "Year Month Sort": row["Year Month Sort"],
                "Category": row["Category"],
                "Region": row["Region"],
                "Forecast Units": 0,
                "Actual Units": 0,
                "Shipped Units": 0,
                "Revenue": 0.0,
                "Lost Sales": 0.0,
                "Fill Rate Total": 0.0,
                "Service Level Total": 0.0,
                "Forecast Accuracy Total": 0.0,
                "WAPE Total": 0.0,
                "Row Count": 0,
                "Event Labels": set(),
            }

        bucket = buckets[key]
        bucket["Forecast Units"] += row["Forecast Units"]
        bucket["Actual Units"] += row["Actual Units"]
        bucket["Shipped Units"] += row["Shipped Units"]
        bucket["Revenue"] += row["Revenue"]
        bucket["Lost Sales"] += row["Lost Sales"]
        bucket["Fill Rate Total"] += row["Fill Rate"]
        bucket["Service Level Total"] += row["Service Level"]
        bucket["Forecast Accuracy Total"] += row["Forecast Accuracy"]
        bucket["WAPE Total"] += row["WAPE"]
        bucket["Row Count"] += 1
        if row["Event Label"]:
            bucket["Event Labels"].add(row["Event Label"])

    rows: list[dict] = []
    for bucket in buckets.values():
        count = bucket["Row Count"]
        rows.append(
            {
                "Date Key": bucket["Date Key"],
                "Year": bucket["Year"],
                "Month": bucket["Month"],
                "Month Name": bucket["Month Name"],
                "Quarter": bucket["Quarter"],
                "Year Month": bucket["Year Month"],
                "Year Month Sort": bucket["Year Month Sort"],
                "Category": bucket["Category"],
                "Region": bucket["Region"],
                "Forecast Units": bucket["Forecast Units"],
                "Actual Units": bucket["Actual Units"],
                "Shipped Units": bucket["Shipped Units"],
                "Revenue": round(bucket["Revenue"], 2),
                "Lost Sales": round(bucket["Lost Sales"], 2),
                "Fill Rate": round(bucket["Fill Rate Total"] / count, 4),
                "Service Level": round(bucket["Service Level Total"] / count, 4),
                "Forecast Accuracy": round(bucket["Forecast Accuracy Total"] / count, 4),
                "WAPE": round(bucket["WAPE Total"] / count, 4),
                "Event Label": "; ".join(sorted(bucket["Event Labels"])),
            }
        )
    return sorted(rows, key=lambda row: (row["Year Month Sort"], row["Category"], row["Region"]))


def build_events_calendar(weeks: list[Week]) -> list[dict]:
    rows: list[dict] = []
    seen: set[tuple[int, int, str]] = set()
    for week in weeks:
        event = EVENTS.get((week.year, week.month))
        if not event:
            continue
        token = (week.year, week.month, event["label"])
        if token in seen:
            continue
        seen.add(token)
        rows.append(
            {
                "Date Key": f"{week.year}-{week.month:02d}-01",
                "Year": week.year,
                "Month": week.month,
                "Month Name": month_abbr[week.month],
                "Event Label": event["label"],
                "Impact Area": "Supply, Service, Inventory",
                "Notes": "Correlated degradation across affected SKU-DC-week records.",
            }
        )
    return rows


WEEKLY_FIELDS = [
    "Week Start Date",
    "Year",
    "ISO Week",
    "Year Week",
    "Year Week Sort",
    "Month",
    "Month Name",
    "Quarter",
    "Year Month",
    "Year Month Sort",
    "SKU ID",
    "SKU Name",
    "UPC",
    "Category",
    "Brand",
    "Vendor ID",
    "Vendor Name",
    "Product Tier",
    "Lifecycle Status",
    "Performance Profile",
    "Inventory Planning Profile",
    "Primary Oversupply Driver",
    "MOQ",
    "Case Pack",
    "Lead Time Days",
    "Safety Stock Days",
    "Target DOS Days",
    "Reorder Point Days",
    "Order Frequency Days",
    "Supplier Fill Rate Assumption",
    "Shelf Life Days",
    "Demand Variability CV",
    "DC ID",
    "DC Name",
    "Region",
    "State",
    "DC Type",
    "Forecast Units",
    "Actual Units",
    "Ordered Units",
    "Shipped Units",
    "Backorder Units",
    "Cancelled Units",
    "Total Orders",
    "On Time Shipments",
    "Planned Order Qty",
    "Reorder Point Units",
    "MOQ Excess Units",
    "Supplier Buffer Units",
    "Forecast Inflation Units",
    "Revenue",
    "Lost Sales",
    "Fill Rate",
    "Service Level",
    "Forecast Accuracy",
    "WAPE",
    "Forecast Bias Pct",
    "Target Fill Rate",
    "Target Service Level",
    "Fill Rate Gap",
    "Service Level Gap",
    "Below Target Fill Rate",
    "Below Target Service Level",
    "Underperforming Flag",
    "On Hand Units",
    "In Transit Units",
    "Safety Stock",
    "Days of Supply",
    "Weeks of Supply",
    "Target Days of Supply",
    "DOS Gap",
    "Excess Units",
    "Excess Value",
    "MOQ To Demand Ratio",
    "Oversupply Flag",
    "Expiry Risk Flag",
    "Inventory Status",
    "Stockout Risk",
    "Days Late Avg",
    "Event Label",
]

MONTHLY_FIELDS = [
    "Date Key",
    "Year",
    "Month",
    "Month Name",
    "Quarter",
    "Year Month",
    "Year Month Sort",
    "SKU ID",
    "SKU Name",
    "Category",
    "Brand",
    "Lifecycle Status",
    "Performance Profile",
    "Inventory Planning Profile",
    "Primary Oversupply Driver",
    "DC ID",
    "DC Name",
    "Region",
    "State",
    "DC Type",
    "Forecast Units",
    "Actual Units",
    "Ordered Units",
    "Shipped Units",
    "Backorder Units",
    "Cancelled Units",
    "Total Orders",
    "On Time Shipments",
    "Revenue",
    "Lost Sales",
    "Fill Rate",
    "Service Level",
    "Forecast Accuracy",
    "WAPE",
    "Target Fill Rate",
    "Target Service Level",
    "Fill Rate Gap",
    "Service Level Gap",
    "Below Target Fill Rate",
    "Below Target Service Level",
    "Underperforming Flag",
    "Underperforming Weeks",
    "Oversupply Flag",
    "Oversupply Weeks",
    "Weeks in Month",
    "On Hand Units",
    "Excess Units",
    "Excess Value",
    "DOS Gap",
    "Stockout Risk",
    "Event Label",
]


SCORECARD_METRICS = [
    ("SERVICE & CUSTOMER", "In Stock %", "in_stock_pct", "rate"),
    ("SERVICE & CUSTOMER", "Out of Stock %", "out_of_stock_pct", "rate"),
    ("SERVICE & CUSTOMER", "Lost Sales $", "lost_sales", "currency"),
    ("SERVICE & CUSTOMER", "Fill Rate %", "fill_rate", "rate"),
    ("SERVICE & CUSTOMER", "Service Level %", "service_level", "rate"),
    ("SERVICE & CUSTOMER", "Backorder Units", "backorder_units", "count"),
    ("SERVICE & CUSTOMER", "Backorder $", "backorder_dollars", "currency"),
    ("SERVICE & CUSTOMER", "# DCs Out of Stock", "dcs_out_of_stock", "count"),
    ("SERVICE & CUSTOMER", "Network Service Level %", "network_service_level", "rate"),
    ("INVENTORY & WORKING CAPITAL", "Inventory $", "inventory_dollars", "currency"),
    ("INVENTORY & WORKING CAPITAL", "Inventory Turns", "inventory_turns", "ratio"),
    ("INVENTORY & WORKING CAPITAL", "Weeks of Supply", "weeks_of_supply", "ratio"),
    ("INVENTORY & WORKING CAPITAL", "Inventory Investment $", "inventory_investment", "currency"),
    ("INVENTORY & WORKING CAPITAL", "Excess Inventory $", "excess_inventory", "currency"),
    ("INVENTORY & WORKING CAPITAL", "Aged Inventory $", "aged_inventory", "currency"),
    ("INVENTORY & WORKING CAPITAL", "Obsolete Inventory $", "obsolete_inventory", "currency"),
    ("INVENTORY & WORKING CAPITAL", "Inventory at Risk $", "inventory_at_risk", "currency"),
    ("INVENTORY & WORKING CAPITAL", "SKUs Under Safety Stock", "skus_under_safety_stock", "count"),
    ("FORECAST & DEMAND", "Revenue $", "revenue", "currency"),
    ("FORECAST & DEMAND", "Demand Forecast $", "demand_forecast_dollars", "currency"),
    ("FORECAST & DEMAND", "Revenue Forecast vs Actual", "revenue_forecast_vs_actual", "currency_delta"),
    ("FORECAST & DEMAND", "Forecast Accuracy (WAPE)", "wape", "rate"),
    ("FORECAST & DEMAND", "Forecast Bias", "forecast_bias", "rate"),
    ("FORECAST & DEMAND", "Demand Volatility Index", "demand_volatility_index", "ratio"),
    ("SUPPLIER PERFORMANCE", "Supplier OTIF %", "supplier_otif", "rate"),
    ("SUPPLIER PERFORMANCE", "Supplier Fill Rate %", "supplier_fill_rate", "rate"),
    ("SUPPLIER PERFORMANCE", "Lead Time Variability", "lead_time_variability", "ratio"),
]


def unit_price(row: dict) -> float:
    shipped = int(row["Shipped Units"])
    revenue = float(row["Revenue"])
    if shipped > 0:
        return revenue / shipped
    actual = int(row["Actual Units"])
    if actual > 0:
        return revenue / max(actual, 1)
    return 0.0


def rows_for_period_snapshot(rows: list[dict]) -> list[dict]:
    """Keep the latest week in the period for each SKU-DC pair (inventory snapshot metrics)."""
    latest_by_pair: dict[tuple[str, str], dict] = {}
    for row in rows:
        key = (row["SKU ID"], row["DC ID"])
        if key not in latest_by_pair or int(row["Year Week Sort"]) > int(latest_by_pair[key]["Year Week Sort"]):
            latest_by_pair[key] = row
    return list(latest_by_pair.values())


def aggregate_network_kpis(rows: list[dict], snapshot_rows: list[dict] | None = None) -> dict[str, float]:
    """Roll up SKU x DC rows to network-level KPIs for a week or month."""
    if not rows:
        return {key: 0.0 for _, _, key, _ in SCORECARD_METRICS}

    flow_rows = rows
    snap_rows = snapshot_rows if snapshot_rows is not None else rows
    pair_count = len(flow_rows) if snapshot_rows is None else len(snap_rows)
    if snapshot_rows is not None:
        pair_count = len(snap_rows)

    shipped = sum(int(row["Shipped Units"]) for row in flow_rows)
    ordered = sum(int(row["Ordered Units"]) for row in flow_rows)
    actual = sum(int(row["Actual Units"]) for row in flow_rows)
    forecast = sum(int(row["Forecast Units"]) for row in flow_rows)
    total_orders = sum(int(row["Total Orders"]) for row in flow_rows)
    on_time = sum(int(row["On Time Shipments"]) for row in flow_rows)
    backorder_units = sum(int(row["Backorder Units"]) for row in flow_rows)
    revenue = sum(float(row["Revenue"]) for row in flow_rows)
    lost_sales = sum(float(row["Lost Sales"]) for row in flow_rows)

    stockout_pairs = sum(
        1
        for row in snap_rows
        if float(row["Fill Rate"]) < 0.90 or row["Inventory Status"] == "Stockout Risk"
    )
    snap_pair_count = len(snap_rows)
    in_stock_pairs = snap_pair_count - stockout_pairs
    dcs_out_of_stock = len(
        {
            row["DC ID"]
            for row in snap_rows
            if float(row["Fill Rate"]) < 0.90 or int(row["Backorder Units"]) > int(row["Actual Units"]) * 0.15
        }
    )

    inventory_dollars = 0.0
    inventory_investment = 0.0
    aged_inventory = 0.0
    obsolete_inventory = 0.0
    inventory_at_risk = 0.0
    excess_value = 0.0
    skus_under_safety_stock = 0
    weeks_of_supply_total = 0.0
    days_late_values: list[float] = []
    demand_cv_values: list[float] = []

    for row in snap_rows:
        price = unit_price(row)
        on_hand = int(row["On Hand Units"])
        in_transit = int(row["In Transit Units"])
        safety_stock = int(row["Safety Stock"])
        reorder_point = int(row["Reorder Point Units"])
        dos = float(row["Days of Supply"])
        inv_value = on_hand * price

        inventory_dollars += inv_value
        inventory_investment += (on_hand + in_transit) * price
        weeks_of_supply_total += float(row["Weeks of Supply"])
        excess_value += float(row["Excess Value"])

        if dos > 90:
            aged_inventory += inv_value
        if row["Lifecycle Status"] == "End of Life":
            obsolete_inventory += inv_value
        if row["Expiry Risk Flag"] == "Y":
            inventory_at_risk += float(row["Excess Value"])
        if row["Inventory Status"] == "Stockout Risk":
            inventory_at_risk += inv_value * 0.35
        if on_hand < safety_stock or (float(row["Fill Rate"]) < TARGET_FILL_RATE and on_hand < reorder_point):
            skus_under_safety_stock += 1

    for row in flow_rows:
        days_late_values.append(float(row["Days Late Avg"]))
        demand_cv_values.append(float(row["Demand Variability CV"]))

    backorder_dollars = sum(int(row["Backorder Units"]) * unit_price(row) for row in flow_rows)
    demand_forecast_dollars = sum(int(row["Forecast Units"]) * unit_price(row) for row in flow_rows)
    actual_demand_dollars = sum(int(row["Actual Units"]) * unit_price(row) for row in flow_rows)

    abs_error = sum(abs(int(row["Forecast Units"]) - int(row["Actual Units"])) for row in flow_rows)
    wape = abs_error / actual if actual else 0.0
    forecast_bias = (forecast - actual) / actual if actual else 0.0

    fill_rate = shipped / ordered if ordered else 0.0
    service_level = sum(float(row["Service Level"]) for row in flow_rows) / len(flow_rows) if flow_rows else 0.0
    network_service_level = on_time / total_orders if total_orders else 0.0
    supplier_otif = on_time / total_orders if total_orders else 0.0
    supplier_fill_rate = shipped / ordered if ordered else 0.0

    inventory_turns = (revenue * 52.0) / max(inventory_dollars, 1.0) if inventory_dollars else 0.0
    week_count = len({row["Year Week Sort"] for row in flow_rows})
    if week_count > 0 and inventory_dollars > 0:
        annualized_revenue = revenue * (52.0 / week_count)
        inventory_turns = annualized_revenue / inventory_dollars

    mean_late = sum(days_late_values) / len(days_late_values) if days_late_values else 0.0
    if len(days_late_values) > 1:
        lead_time_variability = (
            sum((value - mean_late) ** 2 for value in days_late_values) / len(days_late_values)
        ) ** 0.5
    else:
        lead_time_variability = 0.0

    demand_volatility_index = sum(demand_cv_values) / len(demand_cv_values) if demand_cv_values else 0.0

    return {
        "in_stock_pct": in_stock_pairs / snap_pair_count if snap_pair_count else 0.0,
        "out_of_stock_pct": stockout_pairs / snap_pair_count if snap_pair_count else 0.0,
        "lost_sales": lost_sales,
        "fill_rate": fill_rate,
        "service_level": service_level,
        "backorder_units": float(backorder_units),
        "backorder_dollars": backorder_dollars,
        "dcs_out_of_stock": float(dcs_out_of_stock),
        "network_service_level": network_service_level,
        "inventory_dollars": inventory_dollars,
        "inventory_turns": inventory_turns,
        "weeks_of_supply": weeks_of_supply_total / snap_pair_count if snap_pair_count else 0.0,
        "inventory_investment": inventory_investment,
        "excess_inventory": excess_value,
        "aged_inventory": aged_inventory,
        "obsolete_inventory": obsolete_inventory,
        "inventory_at_risk": inventory_at_risk,
        "skus_under_safety_stock": float(skus_under_safety_stock),
        "revenue": revenue,
        "demand_forecast_dollars": demand_forecast_dollars,
        "revenue_forecast_vs_actual": demand_forecast_dollars - actual_demand_dollars,
        "wape": wape,
        "forecast_bias": forecast_bias,
        "demand_volatility_index": demand_volatility_index,
        "supplier_otif": supplier_otif,
        "supplier_fill_rate": supplier_fill_rate,
        "lead_time_variability": lead_time_variability,
    }


def build_network_kpi_weekly(weekly_rows: list[dict]) -> list[dict]:
    grouped: dict[int, list[dict]] = defaultdict(list)
    for row in weekly_rows:
        grouped[int(row["Year Week Sort"])].append(row)

    readable_rows: list[dict] = []
    for week_sort in sorted(grouped):
        week_rows = grouped[week_sort]
        sample = week_rows[0]
        kpis = aggregate_network_kpis(week_rows)
        readable_rows.append(
            {
                "Week Start Date": sample["Week Start Date"],
                "Year Week": sample["Year Week"],
                "Year Week Sort": week_sort,
                "Year": sample["Year"],
                "Month": sample["Month"],
                "Month Name": sample["Month Name"],
                "Year Month": sample["Year Month"],
                "Year Month Sort": sample["Year Month Sort"],
                "SKU DC Pairs": len(week_rows),
                "In Stock Pct": round(kpis["in_stock_pct"], 4),
                "Out Of Stock Pct": round(kpis["out_of_stock_pct"], 4),
                "Lost Sales": round(kpis["lost_sales"], 2),
                "Fill Rate": round(kpis["fill_rate"], 4),
                "Service Level": round(kpis["service_level"], 4),
                "Backorder Units": int(kpis["backorder_units"]),
                "Backorder Dollars": round(kpis["backorder_dollars"], 2),
                "DCs Out Of Stock": int(kpis["dcs_out_of_stock"]),
                "Network Service Level": round(kpis["network_service_level"], 4),
                "Inventory Dollars": round(kpis["inventory_dollars"], 2),
                "Inventory Turns": round(kpis["inventory_turns"], 2),
                "Weeks Of Supply": round(kpis["weeks_of_supply"], 2),
                "Inventory Investment": round(kpis["inventory_investment"], 2),
                "Excess Inventory": round(kpis["excess_inventory"], 2),
                "Aged Inventory": round(kpis["aged_inventory"], 2),
                "Obsolete Inventory": round(kpis["obsolete_inventory"], 2),
                "Inventory At Risk": round(kpis["inventory_at_risk"], 2),
                "SKUs Under Safety Stock": int(kpis["skus_under_safety_stock"]),
                "Revenue": round(kpis["revenue"], 2),
                "Demand Forecast Dollars": round(kpis["demand_forecast_dollars"], 2),
                "Revenue Forecast Vs Actual": round(kpis["revenue_forecast_vs_actual"], 2),
                "WAPE": round(kpis["wape"], 4),
                "Forecast Bias": round(kpis["forecast_bias"], 4),
                "Demand Volatility Index": round(kpis["demand_volatility_index"], 4),
                "Supplier OTIF": round(kpis["supplier_otif"], 4),
                "Supplier Fill Rate": round(kpis["supplier_fill_rate"], 4),
                "Lead Time Variability": round(kpis["lead_time_variability"], 2),
            }
        )
    return readable_rows


def build_network_kpi_monthly(weekly_rows: list[dict]) -> list[dict]:
    grouped: dict[int, list[dict]] = defaultdict(list)
    for row in weekly_rows:
        grouped[int(row["Year Month Sort"])].append(row)

    output: list[dict] = []
    for month_sort in sorted(grouped):
        rows = grouped[month_sort]
        sample = rows[0]
        snapshot = rows_for_period_snapshot(rows)
        kpis = aggregate_network_kpis(rows, snapshot_rows=snapshot)
        output.append(
            {
                "Date Key": f"{sample['Year']}-{int(sample['Month']):02d}-01",
                "Year Month": sample["Year Month"],
                "Year Month Sort": month_sort,
                "Year": sample["Year"],
                "Month": sample["Month"],
                "Month Name": sample["Month Name"],
                "Quarter": sample["Quarter"],
                "Weeks In Month": len({row["Year Week Sort"] for row in rows}),
                "SKU DC Pair Weeks": len(rows),
                "In Stock Pct": round(kpis["in_stock_pct"], 4),
                "Out Of Stock Pct": round(kpis["out_of_stock_pct"], 4),
                "Lost Sales": round(kpis["lost_sales"], 2),
                "Fill Rate": round(kpis["fill_rate"], 4),
                "Service Level": round(kpis["service_level"], 4),
                "Backorder Units": int(kpis["backorder_units"]),
                "Backorder Dollars": round(kpis["backorder_dollars"], 2),
                "DCs Out Of Stock": int(kpis["dcs_out_of_stock"]),
                "Network Service Level": round(kpis["network_service_level"], 4),
                "Inventory Dollars": round(kpis["inventory_dollars"], 2),
                "Inventory Turns": round(kpis["inventory_turns"], 2),
                "Weeks Of Supply": round(kpis["weeks_of_supply"], 2),
                "Inventory Investment": round(kpis["inventory_investment"], 2),
                "Excess Inventory": round(kpis["excess_inventory"], 2),
                "Aged Inventory": round(kpis["aged_inventory"], 2),
                "Obsolete Inventory": round(kpis["obsolete_inventory"], 2),
                "Inventory At Risk": round(kpis["inventory_at_risk"], 2),
                "SKUs Under Safety Stock": int(kpis["skus_under_safety_stock"]),
                "Revenue": round(kpis["revenue"], 2),
                "Demand Forecast Dollars": round(kpis["demand_forecast_dollars"], 2),
                "Revenue Forecast Vs Actual": round(kpis["revenue_forecast_vs_actual"], 2),
                "WAPE": round(kpis["wape"], 4),
                "Forecast Bias": round(kpis["forecast_bias"], 4),
                "Demand Volatility Index": round(kpis["demand_volatility_index"], 4),
                "Supplier OTIF": round(kpis["supplier_otif"], 4),
                "Supplier Fill Rate": round(kpis["supplier_fill_rate"], 4),
                "Lead Time Variability": round(kpis["lead_time_variability"], 2),
            }
        )
    return output


def _period_metric_value(rows: list[dict], metric_key: str) -> float:
    snapshot = rows_for_period_snapshot(rows)
    return aggregate_network_kpis(rows, snapshot_rows=snapshot)[metric_key]


def _yoy_change(current: float, previous: float, metric_type: str) -> float | None:
    if previous == 0:
        return None
    if metric_type == "rate":
        return (current - previous) / abs(previous)
    if metric_type == "currency_delta":
        return current - previous
    if metric_type in {"currency", "count", "ratio"}:
        return (current - previous) / abs(previous)
    return (current - previous) / abs(previous)


def build_kpi_scorecard(weekly_rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """Wide scorecard (Excel layout) and long/tidy format for Tableau."""
    weeks_sorted = sorted({int(row["Year Week Sort"]) for row in weekly_rows})
    months_sorted = sorted({int(row["Year Month Sort"]) for row in weekly_rows})

    week_groups = defaultdict(list)
    month_groups = defaultdict(list)
    year_groups = defaultdict(list)
    for row in weekly_rows:
        week_groups[int(row["Year Week Sort"])].append(row)
        month_groups[int(row["Year Month Sort"])].append(row)
        calendar_year = int(row["Week Start Date"][:4])
        year_groups[calendar_year].append(row)

    trailing_weeks = weeks_sorted[-8:]
    trailing_months = months_sorted[-4:]
    current_year = int(max(row["Week Start Date"][:4] for row in weekly_rows))
    last_year = current_year - 1

    week_labels = {sort: f"Week {len(trailing_weeks) - idx}" for idx, sort in enumerate(trailing_weeks)}
    month_labels = {sort: f"Month {len(trailing_months) - idx}" for idx, sort in enumerate(trailing_months)}

    wide_rows: list[dict] = []
    long_rows: list[dict] = []

    def append_long(
        group: str,
        metric_name: str,
        metric_key: str,
        metric_type: str,
        period_type: str,
        period_label: str,
        period_sort: int,
        period_name: str,
        value: object,
        year_week_sort: int | str = "",
        year_month_sort: int | str = "",
    ) -> None:
        long_rows.append(
            {
                "Metric Group": group,
                "Metric Name": metric_name,
                "Metric Key": metric_key,
                "Metric Type": metric_type,
                "Period Type": period_type,
                "Period Label": period_label,
                "Period Sort": period_sort,
                "Period Name": period_name,
                "Year Week Sort": year_week_sort,
                "Year Month Sort": year_month_sort,
                "Value": value,
            }
        )

    for group, metric_name, metric_key, metric_type in SCORECARD_METRICS:
        last_year_value = _period_metric_value(year_groups.get(last_year, []), metric_key)
        current_year_value = _period_metric_value(year_groups.get(current_year, []), metric_key)
        yoy = _yoy_change(current_year_value, last_year_value, metric_type)

        row: dict[str, object] = {
            "Metric Group": group,
            "Metric Name": metric_name,
            "Last Year": round(last_year_value, 4) if metric_type == "rate" else round(last_year_value, 2),
            "Current Year": round(current_year_value, 4) if metric_type == "rate" else round(current_year_value, 2),
            "YoY Performance": round(yoy, 4) if yoy is not None else "",
        }

        for month_sort in trailing_months:
            value = _period_metric_value(month_groups[month_sort], metric_key)
            label = month_labels[month_sort]
            row[label] = round(value, 4) if metric_type == "rate" else round(value, 2)
            sample = month_groups[month_sort][0]
            append_long(
                group,
                metric_name,
                metric_key,
                metric_type,
                "Month",
                label,
                len(trailing_months) - trailing_months.index(month_sort),
                sample["Year Month"],
                row[label],
                year_month_sort=month_sort,
            )

        week_values: dict[int, float] = {}
        for week_sort in trailing_weeks:
            value = _period_metric_value(week_groups[week_sort], metric_key)
            week_values[week_sort] = value
            label = week_labels[week_sort]
            row[label] = round(value, 4) if metric_type == "rate" else round(value, 2)
            sample = week_groups[week_sort][0]
            append_long(
                group,
                metric_name,
                metric_key,
                metric_type,
                "Week",
                label,
                len(trailing_weeks) - trailing_weeks.index(week_sort),
                sample["Year Week"],
                row[label],
                year_week_sort=week_sort,
            )

        latest_week = trailing_weeks[-1]
        prior_week = trailing_weeks[-2] if len(trailing_weeks) > 1 else latest_week
        wow = _yoy_change(week_values[latest_week], week_values[prior_week], metric_type)
        row["WoW Change"] = round(wow, 4) if wow is not None else ""
        row["As Of Week"] = week_groups[latest_week][0]["Year Week"]
        row["As Of Month"] = month_groups[trailing_months[-1]][0]["Year Month"]
        row["Current Year Label"] = str(current_year)
        row["Last Year Label"] = str(last_year)
        wide_rows.append(row)

        append_long(
            group,
            metric_name,
            metric_key,
            metric_type,
            "Year",
            str(last_year),
            last_year,
            str(last_year),
            row["Last Year"],
        )
        append_long(
            group,
            metric_name,
            metric_key,
            metric_type,
            "Year",
            str(current_year),
            current_year,
            str(current_year),
            row["Current Year"],
        )

    return wide_rows, long_rows


def print_covid_2023_summary(executive_rows: list[dict]) -> None:
    """Show 2023 COVID-era category averages for dashboard sanity check."""
    rows = [row for row in executive_rows if row["Year"] == 2023]
    if not rows:
        return

    buckets: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        cat = row["Category"]
        buckets[cat]["Fill Rate"].append(float(row["Fill Rate"]))
        buckets[cat]["Service Level"].append(float(row["Service Level"]))
        buckets[cat]["Forecast Accuracy"].append(float(row["Forecast Accuracy"]))

    print("\n2023 COVID-era executive averages by category:")
    for cat in CATEGORIES:
        if cat not in buckets:
            continue
        fill = sum(buckets[cat]["Fill Rate"]) / len(buckets[cat]["Fill Rate"])
        service = sum(buckets[cat]["Service Level"]) / len(buckets[cat]["Service Level"])
        forecast = sum(buckets[cat]["Forecast Accuracy"]) / len(buckets[cat]["Forecast Accuracy"])
        print(f"  {cat:12s}  Fill {fill:6.1%}  Service {service:6.1%}  Forecast Acc {forecast:6.1%}")


def print_executive_spreads(executive_rows: list[dict], year: int = 2025) -> None:
    """Confirm category/region KPI spreads meet dashboard targets."""
    rows = [row for row in executive_rows if row["Year"] == year]
    if not rows:
        return

    def spread_by(field: str, group: str) -> tuple[float, dict[str, float]]:
        buckets: dict[str, list[float]] = defaultdict(list)
        for row in rows:
            buckets[row[group]].append(float(row[field]))
        avgs = {key: sum(vals) / len(vals) for key, vals in buckets.items()}
        return max(avgs.values()) - min(avgs.values()), avgs

    print(f"\nExecutive rollup spreads ({year}, target >= 5%):")
    for metric in ["Service Level", "Fill Rate", "Forecast Accuracy", "WAPE"]:
        cat_spread, cat_avgs = spread_by(metric, "Category")
        reg_spread, reg_avgs = spread_by(metric, "Region")
        print(f"  {metric}:")
        print(f"    Category spread: {cat_spread:.1%}")
        print(f"    Region spread:   {reg_spread:.1%}")
        best_cat = max(cat_avgs, key=cat_avgs.get)
        worst_cat = min(cat_avgs, key=cat_avgs.get)
        print(f"    Category range: {worst_cat} {cat_avgs[worst_cat]:.1%} -> {best_cat} {cat_avgs[best_cat]:.1%}")
        best_reg = max(reg_avgs, key=reg_avgs.get)
        worst_reg = min(reg_avgs, key=reg_avgs.get)
        print(f"    Region range:   {worst_reg} {reg_avgs[worst_reg]:.1%} -> {best_reg} {reg_avgs[best_reg]:.1%}")


def print_summary(skus: list[SkuCatalog], weeks: list[Week], weekly_rows: list[dict], monthly_rows: list[dict]) -> None:
    under = sum(1 for row in weekly_rows if row["Underperforming Flag"] == "Y")
    over = sum(1 for row in weekly_rows if row["Oversupply Flag"] == "Y")
    total_revenue = sum(row["Revenue"] for row in weekly_rows)
    total_lost = sum(row["Lost Sales"] for row in weekly_rows)
    total_excess = sum(row["Excess Value"] for row in weekly_rows)
    avg_fill = sum(row["Fill Rate"] for row in weekly_rows) / len(weekly_rows)
    avg_service = sum(row["Service Level"] for row in weekly_rows) / len(weekly_rows)
    avg_dos = sum(row["Days of Supply"] for row in weekly_rows) / len(weekly_rows)

    print("Generated granular supply chain datasets")
    print(f"  SKUs: {len(skus)}")
    print(f"  DCs: {len(DCS)}")
    print(f"  Weeks: {len(weeks)} ({weeks[0].week_start} to {weeks[-1].week_start})")
    print(f"  Weekly fact rows: {len(weekly_rows):,}")
    print(f"  Monthly fact rows: {len(monthly_rows):,}")
    print(f"  Underperforming weekly rows: {under:,} ({under / len(weekly_rows):.1%})")
    print(f"  Oversupply weekly rows: {over:,} ({over / len(weekly_rows):.1%})")
    print(f"  Total revenue: ${total_revenue:,.0f}")
    print(f"  Total lost sales: ${total_lost:,.0f} ({total_lost / total_revenue:.2%} of revenue)")
    print(f"  Total excess value: ${total_excess:,.0f}")
    print(f"  Avg fill rate: {avg_fill:.1%}")
    print(f"  Avg service level: {avg_service:.1%}")
    print(f"  Avg days of supply: {avg_dos:.1f}")


def main() -> None:
    weeks = build_weeks(date(2023, 1, 2), date(2025, 12, 29))
    skus = build_skus()

    weekly_rows = build_weekly_facts(skus, weeks)
    monthly_rows = aggregate_monthly(weekly_rows)
    underperformer_rows = build_underperformer_summary(weekly_rows)
    forecast_offender_rows = build_forecast_offenders_top25(weekly_rows)
    oversupply_rows = build_oversupply_summary(weekly_rows)
    executive_rows = build_executive_rollup(monthly_rows)
    planning_rows = build_dim_sku_planning(skus)
    network_weekly_rows = build_network_kpi_weekly(weekly_rows)
    network_monthly_rows = build_network_kpi_monthly(weekly_rows)
    scorecard_wide_rows, scorecard_long_rows = build_kpi_scorecard(weekly_rows)

    write_csv(ROOT / "dim_sku.csv", list(build_dim_sku(skus)[0].keys()), build_dim_sku(skus))
    write_csv(ROOT / "dim_sku_planning.csv", list(planning_rows[0].keys()), planning_rows)
    write_csv(ROOT / "dim_dc.csv", list(build_dim_dc()[0].keys()), build_dim_dc())
    write_csv(ROOT / "dim_date_weekly.csv", list(build_dim_date_weekly(weeks)[0].keys()), build_dim_date_weekly(weeks))
    write_csv(ROOT / "dim_date_monthly.csv", list(build_dim_date_monthly(weeks)[0].keys()), build_dim_date_monthly(weeks))
    write_csv(ROOT / "dim_events.csv", ["Date Key", "Year", "Month", "Month Name", "Event Label", "Impact Area", "Notes"], build_events_calendar(weeks))

    write_csv(ROOT / "fact_sku_dc_weekly.csv", WEEKLY_FIELDS, weekly_rows)
    write_csv(ROOT / "fact_sku_dc_monthly.csv", MONTHLY_FIELDS, monthly_rows)
    write_csv(ROOT / "sku_dc_underperformer_summary.csv", list(underperformer_rows[0].keys()), underperformer_rows)
    write_csv(
        ROOT / "sku_dc_forecast_offenders_top25.csv",
        list(forecast_offender_rows[0].keys()),
        forecast_offender_rows,
    )
    write_csv(ROOT / "sku_dc_oversupply_summary.csv", list(oversupply_rows[0].keys()), oversupply_rows)
    write_csv(ROOT / "supply_chain_sku_master.csv", WEEKLY_FIELDS, weekly_rows)
    write_csv(
        ROOT / "supply_chain_executive_rollup.csv",
        [
            "Date Key",
            "Year",
            "Month",
            "Month Name",
            "Quarter",
            "Year Month",
            "Year Month Sort",
            "Category",
            "Region",
            "Forecast Units",
            "Actual Units",
            "Shipped Units",
            "Revenue",
            "Lost Sales",
            "Fill Rate",
            "Service Level",
            "Forecast Accuracy",
            "WAPE",
            "Event Label",
        ],
        executive_rows,
    )

    # Backward-compatible aliases for the earlier executive pack.
    write_csv(ROOT / "supply_chain_master.csv", list(executive_rows[0].keys()), executive_rows)
    write_csv(ROOT / "fact_demand_performance.csv", list(executive_rows[0].keys()), executive_rows)
    write_csv(ROOT / "network_kpi_weekly.csv", list(network_weekly_rows[0].keys()), network_weekly_rows)
    write_csv(ROOT / "network_kpi_monthly.csv", list(network_monthly_rows[0].keys()), network_monthly_rows)
    write_csv(ROOT / "supply_chain_kpi_scorecard.csv", list(scorecard_wide_rows[0].keys()), scorecard_wide_rows)
    write_csv(ROOT / "supply_chain_kpi_scorecard_long.csv", list(scorecard_long_rows[0].keys()), scorecard_long_rows)

    generated_at = datetime.now()
    manifest = ROOT / "LAST_UPDATED.txt"
    manifest.write_text(
        "\n".join(
            [
                f"Generated: {generated_at:%Y-%m-%d %I:%M:%S %p}",
                f"Folder: {ROOT}",
                f"Script: {Path(__file__).name}",
                f"SKUs: {len(skus)} | DCs: {len(DCS)} | Weeks: {len(weeks)}",
                f"Weekly rows: {len(weekly_rows):,} | Executive rows: {len(executive_rows):,}",
                f"Network KPI weeks: {len(network_weekly_rows)} | Scorecard metrics: {len(scorecard_wide_rows)}",
                "Features: 2023 COVID shock, 2024 recovery, 2025 normal spreads (5%+)",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    print_summary(skus, weeks, weekly_rows, monthly_rows)
    print_covid_2023_summary(executive_rows)
    print_executive_spreads(executive_rows, year=2025)


if __name__ == "__main__":
    main()
