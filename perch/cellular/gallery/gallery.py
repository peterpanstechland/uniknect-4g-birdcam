"""Collect detected bird photos from a private MQTT broker or Quectel Cloud."""
import base64
import binascii
import hashlib
import hmac
import json
import logging
import os
import sqlite3
import ssl
import struct
import threading
import time
from contextlib import closing
from datetime import datetime, timezone

from flask import Flask, Response, abort, render_template_string, request

HEADER = struct.Struct(">4s8sIIIH")
CHUNK = 384
PAGE = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#12392f"><title>观鸟相册</title>
<style>
*{box-sizing:border-box}body{margin:0;color:#183c31;background:#f8f7ef;font:16px/1.55 system-ui,sans-serif}
main{max-width:1040px;margin:auto;padding:20px 16px 48px}header,.line{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px}
h1,h2,p,figure{margin:0}h1{font-size:26px}h2{font-size:19px}a{color:#1b694d;text-underline-offset:3px}small{font-size:14px}
header{margin:0 0 18px}article{background:#12392f;color:#f4f6ed;padding:18px 20px;border-radius:14px}
article small{display:block;color:#cee0d3}article strong{font-size:20px;color:#e2f5b6}
#state{margin:7px 0}#receipt{padding-top:12px;margin-top:12px;border-top:1px solid #477363;font-size:15px}
#progressBlock{background:#ffeed2;color:#78400e;border-radius:10px;padding:15px;margin-top:14px}
progress{width:100%;height:11px;accent-color:#995119}nav{margin:25px 0 12px}
section{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,282px),1fr));gap:24px 18px}
img{width:100%;aspect-ratio:4/3;display:block;object-fit:contain;background:#122920;border-radius:10px}
figcaption{margin-top:8px}figcaption small,time{color:#54685d}figcaption b{color:#146447}
#help{margin:24px 0;color:#486456;font-size:14px}#err{color:#9a3e15}summary{cursor:pointer}
@media(max-width:500px){article{padding:15px}article strong{font-size:18px}main{padding-top:14px}}
</style>
<main><header><h1>观鸟相册</h1><a href="./">{{ '返回最新' if older_page else '刷新' }}</a></header>
{% if not older_page %}
<article><div class="line"><h2>相机识别记录</h2><small id="sync">正在查询移远平台同步进度</small></div>
<p id="state" role="status">读取设备上报中…</p>
<small id="sample"></small><small id="last"></small>
<p id="receipt"></p></article>
<div id="progressBlock" {% if not pending %}hidden{% endif %}><strong id="progressText">{% if pending %}已收 {{ pending.received }}/{{ pending.expected }} 片{% endif %}</strong>
<progress aria-label="已收照片分片"></progress><div id="pendingInfo"></div></div>
<p id="err" role="status"></p>
{% endif %}
<nav class="line"><h2>{{ '往期照片' if older_page else '已收齐的照片' }}</h2><small>共 {{ total }} 张，点图看原图</small></nav>
{% if photos %}<section>{% for id,stamp,score in photos %}<figure>
<a href="./photo/{{ id }}"><img loading="{{ 'eager' if loop.first else 'lazy' }}" src="./photo/{{ id }}" alt="观鸟器命中原图，鸟类分数 {{ score }}%"></a>
<figcaption>{% if id == replay_photo_id %}<strong>联调样张（历史回放）</strong><br>{% endif %}
<div class="line"><b>鸟类分数 {{ score }}%</b><time datetime="{{ stamp }}">{{ stamp }}</time></div>
<small>编号 {{ id[:8] }}-{{ id[8:] }}</small></figcaption></figure>
{% endfor %}</section>{% else %}<p>还没有收到完整照片。先在相机取景页确认检测和上传进度。</p>{% endif %}
{% if next_cursor %}<p><a href="?before={{ next_cursor }}">查看更早的照片</a></p>{% endif %}
<details id="help"><summary>怎样核对这次识别？</summary>
<p>相机只发送选中的照片。上报的是抽样状态，照片时间以平台记录为准。命中帧数包含重复画面，不代表鸟的数量。</p>
<p>靠近相机时连上 BirdCam 热点，用浏览器打开 192.168.4.1，查看实时画面和最近一次命中。切回能上网的网络后，用照片编号比对本页的进度和原图。</p></details></main>
<script>
const fmt=ts=>new Date(ts).toLocaleString('zh-CN',{hour12:false});
document.querySelectorAll('time').forEach(t=>t.textContent=fmt(t.dateTime));
{% if not older_page %}
const $=id=>document.getElementById(id),score=n=>(n/10).toFixed(1)+'%',tag=s=>s.slice(0,8)+'-'+s.slice(8);
let polling=false;
async function refresh(){
 if(document.hidden||polling)return;
 polling=true;
 const ctl=new AbortController(),timer=setTimeout(()=>ctl.abort(),9000);
 try{
  const r=await fetch('./observer.json',{cache:'no-store',signal:ctl.signal});
  if(!r.ok)throw Error();
  const {total,pending,latest,sample,sync,now}=await r.json();
  if(total!=={{ total }}){location.reload();return}
  $('err').textContent='';
  $('sync').textContent=sync?(now-sync>150000?'同步可能延迟，':'已同步至 ')+fmt(sync):'暂无平台同步时间';
  $('state').textContent=!sample?'暂未收到相机状态':(now-sample.stamp>300000?'状态已过期，':'')+(sample.candidate<0?'相机暂无有效推理':sample.candidate>=650?'上报时检测到鸟':'上报时未达到门槛');
  $('sample').textContent=sample?'最近上报 '+fmt(sample.stamp)+(sample.candidate<0?'':'，鸟类分数 '+score(sample.candidate)):'仅在收到照片或状态后更新。没有上报时，无法判断设备是否在线。';
  $('last').textContent=sample?'上报时累计识别 '+sample.frames+' 帧，命中 '+sample.hits+' 帧'+(sample.age<0?'':'。最近命中约在 '+fmt(sample.stamp-1000*sample.age)+'，分数 '+score(sample.score)):'';
  $('receipt').textContent=latest?'最近完整照片 '+fmt(latest.stamp)+'，鸟类分数 '+score(latest.score)+'，编号 '+tag(latest.id):'暂无已校验的照片';
  $('progressBlock').hidden=!pending;
  if(pending){
   $('progressText').textContent=(now-pending.stamp>300000?'较早的照片尚未收齐':'正在收图')+'，已收 '+pending.received+'/'+pending.expected+' 片';
   const p=document.querySelector('progress');p.max=pending.expected;p.value=pending.received;
   $('pendingInfo').textContent=fmt(pending.stamp)+'，鸟类分数 '+score(pending.score)+'，编号 '+tag(pending.id)+'。收齐并校验后显示原图。'
  }
 }catch{
  $('state').textContent='暂时无法刷新，以下为上次记录';
  $('err').textContent='正在重连相册…'
 }finally{clearTimeout(timer);polling=false}
}
setInterval(refresh,10000);document.addEventListener('visibilitychange',refresh);refresh();
{% endif %}
</script></html>"""


def connect(path):
    db = sqlite3.connect(path, timeout=15)
    db.execute("PRAGMA foreign_keys=ON")
    return db


def initialize(path):
    with closing(connect(path)) as db, db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("""CREATE TABLE IF NOT EXISTS frames (
            id TEXT PRIMARY KEY, size INTEGER, crc INTEGER, score INTEGER,
            stamp INTEGER, image BLOB)""")
        db.execute("""CREATE INDEX IF NOT EXISTS frames_by_time ON frames(stamp DESC, id DESC)
                      WHERE image IS NOT NULL""")
        db.execute("""CREATE INDEX IF NOT EXISTS pending_by_time ON frames(stamp DESC, id DESC)
                      WHERE image IS NULL""")
        db.execute("""CREATE TABLE IF NOT EXISTS parts (
            id TEXT REFERENCES frames ON DELETE CASCADE, pos INTEGER, data BLOB,
            PRIMARY KEY (id,pos))""")
        db.execute("""CREATE TABLE IF NOT EXISTS camera_sample (
            singleton INTEGER PRIMARY KEY CHECK(singleton=1), stamp INTEGER, frames INTEGER,
            hits INTEGER, candidate INTEGER, score INTEGER, age INTEGER)""")
        db.execute("""CREATE TABLE IF NOT EXISTS history_cursor (
            product TEXT, device TEXT, until_ms INTEGER, PRIMARY KEY(product,device))""")


def store(path, message, product, device):
    event = json.loads(message)
    if (not isinstance(event, dict) or event.get("productKey") != product
            or event.get("deviceKey") != device or event.get("type") != "RAW"
            or event.get("subtype") != "UPLINK"):
        return False
    return store_chunk(path, event["data"]["raw"], event["createdAt"])


def store_chunk(path, encoded, created_at):
    if not isinstance(encoded, str) or len(encoded) > 600:
        raise ValueError("Invalid uplink length")
    return store_packet(path, base64.b64decode(encoded, validate=True), created_at)


def store_sample(path, packet, stamp):
    fields = packet.split()
    if len(packet) > 84 or len(fields) != 6 or fields[0] != b"BRS1":
        raise ValueError("Invalid camera status")
    frames, hits, candidate, score, age = map(int, fields[1:])
    if not (0 <= stamp < 4102444800000 and 0 <= hits <= frames <= 4294967295
            and -1 <= candidate <= 1000 and -1 <= age <= 2147483647
            and ((not hits and score == 0 and age == -1)
                 or (hits and 650 <= score <= 1000 and age >= 0))):
        raise ValueError("Invalid camera sample")
    with closing(connect(path)) as db, db:
        db.execute("""INSERT INTO camera_sample VALUES(1,?,?,?,?,?,?)
                      ON CONFLICT(singleton) DO UPDATE SET stamp=excluded.stamp,
                      frames=excluded.frames,hits=excluded.hits,candidate=excluded.candidate,
                      score=excluded.score,age=excluded.age
                      WHERE excluded.stamp > camera_sample.stamp""",
                   (stamp, frames, hits, candidate, score, age))


def store_packet(path, packet, created_at):
    if packet.startswith(b"BRS1 "):
        store_sample(path, packet, int(created_at))
        return False
    if len(packet) <= HEADER.size:
        return False
    magic, tag, size, crc, offset, score = HEADER.unpack_from(packet)
    if magic != b"BRD1":
        return False
    data = packet[HEADER.size:]
    if not (4 <= size <= 96000 and offset < size and offset % CHUNK == 0
            and len(data) == min(CHUNK, size-offset) and 650 <= score <= 1000):
        raise ValueError("Invalid bird photo chunk")
    photo_id = tag.hex()
    stamp = int(created_at)
    if not 0 <= stamp < 4102444800000:
        raise ValueError("Invalid cloud timestamp")
    with closing(connect(path)) as db, db:
        db.execute("INSERT OR IGNORE INTO frames VALUES(?,?,?,?,?,NULL)",
                   (photo_id, size, crc, score, stamp))
        info = db.execute("SELECT size,crc,score,image IS NOT NULL FROM frames WHERE id=?",
                          (photo_id,)).fetchone()
        if info[:3] != (size, crc, score):
            raise ValueError("Conflicting photo metadata")
        if info[3]:
            return False
        db.execute("INSERT OR REPLACE INTO parts VALUES(?,?,?)", (photo_id, offset, data))
        count, = db.execute("SELECT count(*) FROM parts WHERE id=?", (photo_id,)).fetchone()
        if count != (size + CHUNK - 1) // CHUNK:
            return False
        image = b"".join(row[0] for row in db.execute(
            "SELECT data FROM parts WHERE id=? ORDER BY pos", (photo_id,)))
        if (len(image) != size or binascii.crc32(image) != crc or
                not image.startswith(b"\xff\xd8") or not image.endswith(b"\xff\xd9")):
            db.execute("DELETE FROM frames WHERE id=?", (photo_id,))
            logging.warning("Discarded corrupt photo %s", photo_id)
            return False
        db.execute("UPDATE frames SET image=? WHERE id=?", (image, photo_id))
        db.execute("DELETE FROM parts WHERE id=?", (photo_id,))
    return True


def latest_transfer(db, details=False):
    # An older interruption must not mask a newer, successfully delivered photo.
    row = db.execute("""SELECT id, size, stamp, score FROM frames WHERE image IS NULL
                        AND stamp >= COALESCE((SELECT MAX(stamp) FROM frames
                                               WHERE image IS NOT NULL), 0)
                        ORDER BY stamp DESC, id DESC LIMIT 1""").fetchone()
    if row is None:
        return None
    photo_id, size, stamp, score = row
    received, = db.execute("SELECT count(*) FROM parts WHERE id=?", (photo_id,)).fetchone()
    result = {"received": received, "expected": (size + CHUNK - 1) // CHUNK}
    if details:
        result.update(id=photo_id, stamp=stamp, score=score)
    return result


def make_app(path, password):
    app = Flask(__name__)
    if not password:
        raise ValueError("Set BIRD_VIEW_PASSWORD")
    expected = b"Basic " + base64.b64encode(("bird:" + password).encode())

    @app.before_request
    def authorize():
        if not hmac.compare_digest(request.headers.get("Authorization", "").encode(), expected):
            return Response(status=401, headers={"WWW-Authenticate": 'Basic realm="Bird photos", charset="UTF-8"'})

    @app.after_request
    def private(response):
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.get("/")
    def album():
        cursor = request.args.get("before")
        bounds = ""
        args = ()
        if cursor is not None:
            timestamp, _, photo_id = cursor.partition(".")
            if not (timestamp.isascii() and timestamp.isdecimal() and len(timestamp) <= 13
                    and len(photo_id) == 16 and all(c in "0123456789abcdef" for c in photo_id)):
                abort(400)
            bounds = " AND (stamp, id) < (?, ?)"
            args = (int(timestamp), photo_id)
        with closing(connect(path)) as db:
            db.execute("BEGIN")
            total, = db.execute("SELECT count(*) FROM frames WHERE image IS NOT NULL").fetchone()
            pending = latest_transfer(db) if cursor is None else None
            rows = db.execute("SELECT id,stamp,score FROM frames WHERE image IS NOT NULL" + bounds
                              + " ORDER BY stamp DESC, id DESC LIMIT 31", args).fetchall()
        next_cursor = f"{rows[29][1]}.{rows[29][0]}" if len(rows) > 30 else None
        photos = [(i, datetime.fromtimestamp(ts/1000, timezone.utc).isoformat(), f"{s/10:.1f}")
                  for i, ts, s in rows[:30]]
        return render_template_string(PAGE, photos=photos, total=total, pending=pending,
                                      older_page=cursor is not None, next_cursor=next_cursor,
                                      replay_photo_id=os.environ.get("BIRD_REPLAY_PHOTO_ID"))

    @app.get("/observer.json")
    def observer():
        with closing(connect(path)) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            total, = db.execute("SELECT count(*) FROM frames WHERE image IS NOT NULL").fetchone()
            latest = db.execute("""SELECT id,stamp,score FROM frames WHERE image IS NOT NULL
                AND id != ? ORDER BY stamp DESC,id DESC LIMIT 1""",
                (os.environ.get("BIRD_REPLAY_PHOTO_ID", ""),)).fetchone()
            sample = db.execute("""SELECT stamp,frames,hits,candidate,score,age
                                   FROM camera_sample WHERE singleton=1""").fetchone()
            sync, = db.execute("SELECT max(until_ms) FROM history_cursor WHERE product=? AND device=?",
                               (os.environ.get("QUEC_PRODUCT"), os.environ.get("QUEC_DEVICE"))).fetchone()
            return app.json.response(total=total, latest=dict(latest) if latest else None,
                pending=latest_transfer(db, True), sample=dict(sample) if sample else None,
                sync=sync, now=time.time_ns() // 1000000)

    @app.get("/album-status")
    @app.get("/photo-count")
    def photo_count():
        with closing(connect(path)) as db:
            db.execute("BEGIN")
            count, = db.execute("SELECT count(*) FROM frames WHERE image IS NOT NULL").fetchone()
            if request.path == "/album-status":
                return app.json.response(total=count, pending=latest_transfer(db))
        return app.json.response(count)

    @app.get("/photo/<photo_id>")
    def photo(photo_id):
        with closing(connect(path)) as db:
            row = db.execute("SELECT image FROM frames WHERE id=? AND image IS NOT NULL",
                             (photo_id,)).fetchone()
        if row is None:
            abort(404)
        return Response(row[0], mimetype="image/jpeg")

    return app


def open_cloud_connection(key, secret):
    import pika
    host = "iot-amqp.quectelcn.com"
    user = ("ver=1&auth_mode=accessKey&sign_method=sha256&access_key="
            + key + "&timestamp=" + str(int(time.time()*1000)))
    password = hashlib.sha256((user + secret).encode()).hexdigest()
    params = pika.ConnectionParameters(host=host, port=5671, virtual_host="quec-open",
        credentials=pika.PlainCredentials(user, password),
        ssl_options=pika.SSLOptions(ssl.create_default_context(), host),
        heartbeat=45, blocked_connection_timeout=30)
    return pika.BlockingConnection(params)


API = "https://iot-api.quectelcn.com/v2/"


def fetch_json(session, method, endpoint, **kwargs):
    result = session.request(method, API + endpoint, timeout=(5, 20), allow_redirects=False, **kwargs)
    if result.status_code != 200:
        raise ValueError(f"Cloud HTTP status {result.status_code}")
    obj = result.json()
    if obj.get("code") != 200:
        code = str(obj.get("code"))
        raise ValueError("Cloud API status " + (code if code.isdigit() else "unknown"))
    return obj


def history_token(session, key, secret):
    user = ("ver=1&auth_mode=accessKey&sign_method=sha256&access_key=" + key
            + "&timestamp=" + str(time.time_ns() // 1_000_000))
    signature = hashlib.sha256((user + secret).encode()).hexdigest()
    return fetch_json(session, "GET", "quecauth/accessKeyAuthrize/accessKeyLogin",
                      params={"grant_type": "password", "username": user, "password": signature})["access_token"]


def read_history(path, session, token, product, device, start, end):
    query = {"productKey": product, "deviceKey": device, "startTime": start, "endTime": end,
             "pageSize": 200, "asc": 1}
    seen = set()
    while True:
        page = fetch_json(session, "POST", "quecdatastorage/r2/openapi/device/data/history",
                          headers={"Authorization": token}, json=query)["data"]
        for record in page["records"] or []:
            if record.get("sourceType") == "RAW" and record.get("msgType") == "up":
                try:
                    if store_chunk(path, record["data"], record["createTime"]):
                        logging.info("Stored a complete photo from Quectel history")
                except (KeyError, TypeError, ValueError):
                    logging.warning("Ignored invalid bird photo history record")
        if not page.get("hasNextPage"):
            break
        cursor = page.get("nextPageToken")
        if not cursor or cursor in seen:
            raise ValueError("Invalid cloud history cursor")
        seen.add(cursor)
        query["nextPageToken"] = cursor
    with closing(connect(path)) as db, db:
        db.execute("""INSERT INTO history_cursor VALUES(?,?,?) ON CONFLICT(product,device)
                      DO UPDATE SET until_ms=max(until_ms, excluded.until_ms)""", (product, device, end))


def consume_history(path, key, secret, product, device):
    import requests
    hour = 3_600_000
    initial_hours = int(os.environ.get("BIRD_HISTORY_LOOKBACK_HOURS", "1"))
    if not 1 <= initial_hours <= 168:
        raise ValueError("BIRD_HISTORY_LOOKBACK_HOURS must be between 1 and 168")
    token_until = 0
    with requests.Session() as session:
        while True:
            try:
                if time.monotonic() >= token_until:
                    token = history_token(session, key, secret)
                    token_until = time.monotonic() + 3600
                # This endpoint rejects endTime even slightly ahead of the server.
                now = time.time_ns() // 1_000_000 - 10_000
                with closing(connect(path)) as db:
                    saved = db.execute("SELECT until_ms FROM history_cursor WHERE product=? AND device=?",
                                       (product, device)).fetchone()
                start = max(now - 7 * 24 * hour, saved[0] - 90_000) if saved else now - initial_hours * hour
                end = min(now, start + hour)
                read_history(path, session, token, product, device, start, end)
                if end < now:
                    continue
            except (requests.RequestException, ValueError, KeyError, TypeError, sqlite3.Error) as error:
                # Exceptions from the HTTP library can contain a signed login URL.
                logging.warning("Cloud history request failed (%s), retrying", type(error).__name__)
                token_until = 0
            time.sleep(20)


def consume(path, key, secret, queue, product, device):
    import pika
    while True:
        connection = None
        try:
            connection = open_cloud_connection(key, secret)
            channel = connection.channel()
            channel.basic_qos(prefetch_count=4)
            def receive(ch, method, props, body):
                try:
                    store(path, body, product, device)
                except (KeyError, TypeError, ValueError, UnicodeError):
                    logging.warning("Ignored invalid uplink")
                ch.basic_ack(method.delivery_tag)
            channel.basic_consume(queue=queue, on_message_callback=receive, auto_ack=False)
            logging.info("Connected to Quectel photo queue")
            deadline = time.monotonic() + 240
            while time.monotonic() < deadline:
                connection.process_data_events(time_limit=1)
        except (pika.exceptions.AMQPError, OSError, sqlite3.Error) as error:
            logging.warning("Subscription interrupted (%s), retrying", type(error).__name__)
            time.sleep(5)
        finally:
            if connection and connection.is_open:
                try:
                    connection.close()
                except (pika.exceptions.AMQPError, OSError):
                    pass


def mqtt_worker(path):
    import paho.mqtt.client as mqtt

    host = os.environ["BIRD_MQTT_HOST"]
    port = int(os.environ.get("BIRD_MQTT_PORT", "8883"))
    topic = os.environ["BIRD_MQTT_TOPIC"]
    username, password = os.environ["BIRD_MQTT_USER"], os.environ["BIRD_MQTT_PASSWORD"]
    if not host or not topic or any(c in topic for c in ("+", "#", "\x00")):
        raise ValueError("Set a broker host and a single device topic")
    if not username or not password:
        raise ValueError("Set broker credentials for the album subscriber")
    default_id = "bird-album-" + hashlib.sha256(topic.encode()).hexdigest()[:12]
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                         client_id=os.environ.get("BIRD_MQTT_CLIENT_ID", default_id),
                         clean_session=False, manual_ack=True)
    client.username_pw_set(username, password)
    client.tls_set_context(ssl.create_default_context(cafile=os.environ.get("BIRD_MQTT_CA") or None))

    def connected(client, userdata, flags, reason, properties):
        if reason.is_failure:
            logging.warning("MQTT connection refused: %s", reason)
        else:
            client.subscribe(topic, qos=1)

    def subscribed(client, userdata, mid, reasons, properties):
        if len(reasons) == 1 and reasons[0].value == 1:
            logging.info("Subscribed to the bird photo topic at QoS 1")
        else:
            logging.error("Broker did not grant the QoS 1 photo subscription: %s", reasons)

    def receive(client, userdata, message):
        if message.topic == topic:
            try:
                if store_packet(path, message.payload, time.time_ns() // 1_000_000):
                    logging.info("Stored a complete MQTT photo")
            except ValueError:
                logging.warning("Discarded an invalid bird photo packet")
        # A database error escapes before PUBACK. Reconnect with the same session to retry.
        client.ack(message.mid, message.qos)

    client.on_connect, client.on_subscribe, client.on_message = connected, subscribed, receive

    def run():
        while True:
            try:
                client.connect_async(host, port, keepalive=60)
                client.loop_forever(retry_first_connection=True)
            except (OSError, sqlite3.Error) as error:
                logging.warning("MQTT receiver interrupted (%s), retrying", type(error).__name__)
            finally:
                client.disconnect()
            time.sleep(3)
    return run


if __name__ == "__main__":
    from waitress import serve
    logging.basicConfig(level=logging.INFO)
    mode = os.environ.get("BIRD_SOURCE") or os.environ.get("QUEC_SOURCE", "amqp")
    uses_mqtt = mode in ("mqtt", "mqtt+https")
    if not uses_mqtt and mode not in ("https", "amqp"):
        raise ValueError("BIRD_SOURCE must be mqtt, mqtt+https, https or amqp")
    db_path = os.environ.get("BIRD_DB") or ("birds-mqtt.sqlite" if uses_mqtt else "birds.sqlite")
    initialize(db_path)
    app = make_app(db_path, os.environ["BIRD_VIEW_PASSWORD"])
    workers = []
    if uses_mqtt:
        workers.append((mqtt_worker(db_path), ()))
    if mode in ("https", "amqp", "mqtt+https"):
        key, secret, product, device = (os.environ[name] for name in
                  ("QUEC_ACCESS_KEY", "QUEC_ACCESS_SECRET", "QUEC_PRODUCT", "QUEC_DEVICE"))
        if mode == "amqp":
            workers.append((consume, (db_path, key, secret, os.environ["QUEC_QUEUE"], product, device)))
        else:
            workers.append((consume_history, (db_path, key, secret, product, device)))
    for worker, args in workers:
        threading.Thread(target=worker, args=args, daemon=True).start()
    serve(app, host="127.0.0.1", port=int(os.environ.get("PORT", "8080")))
