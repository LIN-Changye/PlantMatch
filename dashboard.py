from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
from flask import Flask, render_template_string, request

from backend.care_engine import generate_care_advice
from backend.feature_extraction import extract_features, list_locations, load_readings
from backend.recommendation import load_plant_database, recommend_plants

app = Flask(__name__)

ROOT_DIR = Path(__file__).resolve().parent
DB = Path(__file__).with_name("plantmatch.sqlite3")
PLANTS_CSV = next(
    (
        p
        for p in [
            ROOT_DIR / "plant_database.csv",
            ROOT_DIR / "data" / "plant_database.csv",
            ROOT_DIR / "data" / "plants" / "plant_database.csv",
            ROOT_DIR / "software_handoff" / "data" / "plant_database.csv",
        ]
        if p.exists()
    ),
    ROOT_DIR / "data" / "plants" / "plant_database.csv",
)

PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
{% if auto_refresh %}<meta http-equiv="refresh" content="3">{% endif %}
<title>PlantMatch · Monitoring, Recommendation &amp; Care</title>
<style>
body{background:#f4f5ed;color:#163f32;font:16px system-ui;margin:5vh auto;padding:0 5%;max-width:980px}
header{display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid #c7d3c6;padding-bottom:16px;gap:12px;flex-wrap:wrap}
b{font-size:24px}small,footer{color:#536e63}h1{margin:28px 0 8px;font-size:clamp(24px,4.5vw,36px)}h2{margin:28px 0 12px;font-size:20px}
main{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px;margin:20px 0}
section,aside,.card{padding:20px;background:white;border-radius:16px;box-shadow:0 1px 2px rgba(22,63,50,.05)}
strong{font-size:clamp(22px,4vw,34px);display:block;margin-top:8px}
aside{background:#194939;color:white;line-height:1.7}
.grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:14px}
.toolbar{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:16px 0;padding:14px;background:white;border-radius:14px}
select,button{padding:8px 12px;border-radius:10px;border:1px solid #b8c9b7;background:#f9fbf8;color:#163f32;font:inherit}
button{background:#194939;color:white;border:none;cursor:pointer}
.badge{display:inline-block;font-style:normal;background:#ffe6ac;color:#163f32;padding:4px 11px;border-radius:14px;font-size:13px}
.warn{background:#fff3cd;color:#664d03;padding:10px 14px;border-radius:12px;margin:10px 0;font-size:14px}
.rec-item{border-top:1px solid #e3ece2;padding-top:12px;margin-top:12px}
.rec-item:first-child{border-top:none;padding-top:0;margin-top:0}
ul{margin:6px 0 0 18px;padding:0;line-height:1.6}
footer{margin-top:26px;font-size:14px;line-height:1.6}
</style>
<header>
  <b>PlantMatch</b>
  <small>IERG4230 · {{ 'Auto-refresh every 3s' if auto_refresh else 'Auto-refresh paused (easier for selecting plants & viewing recommendations)' }}</small>
</header>

<form class="toolbar" method="get">
  <label>Source:
    <select name="source">
      <option value="real" {% if data_source=='real' %}selected{% endif %}>Real Telemetry (real)</option>
      <option value="mock" {% if data_source=='mock' %}selected{% endif %}>Mock Data (mock)</option>
    </select>
  </label>
  <label>Location:
    <select name="location_id">
      <option value="">All Locations</option>
      {% for loc in locations %}
      <option value="{{ loc }}" {% if location_id==loc %}selected{% endif %}>{{ loc }}</option>
      {% endfor %}
    </select>
  </label>
  {% if plants %}
  <label>Plant for Care:
    <select name="plant_id">
      {% for p in plants %}
      <option value="{{ p.plant_id }}" {% if selected_plant and selected_plant.plant_id==p.plant_id %}selected{% endif %}>{{ p.name_en or p.name_zh_hk }} ({{ p.plant_id }})</option>
      {% endfor %}
    </select>
  </label>
  {% endif %}
  <label><input type="checkbox" name="refresh" value="1" {% if auto_refresh %}checked{% endif %}> 3s Refresh</label>
  <button type="submit">Update View</button>
</form>

{% if r %}
  <h1>{{ title }}</h1>
  <p><em class="badge">{{ 'Mock Data' if r.source=='mock' else 'Real Telemetry' }}</em> {{ r.device_id }} · #{{ r.sequence_id }} · Location {{ r.location_id }}</p>
  <small>Received at {{ stamp }} HKT · Record {{ r.record_id }}{% if stale %} · No update for &gt; 30s{% endif %}</small>
  <main>
    {% for name,key,unit in fields %}
      <section>{{ name }}<strong>{{ r[key] if r[key]!=None else '—' }} <small>{{ unit }}</small></strong></section>
    {% endfor %}
  </main>
  <aside>{{ tip }}</aside>
{% else %}
  <h1>Waiting for First Upload</h1>
  <p>Please make sure dashboard.py and the Receiver's plantmatch.sqlite3 are in the same directory, and that records match the current filter.</p>
{% endif %}

<h2>Historical Window Features ({{ features.source }} · {{ features.location_id or 'All Locations' }})</h2>
<div class="card">
  <p>
    Valid Records: <b>{{ features.valid_records }}</b> ({{ features.invalid_excluded }} invalid excluded) ·
    Span: <b>{{ features.span_hours }}</b> hrs ({{ 'Short Window / Preliminary' if features.is_short_window else '≥24h Window' }}) ·
    Completeness: <b>{{ features.completeness_pct }}%</b>
  </p>
  {% if features.start_time and features.end_time %}
    <small>Window Range: {{ features.start_time }} to {{ features.end_time }}</small>
  {% endif %}
  <main>
    <section>Mean / Min / Max Temp<strong>{{ features.temp_mean if features.temp_mean!=None else '—' }} <small>°C</small></strong><small>{{ features.temp_min if features.temp_min!=None else '—' }} ~ {{ features.temp_max if features.temp_max!=None else '—' }} °C</small></section>
    <section>Mean Light / Proxy<strong>{{ features.light_mean if features.light_mean!=None else '—' }} <small>lx</small></strong><small>{{ features.lux_hours_proxy if features.lux_hours_proxy!=None else '—' }} lx·h</small></section>
    <section>Mean Air Humidity<strong>{{ features.humidity_mean if features.humidity_mean!=None else '—' }} <small>%</small></strong><small>{{ features.humidity_min if features.humidity_min!=None else '—' }} ~ {{ features.humidity_max if features.humidity_max!=None else '—' }} %</small></section>
    <section>Soil Status<strong>{{ ('%.1f%%' % features.soil_rel_mean) if features.soil_calibrated and features.soil_rel_mean!=None else 'Uncalibrated' }}</strong><small>{% if features.soil_raw_mean!=None %}Raw ADC Mean {{ features.soil_raw_mean }}{% else %}No soil readings{% endif %}</small></section>
  </main>
  {% for note in features.notes %}
    <div class="warn">{{ note }}</div>
  {% endfor %}
</div>

<div class="grid2">
  <div class="card">
    <h2>Recommended Plants (Top 3)</h2>
    {% if rec.top_k %}
      {% for item in rec.top_k %}
        <div class="rec-item">
          <b>#{{ loop.index }} {{ item.name_en or item.name_zh_hk }}</b> <small>({{ item.name_zh_hk }}) · Score {{ item.score }}</small>
          <div><small>Dimensions: {{ ', '.join(item.dimensions_used) }} · Ref: {{ item.reference_id }}</small></div>
          <ul>
            {% for reason in item.reasons %}<li>{{ reason }}</li>{% endfor %}
          </ul>
          {% for risk in item.risks %}<div class="warn">{{ risk }}</div>{% endfor %}
        </div>
      {% endfor %}
    {% else %}
      <p><small>Fewer than 2 active evaluation dimensions or insufficient valid data; ranked scores are withheld.</small></p>
    {% endif %}
  </div>

  <div class="card">
    <h2>Care Advice for Selected Plant</h2>
    {% if advice %}
      <p><b>{{ selected_plant.name_en or advice.name_zh_hk }}</b> · <span class="badge">{{ advice.overall_status }}</span></p>
      {% for al in advice.alerts %}<div class="warn">{{ al }}</div>{% endfor %}
      <ul>
        <li><b>Watering:</b> {{ advice.watering_advice }}</li>
        <li><b>Lighting:</b> {{ advice.lighting_advice }}</li>
        <li><b>Temperature:</b> {{ advice.temperature_advice }}</li>
        <li><b>Humidity:</b> {{ advice.humidity_advice }}</li>
        <li><b>Growing Notes:</b> {{ advice.season_and_note }}</li>
      </ul>
    {% else %}
      <p><small>Plant database not found ({{ plants_path }}).</small></p>
    {% endif %}
  </div>
</div>

<footer>Soil readings are raw values and not yet calibrated. Short-window (&lt;24h) results are preliminary only; real and mock data are isolated by source.</footer>
</html>"""


@app.get("/")
def home():
    data_source = request.args.get("source", "real")
    if data_source not in {"real", "mock"}:
        data_source = "real"
    location_id = request.args.get("location_id") or None
    auto_refresh = request.args.get("refresh") == "1"

    row = None
    if DB.exists():
        with closing(sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            if location_id:
                row = db.execute(
                    "SELECT * FROM readings WHERE source = ? AND location_id = ? ORDER BY record_id DESC LIMIT 1",
                    (data_source, location_id),
                ).fetchone()
            else:
                row = db.execute(
                    "SELECT * FROM readings WHERE source = ? ORDER BY record_id DESC LIMIT 1",
                    (data_source,),
                ).fetchone()

    features = extract_features(db_path=DB, source=data_source, location_id=location_id)
    plants = load_plant_database(PLANTS_CSV)
    rec = recommend_plants(features=features, plants=plants, top_k=3)

    selected_plant = None
    if plants:
        req_pid = request.args.get("plant_id")
        if req_pid:
            selected_plant = next((p for p in plants if p.plant_id == req_pid), None)
        if selected_plant is None and rec["top_k"]:
            top1_id = rec["top_k"][0]["plant_id"]
            selected_plant = next((p for p in plants if p.plant_id == top1_id), None)
        if selected_plant is None:
            selected_plant = plants[0]

    advice = generate_care_advice(plant=selected_plant, features=features) if selected_plant else None
    locations = list_locations(DB, source=data_source)

    if not row:
        return render_template_string(
            PAGE,
            r=None,
            data_source=data_source,
            location_id=location_id or "",
            locations=locations,
            plants=plants,
            selected_plant=selected_plant,
            features=features,
            rec=rec,
            advice=advice,
            plants_path=str(PLANTS_CSV),
            auto_refresh=auto_refresh,
        )

    t = datetime.fromisoformat(row["received_at"])
    stale = (datetime.now(timezone.utc) - t).total_seconds() > 30
    title = "Latest Environment Reading"
    tip = "Check soil moisture before watering."
    if row["device_id"] == "esp_probe":
        title, tip = (
            "ESP Boot Probe Logged",
            "This record came from a standalone ESP probe. Once SW66 is connected, watch for increasing sequence numbers from node_01.",
        )
    elif stale:
        tip = "Showing historical data; please check whether the serial link is still uploading new readings."
    elif row["source"] == "mock":
        tip = (
            "Mock Demo · "
            + (
                "Light is below the 500 lx demo threshold; try moving closer to a window."
                if row["light_lux"] is not None and row["light_lux"] < 500
                else "Please check soil moisture."
            )
            + " Demo rule notice only."
        )

    fields = [
        ("Temperature", "temperature_c", "°C"),
        ("Air Humidity", "humidity_pct", "%"),
        ("Light", "light_lux", "lx"),
        ("Soil Reading", "soil_raw", "ADC"),
    ]
    return render_template_string(
        PAGE,
        r=row,
        stamp=t.astimezone(timezone(timedelta(hours=8))).strftime("%m-%d %H:%M:%S"),
        stale=stale,
        title=title,
        tip=tip,
        fields=fields,
        data_source=data_source,
        location_id=location_id or "",
        locations=locations,
        plants=plants,
        selected_plant=selected_plant,
        features=features,
        rec=rec,
        advice=advice,
        plants_path=str(PLANTS_CSV),
        auto_refresh=auto_refresh,
    )


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5001)
