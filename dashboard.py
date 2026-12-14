from contextlib import closing
from pathlib import Path
import sqlite3
from datetime import datetime, timezone, timedelta
from flask import Flask, render_template_string

app = Flask(__name__)
DB = Path(__file__).with_name("plantmatch.sqlite3")
PAGE = """<!doctype html><html lang="zh-HK"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="refresh" content="3">
<title>PlantMatch · 监测</title>
<style>
body{background:#f4f5ed;color:#163f32;font:16px system-ui;margin:8vh auto;padding:0 5%;max-width:860px}
header{display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid #c7d3c6;padding-bottom:18px}
b{font-size:24px}small,footer{color:#536e63}h1{margin:40px 0 8px;font-size:clamp(26px,5vw,40px)}
main{display:grid;grid-template-columns:repeat(2,1fr);gap:12px;margin:26px 0}
section,aside{padding:22px;background:white;border-radius:16px}strong{font-size:clamp(25px,5vw,40px);display:block;margin-top:10px}
aside{background:#194939;color:white;line-height:1.7}footer{margin-top:20px;font-size:14px}
em{font-style:normal;background:#ffe6ac;padding:5px 12px;border-radius:14px}
</style><header><b>PlantMatch</b><small>IERG4230 · 每 3 秒刷新</small></header>
{% if r %}<h1>{{ title }}</h1>
<p><em>{{ '模拟数据' if r.source=='mock' else '实测数据' }}</em>　{{ r.device_id }} · #{{ r.sequence_id }}</p>
<small>香港时间 {{ stamp }} 收到 · 记录 {{ r.record_id }}{% if stale %} · 超过 30 秒未更新{% endif %}</small>
<main>{% for name,key,unit in fields %}<section>{{ name }}<strong>{{ r[key] if r[key]!=None else '—' }} <small>{{ unit }}</small></strong></section>{% endfor %}</main>
<aside>{{ tip }}</aside>
{% else %}<h1>等待第一条上传</h1><p>请确认 dashboard.py 与 Receiver 的 plantmatch.sqlite3 位于同一目录。</p>{% endif %}
<footer>土壤读数为原始值，尚未校准。此页只显示最近一次入库的记录。</footer></html>"""

@app.get("/")
def home():
    row = None
    if DB.exists():
        with closing(sqlite3.connect(DB.as_uri()+"?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT * FROM readings ORDER BY record_id DESC LIMIT 1").fetchone()
    if not row:
        return render_template_string(PAGE, r=None)
    t = datetime.fromisoformat(row['received_at'])
    stale = (datetime.now(timezone.utc)-t).total_seconds() > 30
    title = '最新环境读数'
    tip = '浇水前请先检查盆土干湿。'
    if row['device_id']=='esp_probe':
        title, tip = 'ESP 开机测试已入库', '这条数据由 ESP 单独发送。接通 SW66 后，等待 node_01 的序号连续增加。'
    elif stale:
        tip = '当前显示的是历史记录，请检查串口是否仍有新上传。'
    elif row['source']=='mock':
        tip = '模拟演示 · '+('光照低于演示阈值 500 lx，可尝试移近窗边。' if row['light_lux'] is not None and row['light_lux']<500 else '请检查盆土干湿。')+' 此提示仅演示规则。'
    fields = [('温度','temperature_c','°C'),('空气湿度','humidity_pct','%'),('光照','light_lux','lx'),('土壤读数','soil_raw','ADC')]
    return render_template_string(PAGE,r=row,stamp=t.astimezone(timezone(timedelta(hours=8))).strftime('%m-%d %H:%M:%S'),stale=stale,title=title,tip=tip,fields=fields)

if __name__ == '__main__':
    app.run(host='127.0.0.1', port=5001)
