from __future__ import annotations

import csv
import json
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from backend.feature_extraction import EnvironmentFeatures


@dataclass
class PlantSpec:
    plant_id: str
    name_zh_hk: str
    name_en: str
    scientific_name: str
    category: str
    temp_preference: str
    temp_growth_min_c: Optional[float]
    temp_growth_max_c: Optional[float]
    temp_day_target_c: Optional[float]
    temp_night_target_c: Optional[float]
    light_options: List[str]
    soil_water_rule: str
    air_humidity_preference: str
    hk_start_window: str
    propagation: str
    care_note_zh: str
    reference_id: str


@dataclass
class PlantRecommendation:
    plant_id: str
    name_zh_hk: str
    name_en: str
    scientific_name: str
    category: str
    eligible: bool
    score: Optional[float]
    dimensions_used: List[str]
    reasons: List[str]
    risks: List[str]
    care_note_zh: str
    reference_id: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _to_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    s = str(val).strip()
    if s == "" or s.lower() in {"na", "n/a", "null", "none", "nan", "-"}:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _split_pipe(val: Any) -> List[str]:
    if val is None:
        return []
    return [part.strip() for part in str(val).split("|") if part.strip()]


def load_plant_database(plants_path: str | Path = "data/plant_database.csv") -> List[PlantSpec]:
    base = Path(plants_path)
    if not base.exists():
        for fallback in [
            Path("plant_database.csv"),
            Path("data/plant_database.csv"),
            Path("data/plants/plant_database.csv"),
            Path("software_handoff/data/plant_database.csv"),
        ]:
            if fallback.exists():
                base = fallback
                break
    if not base.exists():
        return []

    records: List[Dict[str, Any]] = []
    if base.is_dir():
        files = sorted(base.glob("*.csv")) + sorted(base.glob("*.json"))
    else:
        files = [base]

    for fp in files:
        if fp.suffix.lower() == ".csv":
            with fp.open("r", encoding="utf-8-sig", newline="") as f:
                records.extend(list(csv.DictReader(f)))
        elif fp.suffix.lower() == ".json":
            data = json.loads(fp.read_text(encoding="utf-8"))
            if isinstance(data, list):
                records.extend(data)

    specs: List[PlantSpec] = []
    for r in records:
        pid = str(r.get("plant_id") or "").strip()
        if not pid:
            continue
        specs.append(
            PlantSpec(
                plant_id=pid,
                name_zh_hk=str(r.get("name_zh_hk") or pid).strip(),
                name_en=str(r.get("name_en") or "").strip(),
                scientific_name=str(r.get("scientific_name") or "").strip(),
                category=str(r.get("category") or "").strip(),
                temp_preference=str(r.get("temp_preference") or "").strip(),
                temp_growth_min_c=_to_float(r.get("temp_growth_min_c")),
                temp_growth_max_c=_to_float(r.get("temp_growth_max_c")),
                temp_day_target_c=_to_float(r.get("temp_day_target_c")),
                temp_night_target_c=_to_float(r.get("temp_night_target_c")),
                light_options=_split_pipe(r.get("light_options")),
                soil_water_rule=str(r.get("soil_water_rule") or "").strip(),
                air_humidity_preference=str(r.get("air_humidity_preference") or "").strip(),
                hk_start_window=str(r.get("hk_start_window") or "").strip(),
                propagation=str(r.get("propagation") or "").strip(),
                care_note_zh=str(r.get("care_note_zh") or "").strip(),
                reference_id=str(r.get("reference_id") or "").strip(),
            )
        )
    return specs


def _score_temp_window(val: float, low: Optional[float], high: Optional[float], tol: float = 2.0) -> Optional[float]:
    if low is None and high is None:
        return None
    if low is not None and high is not None:
        if low <= val <= high:
            return 1.0
        if (low - tol) <= val <= (high + tol):
            return 0.5
        return 0.0
    if low is not None:
        if val >= low:
            return 1.0
        if val >= low - tol:
            return 0.5
        return 0.0
    assert high is not None
    if val <= high:
        return 1.0
    if val <= high + tol:
        return 0.5
    return 0.0


def _score_single_option(lux: float, opt: str) -> float:
    if opt == "low_indirect":
        if 269.0 <= lux <= 807.0:
            return 1.0
        if 100.0 <= lux < 269.0 or 807.0 < lux <= 1500.0:
            return 0.5
        return 0.0
    if opt == "medium_indirect":
        if 807.0 <= lux <= 2153.0:
            return 1.0
        if 400.0 <= lux < 807.0 or 2153.0 < lux <= 4000.0:
            return 0.5
        return 0.0
    if opt == "bright_indirect":
        if lux >= 2153.0:
            return 1.0
        if 1200.0 <= lux < 2153.0:
            return 0.5
        return 0.0
    if opt == "part_sun":
        if lux >= 2000.0:
            return 1.0
        if 800.0 <= lux < 2000.0:
            return 0.5
        return 0.0
    if opt == "sunny":
        if lux >= 4000.0:
            return 1.0
        if 1500.0 <= lux < 4000.0:
            return 0.5
        return 0.0
    return 0.0


def _score_light_options(features: EnvironmentFeatures, plant: PlantSpec) -> Tuple[Optional[float], str]:
    if features.light_mean is None or not plant.light_options:
        return None, ""
    lux = features.light_mean
    best_score = max(_score_single_option(lux, opt) for opt in plant.light_options)
    opts_txt = " / ".join(plant.light_options)
    if best_score >= 1.0:
        return 1.0, f"Mean light {lux:.0f} lux matches available window options ({opts_txt})."
    if best_score >= 0.5:
        return 0.5, f"Mean light {lux:.0f} lux is close to available window options ({opts_txt}); fine-tune with exposure duration."
    return 0.0, f"Mean light {lux:.0f} lux differs noticeably from available window options ({opts_txt})."


def _score_humidity(features: EnvironmentFeatures, plant: PlantSpec) -> Tuple[Optional[float], str]:
    rh = features.humidity_mean
    pref = plant.air_humidity_preference
    if rh is None or not pref:
        return None, ""

    if pref == "ordinary_indoor":
        if 35.0 <= rh <= 75.0:
            return 1.0, f"Mean air humidity {rh:.1f}% is within a typical indoor comfort range."
        return 0.5, f"Mean air humidity {rh:.1f}% is slightly outside a typical indoor range."
    if pref == "prefers_humid":
        if rh >= 60.0:
            return 1.0, f"Mean air humidity {rh:.1f}% fits a humid-air preference."
        if rh >= 45.0:
            return 0.5, f"Mean air humidity {rh:.1f}% is moderate; consider local humidity support for humid-loving plants."
        return 0.0, f"Mean air humidity {rh:.1f}% is dry for plants that prefer humid air."
    if pref == "avoid_dry_air":
        if rh >= 45.0:
            return 1.0, f"Mean air humidity {rh:.1f}% is acceptable for avoiding dry-air stress."
        return 0.5, f"Mean air humidity {rh:.1f}% is relatively low; avoid dry drafts."
    if pref == "dry_air_tolerant":
        return 1.0, f"Tolerates dry air; current mean air humidity is {rh:.1f}%."
    if pref == "prefers_drier_air":
        if rh <= 65.0:
            return 1.0, f"Mean air humidity {rh:.1f}% fits a preference for drier air."
        return 0.5, f"Mean air humidity {rh:.1f}% is on the higher side; keep airflow adequate."
    if pref == "humid_tolerant":
        return 1.0, f"Tolerates warm/humid air; current mean air humidity is {rh:.1f}%."
    if pref == "avoid_hot_humid":
        if features.temp_mean is not None and features.temp_mean >= 28.0 and rh >= 75.0:
            return 0.0, f"High temperature ({features.temp_mean:.1f}°C) and high humidity ({rh:.1f}%) co-occur, which may suppress growth."
        temp_txt = f"{features.temp_mean:.1f}" if features.temp_mean is not None else "-"
        return 0.5, f"No pronounced hot-and-humid overlap observed (mean temp {temp_txt}°C, mean RH {rh:.1f}%)."

    return None, ""


def recommend_plants(
    features: EnvironmentFeatures,
    plants: List[PlantSpec],
    top_k: int = 3,
) -> Dict[str, Any]:
    evaluated: List[PlantRecommendation] = []
    insufficient_data: List[PlantRecommendation] = []

    for p in plants:
        scores: List[float] = []
        dims: List[str] = []
        reasons: List[str] = []
        risks: List[str] = []

        # 1. Temperature dimension
        t_score: Optional[float] = None
        if features.temp_mean is not None and (p.temp_growth_min_c is not None or p.temp_growth_max_c is not None):
            t_score = _score_temp_window(features.temp_mean, p.temp_growth_min_c, p.temp_growth_max_c, tol=2.0)
            if t_score is not None:
                rng = f"{p.temp_growth_min_c if p.temp_growth_min_c is not None else '?'}–{p.temp_growth_max_c if p.temp_growth_max_c is not None else '?'}°C"
                if t_score >= 1.0:
                    reasons.append(f"Mean temperature {features.temp_mean:.1f}°C is within the growth range ({rng}).")
                elif t_score >= 0.5:
                    reasons.append(f"Mean temperature {features.temp_mean:.1f}°C is near the edge of the growth range ({rng}).")
                else:
                    reasons.append(f"Mean temperature {features.temp_mean:.1f}°C is outside the growth range ({rng}).")
        else:
            sub_t: List[float] = []
            if features.day_temp_mean is not None and p.temp_day_target_c is not None:
                s_day = _score_temp_window(features.day_temp_mean, p.temp_day_target_c - 2.5, p.temp_day_target_c + 2.5, tol=2.0)
                if s_day is not None:
                    sub_t.append(s_day)
                    reasons.append(f"Daytime mean temperature {features.day_temp_mean:.1f}°C is close to daytime target {p.temp_day_target_c:.1f}°C.")
            if features.night_temp_mean is not None and p.temp_night_target_c is not None:
                s_night = _score_temp_window(features.night_temp_mean, p.temp_night_target_c - 2.5, p.temp_night_target_c + 2.5, tol=2.0)
                if s_night is not None:
                    sub_t.append(s_night)
                    reasons.append(f"Nighttime mean temperature {features.night_temp_mean:.1f}°C is close to nighttime target {p.temp_night_target_c:.1f}°C.")
            if sub_t:
                t_score = round(sum(sub_t) / len(sub_t), 2)

        if t_score is not None:
            scores.append(t_score)
            dims.append("temperature")

        if p.temp_growth_max_c is not None and features.temp_max is not None and features.temp_max > p.temp_growth_max_c + 3.0:
            risks.append(f"High-temperature deviation risk: max temp {features.temp_max:.1f}°C exceeds growth max {p.temp_growth_max_c:.1f}°C by >3°C.")
        if p.temp_growth_min_c is not None and features.temp_min is not None and features.temp_min < p.temp_growth_min_c - 3.0:
            risks.append(f"Low-temperature deviation risk: min temp {features.temp_min:.1f}°C is below growth min {p.temp_growth_min_c:.1f}°C by >3°C.")
        if p.air_humidity_preference == "avoid_hot_humid" and features.temp_mean is not None and features.humidity_mean is not None:
            if features.temp_mean >= 28.0 and features.humidity_mean >= 75.0:
                risks.append("Hot-and-humid risk: concurrent high temperature and high humidity may suppress growth.")

        # 2. Light dimension
        l_score, l_reason = _score_light_options(features, p)
        if l_score is not None:
            scores.append(l_score)
            dims.append("light")
            reasons.append(l_reason)

        # 3. Humidity dimension
        h_score, h_reason = _score_humidity(features, p)
        if h_score is not None:
            scores.append(h_score)
            dims.append("humidity")
            reasons.append(h_reason)

        if features.is_short_window:
            risks.append(f"Short-window note: only {features.span_hours:.2f} hours of data; preliminary suitability estimate only.")

        if len(dims) < 2:
            insufficient_data.append(
                PlantRecommendation(
                    plant_id=p.plant_id,
                    name_zh_hk=p.name_zh_hk,
                    name_en=p.name_en,
                    scientific_name=p.scientific_name,
                    category=p.category,
                    eligible=False,
                    score=None,
                    dimensions_used=dims,
                    reasons=reasons or [f"Fewer than 2 active evaluation dimensions (only qualitative temp '{p.temp_preference or 'none'}'); score withheld."],
                    risks=risks,
                    care_note_zh=p.care_note_zh,
                    reference_id=p.reference_id,
                )
            )
            continue

        final_score = round((sum(scores) / len(scores)) * 100.0, 1)
        evaluated.append(
            PlantRecommendation(
                plant_id=p.plant_id,
                name_zh_hk=p.name_zh_hk,
                name_en=p.name_en,
                scientific_name=p.scientific_name,
                category=p.category,
                eligible=True,
                score=final_score,
                dimensions_used=dims,
                reasons=reasons,
                risks=risks,
                care_note_zh=p.care_note_zh,
                reference_id=p.reference_id,
            )
        )

    evaluated.sort(key=lambda x: (-x.score, len(x.risks), x.plant_id))

    return {
        "top_k": [item.to_dict() for item in evaluated[:top_k]],
        "all_eligible": [item.to_dict() for item in evaluated],
        "insufficient_data": [item.to_dict() for item in insufficient_data],
        "meta": {
            "source": features.source,
            "location_id": features.location_id,
            "valid_records": features.valid_records,
            "span_hours": features.span_hours,
            "is_short_window": features.is_short_window,
            "soil_used_for_ranking": False,
        },
    }
