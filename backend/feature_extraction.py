from __future__ import annotations

import sqlite3
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    HK_TZ = ZoneInfo("Asia/Hong_Kong")
except ZoneInfoNotFoundError:
    HK_TZ = timezone(timedelta(hours=8), name="HKT")

TEMP_REASONABLE_MIN = -20.0
TEMP_REASONABLE_MAX = 60.0
HUMIDITY_REASONABLE_MIN = 1.0
HUMIDITY_REASONABLE_MAX = 100.0


@dataclass
class EnvironmentFeatures:
    source: str
    location_id: Optional[str]
    total_rows_matched: int
    valid_records: int
    invalid_excluded: int
    outlier_count: int
    start_time: Optional[str]
    end_time: Optional[str]
    span_hours: float
    is_short_window: bool
    completeness_pct: float
    temp_mean: Optional[float]
    temp_min: Optional[float]
    temp_max: Optional[float]
    day_temp_mean: Optional[float]
    night_temp_mean: Optional[float]
    humidity_mean: Optional[float]
    humidity_min: Optional[float]
    humidity_max: Optional[float]
    light_mean: Optional[float]
    light_max: Optional[float]
    lux_hours_proxy: Optional[float]
    soil_calibrated: bool
    soil_rel_mean: Optional[float]
    soil_raw_mean: Optional[float]
    latest_reading: Optional[Dict[str, Any]]
    notes: List[str]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _parse_iso(ts: Optional[str]) -> Optional[datetime]:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def list_locations(db_path: str | Path, source: str = "real") -> List[str]:
    path = Path(db_path)
    if not path.exists():
        return []
    with sqlite3.connect(str(path)) as conn:
        rows = conn.execute(
            "SELECT DISTINCT location_id FROM readings WHERE source = ? ORDER BY location_id",
            (source,),
        ).fetchall()
    return [r[0] for r in rows if r[0]]


def load_readings(
    db_path: str | Path,
    source: str = "real",
    location_id: Optional[str] = None,
    start_ts: Optional[str] = None,
    end_ts: Optional[str] = None,
    include_invalid: bool = False,
) -> List[Dict[str, Any]]:
    path = Path(db_path)
    if not path.exists():
        return []

    query = """
        SELECT
            record_id, schema_version, source, device_id, location_id,
            run_id, sequence_id, captured_at, temperature_c, humidity_pct,
            light_lux, soil_raw, soil_relative_pct, lamp_status,
            quality_flag, received_at
        FROM readings
        WHERE source = ?
    """
    params: List[Any] = [source]

    if location_id:
        query += " AND location_id = ?"
        params.append(location_id)

    if not include_invalid:
        query += " AND LOWER(quality_flag) != 'invalid'"

    with sqlite3.connect(str(path)) as conn:
        conn.row_factory = sqlite3.Row
        raw_rows = [dict(r) for r in conn.execute(query, params).fetchall()]

    start_dt = _parse_iso(start_ts)
    end_dt = _parse_iso(end_ts)

    filtered: List[Dict[str, Any]] = []
    for row in raw_rows:
        eff_ts = row.get("captured_at") or row.get("received_at")
        dt = _parse_iso(eff_ts)
        row["_effective_dt"] = dt
        row["_effective_ts"] = eff_ts
        if start_dt and (dt is None or dt < start_dt):
            continue
        if end_dt and (dt is None or dt > end_dt):
            continue
        filtered.append(row)

    filtered.sort(
        key=lambda r: (
            r["_effective_dt"] or datetime.min.replace(tzinfo=timezone.utc),
            r["record_id"],
        )
    )
    return filtered


def extract_features(
    db_path: str | Path,
    source: str = "real",
    location_id: Optional[str] = None,
    start_ts: Optional[str] = None,
    end_ts: Optional[str] = None,
    expected_interval_sec: int = 60,
    max_integration_gap_sec: int = 900,
) -> EnvironmentFeatures:
    notes: List[str] = []
    all_rows = load_readings(
        db_path=db_path,
        source=source,
        location_id=location_id,
        start_ts=start_ts,
        end_ts=end_ts,
        include_invalid=True,
    )
    valid_rows = [r for r in all_rows if str(r.get("quality_flag", "")).lower() != "invalid"]
    invalid_excluded = len(all_rows) - len(valid_rows)

    if invalid_excluded > 0:
        notes.append(f"Excluded {invalid_excluded} test records marked as 'invalid'.")
    if source != "real":
        notes.append(f"Current source is '{source}' (mock test data for verification only).")

    if not valid_rows:
        notes.append("No valid sensor records match the current filter.")
        return EnvironmentFeatures(
            source=source,
            location_id=location_id,
            total_rows_matched=len(all_rows),
            valid_records=0,
            invalid_excluded=invalid_excluded,
            outlier_count=0,
            start_time=None,
            end_time=None,
            span_hours=0.0,
            is_short_window=True,
            completeness_pct=0.0,
            temp_mean=None,
            temp_min=None,
            temp_max=None,
            day_temp_mean=None,
            night_temp_mean=None,
            humidity_mean=None,
            humidity_min=None,
            humidity_max=None,
            light_mean=None,
            light_max=None,
            lux_hours_proxy=None,
            soil_calibrated=False,
            soil_rel_mean=None,
            soil_raw_mean=None,
            latest_reading=None,
            notes=notes,
        )

    dts = [r["_effective_dt"] for r in valid_rows if r["_effective_dt"] is not None]
    start_dt = min(dts) if dts else None
    end_dt = max(dts) if dts else None
    span_hours = round((end_dt - start_dt).total_seconds() / 3600.0, 3) if (start_dt and end_dt) else 0.0
    is_short_window = span_hours < 24.0
    if is_short_window:
        notes.append(f"Observation span is {span_hours:.2f} hours (< 24h); recommendations and evaluations are preliminary.")

    if span_hours > 0 and expected_interval_sec > 0:
        expected_count = max(1.0, (span_hours * 3600.0) / expected_interval_sec + 1.0)
        completeness_pct = round(min(100.0, (len(valid_rows) / expected_count) * 100.0), 1)
    else:
        completeness_pct = 100.0 if len(valid_rows) == 1 else 0.0

    # Detect extreme readings outside reasonable indoor bounds and surface warnings
    temp_outliers: List[float] = []
    hum_outliers: List[float] = []

    temp_entries: List[tuple[Optional[datetime], float]] = []
    for r in valid_rows:
        if r.get("temperature_c") is not None:
            t = float(r["temperature_c"])
            if t < TEMP_REASONABLE_MIN or t > TEMP_REASONABLE_MAX:
                temp_outliers.append(t)
            temp_entries.append((r["_effective_dt"], t))

    temps = [t for _, t in temp_entries]

    day_temps: List[float] = []
    night_temps: List[float] = []
    for dt, t in temp_entries:
        if dt is not None:
            hk_hour = dt.astimezone(HK_TZ).hour
            if 7 <= hk_hour < 19:
                day_temps.append(t)
            else:
                night_temps.append(t)

    hums: List[float] = []
    for r in valid_rows:
        if r.get("humidity_pct") is not None:
            h = float(r["humidity_pct"])
            if h < HUMIDITY_REASONABLE_MIN or h > HUMIDITY_REASONABLE_MAX:
                hum_outliers.append(h)
            hums.append(h)

    outlier_count = len(temp_outliers) + len(hum_outliers)
    if temp_outliers:
        notes.append(
            f"Detected {len(temp_outliers)} extreme temperature readings (min {min(temp_outliers):.1f}°C, max {max(temp_outliers):.1f}°C), possibly due to brief sensor dropout or noise."
        )
    if hum_outliers:
        notes.append(
            f"Detected {len(hum_outliers)} extreme air humidity readings (min {min(hum_outliers):.1f}%, max {max(hum_outliers):.1f}%); check sensor stability."
        )

    lux_points = [
        (r["_effective_dt"], float(r["light_lux"]))
        for r in valid_rows
        if r.get("light_lux") is not None and r["_effective_dt"] is not None
    ]
    soil_rels = [float(r["soil_relative_pct"]) for r in valid_rows if r.get("soil_relative_pct") is not None]
    soil_raws = [float(r["soil_raw"]) for r in valid_rows if r.get("soil_raw") is not None]

    lux_hours_proxy: Optional[float] = None
    if len(lux_points) >= 2:
        total_lux_h = 0.0
        for (t1, l1), (t2, l2) in zip(lux_points[:-1], lux_points[1:]):
            dt_sec = (t2 - t1).total_seconds()
            if 0 < dt_sec <= max_integration_gap_sec:
                total_lux_h += 0.5 * (l1 + l2) * (dt_sec / 3600.0)
        lux_hours_proxy = round(total_lux_h, 2)
    elif len(lux_points) == 1:
        lux_hours_proxy = 0.0

    soil_calibrated = len(soil_rels) > 0
    if not soil_calibrated:
        if soil_raws:
            notes.append("Soil moisture only has uncalibrated raw readings (soil_raw) and no percentage conversion yet; check soil manually before watering.")
        else:
            notes.append("No soil moisture readings in the current window.")

    latest = {k: v for k, v in valid_rows[-1].items() if not k.startswith("_")}
    latest["effective_time"] = valid_rows[-1]["_effective_ts"]

    return EnvironmentFeatures(
        source=source,
        location_id=location_id,
        total_rows_matched=len(all_rows),
        valid_records=len(valid_rows),
        invalid_excluded=invalid_excluded,
        outlier_count=outlier_count,
        start_time=valid_rows[0]["_effective_ts"],
        end_time=valid_rows[-1]["_effective_ts"],
        span_hours=span_hours,
        is_short_window=is_short_window,
        completeness_pct=completeness_pct,
        temp_mean=round(sum(temps) / len(temps), 2) if temps else None,
        temp_min=round(min(temps), 2) if temps else None,
        temp_max=round(max(temps), 2) if temps else None,
        day_temp_mean=round(sum(day_temps) / len(day_temps), 2) if day_temps else None,
        night_temp_mean=round(sum(night_temps) / len(night_temps), 2) if night_temps else None,
        humidity_mean=round(sum(hums) / len(hums), 2) if hums else None,
        humidity_min=round(min(hums), 2) if hums else None,
        humidity_max=round(max(hums), 2) if hums else None,
        light_mean=round(sum(v for _, v in lux_points) / len(lux_points), 1) if lux_points else None,
        light_max=round(max(v for _, v in lux_points), 1) if lux_points else None,
        lux_hours_proxy=lux_hours_proxy,
        soil_calibrated=soil_calibrated,
        soil_rel_mean=round(sum(soil_rels) / len(soil_rels), 1) if soil_rels else None,
        soil_raw_mean=round(sum(soil_raws) / len(soil_raws), 1) if soil_raws else None,
        latest_reading=latest,
        notes=notes,
    )
