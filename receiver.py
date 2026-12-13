"""PlantMatch 本机接收器。运行 python receiver.py --test 可测试同一个 Flask 接口。"""
import argparse
import csv
from contextlib import closing
from datetime import datetime, timezone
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

def test_receiver():
    with (ROOT / "common" / "test_case.csv").open(encoding="utf-8-sig", newline="") as f:
        cases = {row["case_id"]: row for row in csv.DictReader(f)}
    with TemporaryDirectory() as folder:
        path = Path(folder) / "empty.sqlite3"
        client = create_app(path).test_client()  # 调用正式路由，使用单独的临时数据库
        previous = []
        for number in range(1, 15):
            case_id = f"TC{number:02}"
            case = cases[case_id]
            data = json.loads(case["request_body"])
            response = client.post("/api/v1/readings", json=data)
            with closing(sqlite3.connect(path)) as db:
                current = db.execute("SELECT * FROM readings ORDER BY record_id").fetchall()
            assert response.status_code == int(case["expected_http"]), (case_id, response.get_json())
            reply = response.get_json()
            assert reply["status"] == case["expected_status"], (case_id, reply)
            assert len(current)-len(previous) == int(case["预计新增行数"]), case_id
            assert current[:len(previous)] == previous, case_id
            if response.status_code == 201:
                assert current[-1][0] == reply["record_id"]
                assert current[-1][1:-1] == tuple(data[k] for k in FIELDS)
                assert datetime.fromisoformat(current[-1][-1]).utcoffset().total_seconds() == 0
            if case_id == "TC03":
                assert reply["record_id"] == current[0][0]
            print(f"{case_id}  {response.status_code} {reply['status']}  rows={len(current)}")
            previous = current
        # 用同一文件重新创建接收器，验证重启后仍能识别 TC01。
        reply = create_app(path).test_client().post("/api/v1/readings",
                    json=json.loads(cases["TC01"]["request_body"]))
        assert reply.status_code == 200 and reply.get_json()["record_id"] == previous[0][0]
        print("PASS: TC01-TC14 and restart check")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    if args.test:
        test_receiver()
    else:
        database = ROOT / "plantmatch.sqlite3"
        print("Database:", database, flush=True)
        create_app(database).run(host="0.0.0.0", port=5000)
