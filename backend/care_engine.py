from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from backend.feature_extraction import EnvironmentFeatures
from backend.recommendation import PlantSpec

try:
    HK_TZ = ZoneInfo("Asia/Hong_Kong")
except ZoneInfoNotFoundError:
    HK_TZ = timezone(timedelta(hours=8), name="HKT")

WATER_RULE_LABELS = {
    "evenly_moist": "keep soil evenly moist (ensure good drainage at the bottom)",
    "surface_dry": "water thoroughly once topsoil dries (empty saucer excess water)",
    "partly_dry": "wait until soil dries further before watering (avoid prolonged waterlogging)",
    "moderate": "moderate moisture need; check soil dryness by hand",
}

HUMIDITY_LABELS = {
    "ordinary_indoor": "typical indoor humidity is fine",
    "prefers_humid": "prefers humid air",
    "avoid_dry_air": "avoid continuous dry drafts",
    "dry_air_tolerant": "tolerates dry air",
    "prefers_drier_air": "prefers drier air; keep airflow adequate",
    "avoid_hot_humid": "concurrent high heat and high humidity may suppress growth",
    "humid_tolerant": "tolerates warm/humid conditions",
}


@dataclass
class CareAdvice:
    plant_id: str
    name_zh_hk: str
    overall_status: str
    watering_advice: str
    lighting_advice: str
    temperature_advice: str
    humidity_advice: str
    season_and_note: str
    alerts: List[str]
    notes: List[str]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _is_hk_night(ts: Optional[str]) -> bool:
    if not ts:
        return False
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=HK_TZ)
        hour = dt.astimezone(HK_TZ).hour
        return hour >= 19 or hour < 7
    except ValueError:
        return False


def generate_care_advice(
    plant: PlantSpec,
    features: EnvironmentFeatures,
) -> CareAdvice:
    alerts: List[str] = []
    notes: List[str] = []

    rule_desc = WATER_RULE_LABELS.get(plant.soil_water_rule, plant.soil_water_rule or "check soil by hand")

    if features.valid_records == 0:
        return CareAdvice(
            plant_id=plant.plant_id,
            name_zh_hk=plant.name_zh_hk,
            overall_status="Insufficient Data",
            watering_advice=f"No valid sensor data yet; watering rule for this plant is '{rule_desc}'—check soil manually.",
            lighting_advice=f"No valid light data yet; available window options: {', '.join(plant.light_options) or 'not specified'}.",
            temperature_advice="No valid temperature data yet.",
            humidity_advice=f"Air humidity note: {HUMIDITY_LABELS.get(plant.air_humidity_preference, plant.air_humidity_preference or 'not specified')}.",
            season_and_note=plant.care_note_zh or "No additional notes.",
            alerts=["No valid readings available under the current filter."],
            notes=features.notes,
        )

    if features.is_short_window:
        notes.append(f"Advice is based on a short {features.span_hours:.2f}-hour window.")

    # 1. Watering advice (do not output percentage when soil is uncalibrated)
    if not features.soil_calibrated:
        raw_txt = f" (current soil_raw mean {features.soil_raw_mean:.0f})" if features.soil_raw_mean is not None else ""
        watering = f"Soil sensor is not calibrated yet{raw_txt}; no percentage is shown. Please {rule_desc} and check topsoil/potting mix by hand before watering."
        notes.append("Soil moisture is uncalibrated; switched to manual soil check guidance.")
    else:
        rel = features.soil_rel_mean
        assert rel is not None
        watering = f"Recent calibrated relative soil moisture mean is {rel:.1f}%; follow '{rule_desc}' and check soil by hand to confirm."

    # 2. Lighting advice (avoid false supplemental-light alerts at night; warn on excess direct light for shade/indirect plants)
    latest = features.latest_reading or {}
    latest_lux = latest.get("light_lux")
    latest_ts = latest.get("effective_time")
    is_night = _is_hk_night(latest_ts)
    mean_lux = features.light_mean
    opts_str = " / ".join(plant.light_options) if plant.light_options else "not specified"

    if mean_lux is None:
        lighting = f"No valid light readings available; available window options: {opts_str}."
    elif is_night and (latest_lux is not None and float(latest_lux) < 50):
        lighting = (
            f"Latest reading is during Hong Kong nighttime ({float(latest_lux):.0f} lux), which is normal day/night variation and not flagged as needing supplemental light; "
            f"window light proxy is {features.lux_hours_proxy or 0:.1f} lux·h (reference only, not equivalent to DLI). Window options: {opts_str}."
        )
    else:
        max_opt = max(
            (
                {
                    "low_indirect": 807.0,
                    "medium_indirect": 2153.0,
                    "bright_indirect": 5000.0,
                    "part_sun": 4000.0,
                    "sunny": 10000.0,
                }.get(o, 3000.0)
                for o in plant.light_options
            ),
            default=3000.0,
        )
        min_opt = min(
            (
                {
                    "low_indirect": 269.0,
                    "medium_indirect": 807.0,
                    "bright_indirect": 2153.0,
                    "part_sun": 1000.0,
                    "sunny": 2000.0,
                }.get(o, 500.0)
                for o in plant.light_options
            ),
            default=500.0,
        )

        if mean_lux < min_opt * 0.6:
            lighting = f"Recent mean light is {mean_lux:.0f} lux, which is low (window options: {opts_str}); consider moving closer to a brighter window or adding supplemental light."
            alerts.append("Low light: consider a brighter window spot or supplemental lighting.")
        elif "sunny" not in plant.light_options and "part_sun" not in plant.light_options and mean_lux > max_opt:
            lighting = f"Recent mean light is {mean_lux:.0f} lux, above typical indirect-light levels (window options: {opts_str}); avoid harsh direct sun."
            alerts.append("High light: watch for direct sun and provide shading if needed.")
        else:
            extra_sun = " (for ornamental plants near a sunny window, mind daily direct-sun duration limits)" if plant.category == "ornamental" else ""
            lighting = f"Recent mean light is {mean_lux:.0f} lux with {features.lux_hours_proxy or 0:.1f} lux·h proxy, generally aligning with window options ({opts_str}){extra_sun}."

    # 3. Temperature advice
    if features.temp_mean is None:
        temperature = f"No valid temperature readings available (plant temperature preference: {plant.temp_preference or 'not specified'})."
    else:
        if plant.temp_growth_min_c is not None or plant.temp_growth_max_c is not None:
            t_min = plant.temp_growth_min_c
            t_max = plant.temp_growth_max_c
            rng = f"{t_min if t_min is not None else '?'}–{t_max if t_max is not None else '?'}°C"
            if t_min is not None and features.temp_mean < t_min:
                temperature = f"Recent mean temperature is {features.temp_mean:.1f}°C, below growth min ({rng}); keep warm or move to a warmer spot."
                alerts.append("Temperature below preferred growth minimum.")
            elif t_max is not None and features.temp_mean > t_max:
                temperature = f"Recent mean temperature is {features.temp_mean:.1f}°C, above growth max ({rng}); improve ventilation and cooling."
                alerts.append("Temperature above preferred growth maximum.")
            else:
                temperature = f"Recent mean temperature is {features.temp_mean:.1f}°C (min {features.temp_min:.1f}°C / max {features.temp_max:.1f}°C), within the growth range ({rng})."
        else:
            parts = [f"Recent mean temperature is {features.temp_mean:.1f}°C (preference: {plant.temp_preference or 'not specified'})"]
            if plant.temp_day_target_c is not None and features.day_temp_mean is not None:
                parts.append(f"daytime mean {features.day_temp_mean:.1f}°C (target {plant.temp_day_target_c:.1f}°C)")
            if plant.temp_night_target_c is not None and features.night_temp_mean is not None:
                parts.append(f"nighttime mean {features.night_temp_mean:.1f}°C (target {plant.temp_night_target_c:.1f}°C)")
            temperature = "; ".join(parts) + "."

    # 4. Air humidity advice
    rh_label = HUMIDITY_LABELS.get(plant.air_humidity_preference, plant.air_humidity_preference or "no specific humidity rule")
    if features.humidity_mean is None:
        humidity = f"No valid air humidity readings available; humidity note: {rh_label}."
    else:
        humidity = f"Recent mean air humidity is {features.humidity_mean:.1f}%; humidity note: {rh_label}."
        if plant.air_humidity_preference == "avoid_hot_humid" and features.temp_mean is not None and features.temp_mean >= 28.0 and features.humidity_mean >= 75.0:
            alerts.append("High temperature and high humidity co-occur; improve airflow and cooling.")

    season_parts = []
    if plant.hk_start_window:
        season_parts.append(f"HK planting window: {plant.hk_start_window}")
    if plant.propagation:
        season_parts.append(f"Propagation: {plant.propagation}")
    if plant.care_note_zh:
        season_parts.append(plant.care_note_zh)
    season_and_note = " | ".join(season_parts) if season_parts else "No extra notes."

    overall = "Needs Adjustment" if alerts else "Generally Suitable"
    return CareAdvice(
        plant_id=plant.plant_id,
        name_zh_hk=plant.name_zh_hk,
        overall_status=overall,
        watering_advice=watering,
        lighting_advice=lighting,
        temperature_advice=temperature,
        humidity_advice=humidity,
        season_and_note=season_and_note,
        alerts=alerts,
        notes=notes,
    )
