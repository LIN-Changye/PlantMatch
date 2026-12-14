from pathlib import Path
import sqlite3, socket, threading, webbrowser
from datetime import datetime, timezone, timedelta
from contextlib import closing
from flask import request, render_template_string, abort
from pm_store import create_app

HOME=Path(__file__).resolve().parent
HK=timezone(timedelta(hours=8))
def now():
    return datetime.now(timezone.utc)
def clock(t):
    return t.astimezone(HK).strftime('%m-%d %H:%M:%S') if t else '—'
def hotspot():
    with socket.socket() as sock:
        try:
            sock.bind(('192.168.137.1',0))
            return True
        except OSError:
            return False

def build(path):
    app=create_app(path)
    state={'options':None,'post':None,'code':None,'behind':None,'lost':None,'id':None}
    @app.after_request
    def record(res):
        if request.path=='/api/v1/readings':
            if request.method=='OPTIONS':
                state['options']=now()
            elif request.method=='POST':
                ok=res.status_code in (200,201)
                state.update(post=now(),code=res.status_code,
                    behind=request.headers.get('X-PM-Behind','未知') if ok else None,
                    lost=request.headers.get('X-PM-Dropped','未知') if ok else None,
                    id=(res.get_json(silent=True) or {}).get('record_id'))
        res.headers['Cache-Control']='no-store'
        return res

    @app.get('/')
    def home():
        if request.remote_addr not in ('127.0.0.1','::1'): abort(403)
        with closing(sqlite3.connect(path)) as db:
            db.row_factory=sqlite3.Row
            rows=db.execute("""SELECT * FROM readings WHERE source='real' AND device_id='node_01'
                     ORDER BY record_id DESC LIMIT 6""").fetchall()
        s=dict(state)
        ip=hotspot()
        recent=lambda t: t is not None and (now()-t).total_seconds()<95
        ok=False
        if recent(s['post']) and s['code'] not in (200,201):
            title='电脑收到了请求，但保存失败'
            tip='查看本页的 HTTP 返回码。先保留电池供电，避免丢失缓存。'
        elif recent(s['post']) and rows and s['id']==rows[0]['record_id']:
            row=rows[0]
            ok=True
            if s['behind'] not in ('0','未知'):
                title='正在补传'
                tip='保持热点和本窗口运行，等到待补传数变为 0。'
            elif row['quality_flag']=='invalid':
                title='已收到数据，传感器读数全部缺失'
                tip='检查 SW66 是否已经按下。'
            elif s['code']==200:
                title='收到重复记录，已确认'
                tip='数据库保留原记录。请等到下一条新记录。'
            else:
                title='已收到新记录'
                tip='检查下表的采样时间和四项读数。连续两条有效新记录后，再测试关闭热点两分钟。'
        elif recent(s['options']) and (not s['post'] or s['options']>s['post']):
            title='旧版 ESP 已联系电脑，等待数据'
            tip='只看到旧版校时请求。如果持续出现 OPTIONS 而没有 POST，旧版可能卡在校时。'
        elif not ip:
            title='未检测到原热点地址'
            tip='打开 Windows 2.4 GHz 移动热点，确认电脑热点地址为 192.168.137.1。'
        else:
            title='等待 ESP 上传'
            tip='如果 95 秒后仍无新记录，查看 Windows 移动热点的已连接设备。没有 ESP 时检查供电和热点。仅凭此页无法区分断电和离线。'
        def stamp(x):
            return clock(datetime.fromisoformat(x.replace('Z','+00:00'))) if x else '—'
        return render_template_string((HOME/'status.html').read_text(encoding='utf8'),
          title=title,tip=tip,s=s,ok=ok,ip=ip,clock=clock,stamp=stamp,rows=rows)
    return app

if __name__=='__main__':
    paths=[HOME, HOME.parent, Path(r'D:\cuhk\IERG4230\PlantMatch')]
    db=next((p/'plantmatch.sqlite3' for p in paths if (p/'plantmatch.sqlite3').is_file()),None)
    if db is None:
           db = HOME.parent / "plantmatch.sqlite3"
    print('Database:',db,flush=True)
    with socket.socket() as test:
        if test.connect_ex(('127.0.0.1',5000))==0:
            raise SystemExit('Port 5000 busy. Stop old receiver.py with Ctrl+C in its own window, then run START again.')
    app=build(db)
    threading.Timer(1.5,lambda:webbrowser.open('http://127.0.0.1:5000/')).start()
    app.run(host='0.0.0.0',port=5000,debug=False,use_reloader=False,threaded=False)
