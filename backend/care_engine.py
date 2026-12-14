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
    "evenly_moist": "保持均勻微潤（盆底須排水通暢）",
    "surface_dry": "待表土乾再澆透（倒走托盤積水）",
    "partly_dry": "待盆土進一步變乾再澆（避免長期積水）",
    "moderate": "中等水分需求，需手查盆土乾濕",
}

HUMIDITY_LABELS = {
    "ordinary_indoor": "一般室內濕度即可",
    "prefers_humid": "喜濕潤空氣",
    "avoid_dry_air": "留意避免持續乾風",
    "dry_air_tolerant": "耐乾燥空氣",
    "prefers_drier_air": "偏好較乾空氣，注意通風",
    "avoid_hot_humid": "留意高溫高濕同時出現會抑制生長",
    "humid_tolerant": "可耐濕熱",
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

    rule_desc = WATER_RULE_LABELS.get(plant.soil_water_rule, plant.soil_water_rule or "需手查盆土")

    if features.valid_records == 0:
        return CareAdvice(
            plant_id=plant.plant_id,
            name_zh_hk=plant.name_zh_hk,
            overall_status="資料不足",
            watering_advice=f"目前無有效感測資料；該植物澆水規則為「{rule_desc}」，建議人工手查盆土。",
            lighting_advice=f"目前無有效光照資料；可用窗光選項：{', '.join(plant.light_options) or '未註明'}。",
            temperature_advice="目前無有效溫度資料。",
            humidity_advice=f"空氣濕度參考：{HUMIDITY_LABELS.get(plant.air_humidity_preference, plant.air_humidity_preference or '未註明')}。",
            season_and_note=plant.care_note_zh or "無額外提示。",
            alerts=["目前所選條件下無有效讀數。"],
            notes=features.notes,
        )

    if features.is_short_window:
        notes.append(f"目前基於 {features.span_hours:.2f} 小時短時窗資料產生建議。")

    # 1. 澆水建議（未校準土壤不輸出百分比）
    if not features.soil_calibrated:
        raw_txt = f"（目前 soil_raw 均值 {features.soil_raw_mean:.0f}）" if features.soil_raw_mean is not None else ""
        watering = f"土壤感測尚未完成校準{raw_txt}，不輸出百分比；請依「{rule_desc}」人工觸摸表土／盆土判斷是否澆水。"
        notes.append("土壤尚未完成校準，已改為人工檢查提示。")
    else:
        rel = features.soil_rel_mean
        assert rel is not None
        watering = f"近期校準相對土壤濕度均值 {rel:.1f}%；請結合「{rule_desc}」及手查盆土確認實際乾濕。"

    # 2. 光照建議（夜間低照不判補光；觀賞類注意直射時長限制）
    latest = features.latest_reading or {}
    latest_lux = latest.get("light_lux")
    latest_ts = latest.get("effective_time")
    is_night = _is_hk_night(latest_ts)
    mean_lux = features.light_mean
    opts_str = " / ".join(plant.light_options) if plant.light_options else "未註明"

    if mean_lux is None:
        lighting = f"目前無有效光照讀數；可用窗光選項：{opts_str}。"
    elif is_night and (latest_lux is not None and float(latest_lux) < 50):
        lighting = (
            f"最新讀數處於香港夜間時段（{float(latest_lux):.0f} lux），屬正常晝夜變化，不直接判為需補光；"
            f"視窗內日照積分代理值為 {features.lux_hours_proxy or 0:.1f} lux·h（僅供參考，不等同 DLI）。可用窗光：{opts_str}。"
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
            lighting = f"近期均照 {mean_lux:.0f} lux 偏弱（窗光選項：{opts_str}），建議移至較明亮窗位或留意補光時長。"
            alerts.append("光照偏弱：建議調整窗位或補光。")
        elif "sunny" not in plant.light_options and "part_sun" not in plant.light_options and mean_lux > max_opt:
            lighting = f"近期均照 {mean_lux:.0f} lux 高於散射光常見上限（窗光選項：{opts_str}），建議避免直射強光。"
            alerts.append("光照偏強：留意遮陰防曬。")
        else:
            extra_sun = "（觀賞植物若選日照窗位需留意每日直射時長限制）" if plant.category == "ornamental" else ""
            lighting = f"近期均照 {mean_lux:.0f} lux、累計代理 {features.lux_hours_proxy or 0:.1f} lux·h，與窗光選項（{opts_str}）大致相符{extra_sun}。"

    # 3. 溫度建議
    if features.temp_mean is None:
        temperature = f"目前無有效溫度讀數（植物溫度偏好：{plant.temp_preference or '未註明'}）。"
    else:
        if plant.temp_growth_min_c is not None or plant.temp_growth_max_c is not None:
            t_min = plant.temp_growth_min_c
            t_max = plant.temp_growth_max_c
            rng = f"{t_min if t_min is not None else '?'}–{t_max if t_max is not None else '?'}°C"
            if t_min is not None and features.temp_mean < t_min:
                temperature = f"近期均溫 {features.temp_mean:.1f}°C 低於生長適溫下限（{rng}），建議留意保暖或移至較暖位置。"
                alerts.append("溫度低於適溫下限。")
            elif t_max is not None and features.temp_mean > t_max:
                temperature = f"近期均溫 {features.temp_mean:.1f}°C 高於生長適溫上限（{rng}），建議加強通風散熱。"
                alerts.append("溫度高於適溫上限。")
            else:
                temperature = f"近期均溫 {features.temp_mean:.1f}°C（最低 {features.temp_min:.1f}°C／最高 {features.temp_max:.1f}°C），落在生長適溫（{rng}）內。"
        else:
            parts = [f"近期均溫 {features.temp_mean:.1f}°C（偏好：{plant.temp_preference or '未註明'}）"]
            if plant.temp_day_target_c is not None and features.day_temp_mean is not None:
                parts.append(f"日間均溫 {features.day_temp_mean:.1f}°C（參考 {plant.temp_day_target_c:.1f}°C）")
            if plant.temp_night_target_c is not None and features.night_temp_mean is not None:
                parts.append(f"夜間均溫 {features.night_temp_mean:.1f}°C（參考 {plant.temp_night_target_c:.1f}°C）")
            temperature = "；".join(parts) + "。"

    # 4. 空氣濕度建議
    rh_label = HUMIDITY_LABELS.get(plant.air_humidity_preference, plant.air_humidity_preference or "未指定特殊濕度要求")
    if features.humidity_mean is None:
        humidity = f"目前無有效空氣濕度讀數；植物濕度提示：{rh_label}。"
    else:
        humidity = f"近期平均空氣濕度 {features.humidity_mean:.1f}%；植物濕度提示：{rh_label}。"
        if plant.air_humidity_preference == "avoid_hot_humid" and features.temp_mean is not None and features.temp_mean >= 28.0 and features.humidity_mean >= 75.0:
            alerts.append("高溫高濕同時出現，注意通風降溫。")

    season_parts = []
    if plant.hk_start_window:
        season_parts.append(f"香港開種／入手提示：{plant.hk_start_window}")
    if plant.propagation:
        season_parts.append(f"繁殖方式：{plant.propagation}")
    if plant.care_note_zh:
        season_parts.append(plant.care_note_zh)
    season_and_note = " ｜ ".join(season_parts) if season_parts else "無額外備註。"

    overall = "需留意調整" if alerts else "環境大致合適"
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
