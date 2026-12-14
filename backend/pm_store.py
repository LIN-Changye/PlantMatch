from contextlib import closing
from datetime import datetime, timezone, timedelta
import json
import math
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from flask import Flask, jsonify, request

ROOT = Path(__file__).resolve().parent
KEY = ("source", "device_id", "run_id", "sequence_id")
SENSORS = ("temperature_c", "humidity_pct", "light_lux", "soil_raw", "soil_relative_pct")
FIELDS = ("schema_version", "source", "device_id", "location_id", "run_id", "sequence_id",
          "captured_at", *SENSORS, "lamp_status", "quality_flag")
CREATE = """
CREATE TABLE IF NOT EXISTS readings (
    record_id INTEGER PRIMARY KEY,
    schema_version TEXT NOT NULL, source TEXT NOT NULL, device_id TEXT NOT NULL,
    location_id TEXT NOT NULL, run_id TEXT NOT NULL, sequence_id INTEGER NOT NULL,
    captured_at TEXT, temperature_c REAL, humidity_pct REAL, light_lux REAL,
    soil_raw INTEGER, soil_relative_pct REAL, lamp_status INTEGER, quality_flag TEXT NOT NULL,
    received_at TEXT NOT NULL, UNIQUE(source, device_id, run_id, sequence_id)
)"""

def validate(data):
    if not isinstance(data, dict) or set(data) != set(FIELDS):
        raise ValueError("Expected a JSON object with the 14 v1.0 fields")
    if data["schema_version"] != "1.0" or data["source"] not in ("mock", "real"):
        raise ValueError("Invalid schema_version or source")
    for name in ("device_id", "location_id", "run_id"):
        if not isinstance(data[name], str) or not data[name].strip():
            raise ValueError(f"{name} requires a non-empty string")
    for name in ("sequence_id", "soil_raw"):
        value = data[name]
        if name == "soil_raw" and value is None:
            continue
        if type(value) is not int or not 0 <= value <= 2**63-1:
            raise ValueError(f"{name} requires a non-negative SQLite integer")
    for name in SENSORS:
        value = data[name]
        if value is None:
            continue
        if type(value) not in (float, int) or not math.isfinite(value):
            raise ValueError(f"{name} requires a finite number")
        if name in ("humidity_pct", "soil_relative_pct") and not 0 <= value <= 100:
            raise ValueError(f"{name} must be between 0 and 100")
        if name == "light_lux" and value < 0:
            raise ValueError("light_lux must be non-negative")
    if data["lamp_status"] is not None and type(data["lamp_status"]) is not bool:
        raise ValueError("lamp_status requires true, false or null")
    stamp = data["captured_at"]
    if stamp is not None:
        if not isinstance(stamp, str) or datetime.fromisoformat(stamp.replace("Z", "+00:00")).tzinfo is None:
            raise ValueError("captured_at requires a timestamp with timezone or null")
    valid = sum(data[field] is not None for field in SENSORS)
    flag = "ok" if valid == len(SENSORS) else "partial" if valid else "invalid"
    if data["quality_flag"] != flag:
        raise ValueError(f"quality_flag should be {flag}")

def create_app(path):
    app = Flask(__name__)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(CREATE)

    @app.post("/api/v1/readings")
    def receive():
        data = request.get_json(silent=True)
        try:
            validate(data)
            if data['run_id'].startswith('room2_') and 'X-PM-Age-Ms' in request.headers:
                age = int(request.headers['X-PM-Age-Ms'])
                if not 0 <= age < 2**32:
                    raise ValueError("Bad sample age")
                data["captured_at"] = (datetime.now(timezone.utc)-timedelta(milliseconds=age)).isoformat()
        except (ValueError, OverflowError) as exc:
            return jsonify(status="error", error=str(exc)), 400
        values = tuple(data[name] for name in FIELDS)
        try:
            with closing(sqlite3.connect(path)) as db, db:
                db.row_factory = sqlite3.Row
                db.execute("BEGIN IMMEDIATE")  # 同时到达的两次上传依次检查、写入
                old = db.execute("""SELECT * FROM readings WHERE source=? AND device_id=?
                                    AND run_id=? AND sequence_id=?""",
                                 tuple(data[name] for name in KEY)).fetchone()
                if old:
                    if data['run_id'].startswith('room2_') and 'X-PM-Age-Ms' in request.headers:
                        data['captured_at']=old['captured_at']
                        values=tuple(data[k] for k in FIELDS)
                    if tuple(old[name] for name in FIELDS) != values:
                        return jsonify(status="error", error="record key reused with different data"), 400
                    return jsonify(status="duplicate", record_id=old["record_id"]), 200
                columns = (*FIELDS, "received_at")
                marks = ",".join("?" for _ in columns)
                now = datetime.now(timezone.utc).isoformat()
                row = db.execute(f"INSERT INTO readings ({','.join(columns)}) VALUES ({marks})",
                                 (*values, now))
                record_id = row.lastrowid
        except sqlite3.Error:
            app.logger.exception("SQLite storage error")
            return jsonify(status="error", error="storage unavailable"), 503
        return jsonify(status="created", record_id=record_id), 201
    return app

