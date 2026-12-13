"""在本机启动临时接收器，运行 test_case.csv 的前三例；保留 SQLite 文件供查看。"""
import csv
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from tempfile import mkstemp
from threading import Thread
from urllib.request import Request, build_opener, ProxyHandler
from wsgiref.simple_server import make_server
import os

def main():
    folder = Path(__file__).resolve().parent
    with (folder / "test_case.csv").open(encoding="utf-8-sig", newline="") as f:
        cases = {row["case_id"]: row for row in csv.DictReader(f)}

    fd, name = mkstemp(prefix="plantmatch_test_", suffix=".sqlite3", dir=folder)
    os.close(fd)
    with sqlite3.connect(name) as db:
        db.execute("""CREATE TABLE readings (
            record_id INTEGER PRIMARY KEY, source TEXT, device_id TEXT, run_id TEXT,
            sequence_id INTEGER, payload TEXT NOT NULL, received_at TEXT NOT NULL,
            UNIQUE(source, device_id, run_id, sequence_id))""")
    print("Test database:", name, flush=True)

    def receive(env, start):
        if env["REQUEST_METHOD"] != "POST" or env["PATH_INFO"] != "/api/v1/readings":
            start("404 Not Found", [])
            return [b""]
        try:
            raw = env["wsgi.input"].read(int(env.get("CONTENT_LENGTH") or 0))
            data = json.loads(raw)
            key = tuple(data[k] for k in ("source", "device_id", "run_id", "sequence_id"))
            body = json.dumps(data, sort_keys=True)
            with sqlite3.connect(name) as conn:
                conn.execute("BEGIN IMMEDIATE")
                old = conn.execute("""SELECT record_id,payload FROM readings
                    WHERE source=? AND device_id=? AND run_id=? AND sequence_id=?""", key).fetchone()
                if old:
                    if old[1] != body:
                        raise ValueError("key reused with different data")
                    code, status, rid = "200 OK", "duplicate", old[0]
                else:
                    now = datetime.now(timezone.utc).isoformat()
                    rid = conn.execute("INSERT INTO readings VALUES(NULL,?,?,?,?,?,?)",
                                       (*key, body, now)).lastrowid
                    code, status = "201 Created", "created"
            reply = {"status": status, "record_id": rid}
        except (ValueError, KeyError, TypeError) as err:
            code, reply = "400 Bad Request", {"status": "error", "error": str(err)}
        start(code, [("Content-Type", "application/json")])
        return [json.dumps(reply).encode()]

    def snapshot():
        with sqlite3.connect(name) as conn:
            return conn.execute("SELECT record_id,payload,received_at FROM readings ORDER BY record_id").fetchall()

    assert not snapshot()
    print("Start: 0 rows", flush=True)
    with make_server("127.0.0.1", 0, receive) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        url = f"http://127.0.0.1:{server.server_port}/api/v1/readings"
        client = build_opener(ProxyHandler({}))
        try:
            for number, case_id in enumerate(("TC01", "TC02", "TC03"), start=1):
                case = cases[case_id]
                before = snapshot()
                req = Request(url, data=case["request_body"].encode(),
                              headers={"Content-Type": "application/json"})
                with client.open(req, timeout=5) as response:
                    reply = json.load(response)
                    code = response.status
                after = snapshot()
                assert code == int(case["expected_http"]) and reply["status"] == case["expected_status"], reply
                assert len(after)-len(before) == int(case["预计新增行数"])
                if number < 3:
                    rid, saved, timestamp = after[-1]
                    assert rid == reply["record_id"] and json.loads(saved) == json.loads(case["request_body"])
                    assert datetime.fromisoformat(timestamp).utcoffset().total_seconds() == 0
                else:
                    assert after == before and reply["record_id"] == after[0][0]
                print(f'{case_id}  {code} {reply["status"]}  id={reply["record_id"]}  rows={len(after)}')
        finally:
            server.shutdown()
            worker.join()
    print("PASS: 3 cases, 2 saved rows.")

if __name__ == "__main__":
    main()
