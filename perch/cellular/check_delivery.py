"""Offline regression for UART -> Qth payload -> Quectel envelope -> mobile JPEG."""
import base64
import binascii
import io
import json
import re
import sqlite3
import tempfile
import time
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from PIL import Image

from gateway import bird_link as gateway
from ec200 import main as ec200
from gallery.gallery import initialize, make_app, read_history, store, store_packet


class CameraPort:
    def __init__(self, jpeg, name):
        self.jpeg = jpeg
        self.name = name
        self.pending = b""
        self.done = False

    def write(self, line):
        op, name, *rest = line.split()
        assert name == self.name
        if op == b"DONE":
            self.done = True
            return
        assert op == b"GET"
        offset = int(rest[0])
        block = self.jpeg[offset:offset + gateway.CHUNK]
        # A header and binary body can arrive together in an arbitrary UART read.
        self.pending += b"DATA %s %d %d %08x\n" % (
            name, offset, len(block), binascii.crc32(block)) + block

    def any(self):
        return len(self.pending)

    def read(self, count):
        count = min(79, count)
        data, self.pending = self.pending[:count], self.pending[count:]
        return data


def check_ec200(jpeg, offer, expected):
    sent = []
    lifecycle = []
    def send(qos, packet):
        assert qos == 1
        sent.append(packet)
        return len(sent) > 1

    sdk = SimpleNamespace(
        init=lambda: lifecycle.append("init"),
        setProductInfo=lambda pk, ps: (pk, ps) == ("demo", "test"),
        setServer=lambda endpoint: endpoint == "mqtts://test",
        start=lambda: lifecycle.append("start"),
        stop=lambda: lifecycle.append("stop"),
        state=lambda: True,
        sendTrans=send,
    )
    port = CameraPort(jpeg, offer[0])
    ec200.time = gateway.time
    config = SimpleNamespace(PRODUCT_KEY="demo", PRODUCT_SECRET="test", SERVER="mqtts://test")
    def run(link, online, transmit):
        assert online() and gateway.forward(link, offer, transmit)
    ec200.serve(port, sdk, config, SimpleNamespace(run=run))
    assert sent == expected and port.done
    assert lifecycle == ["init", "start", "stop"]
    port = CameraPort(jpeg, offer[0])
    assert not gateway.forward(ec200.CameraUART(port), offer, lambda qos, packet: False)
    assert not port.done


def check_interruption(db, jpeg, auth):
    # Match the interrupted capture's size with a valid JPEG comment segment.
    padding = 23085 - len(jpeg)
    jpeg = jpeg[:2] + b"\xff\xfe" + (padding - 2).to_bytes(2, "big") + bytes(padding - 4) + jpeg[2:]
    offer = gateway.parse_offer(b"BIRD 10203040-00000002 %d %08x 851" %
                                (len(jpeg), binascii.crc32(jpeg)))
    initialize(db)
    client = make_app(db, "local-test").test_client()
    assert client.get("/album-status").status_code == 401
    path = "/photo/1020304000000002"

    sent = 0
    def interrupt(qos, packet):
        nonlocal sent
        if sent == 9:
            raise OSError("simulated link loss")
        sent += 1
        assert not store_packet(db, packet, sent)
        return True

    camera = CameraPort(jpeg, offer[0])
    assert not gateway.forward(ec200.CameraUART(camera), offer, interrupt) and not camera.done
    status = client.get("/album-status", headers=auth).json
    assert status == {"total": 0, "pending": {"received": 9, "expected": 61}}
    assert b"9/61" in client.get("/", headers=auth).data
    assert client.get(path, headers=auth).status_code == 404

    def replay(qos, packet):
        store_packet(db, packet, 100)
        return True

    camera = CameraPort(jpeg, offer[0])
    assert gateway.forward(ec200.CameraUART(camera), offer, replay) and camera.done
    assert gateway.forward(ec200.CameraUART(camera), offer, replay)
    assert client.get("/album-status", headers=auth).json == {"total": 1, "pending": None}
    assert client.get("/photo-count", headers=auth).json == 1
    assert client.get(path, headers=auth).data == jpeg
    print("Passed: interrupted 9/61, same-ID replay twice, one byte-identical JPEG.")


def main():
    gateway.time = SimpleNamespace(ticks_ms=lambda: int(time.monotonic()*1000),
        ticks_add=lambda a, b: a+b, ticks_diff=lambda a, b: a-b, sleep_ms=lambda _: None)
    img = io.BytesIO()
    Image.new("RGB", (320, 240), (80, 120, 40)).save(img, "JPEG")
    jpeg = img.getvalue()
    crc = binascii.crc32(jpeg)
    name = b"12345678-00000001"
    def offer(score):
        return gateway.parse_offer(b"BIRD %s %d %08x %d\n" % (name, len(jpeg), crc, score))
    assert offer(649) is None and gateway.parse_offer(b"SHOT\n") is None

    class Camera:
        done = False
        damaged = False
        def write(self, command):
            parts = command.split()
            assert parts[1] == name
            if parts[0] == b"DONE":
                self.done = True
                return
            offset = int(parts[2])
            self.data = jpeg[offset:offset+384]
            self.header = b"DATA %s %d %d %08x\n" % (
                name, offset, len(self.data), binascii.crc32(self.data))
            if not self.damaged:
                self.damaged = True
                self.data = bytes([self.data[0] ^ 1]) + self.data[1:]
        def read(self, n):
            n = min(n, 63)
            out, self.data = self.data[:n], self.data[n:]
            return out
        def readline(self):
            header, self.header = self.header, b""
            return header

    packets = []
    def send(qos, packet):
        assert qos == 1
        packets.append(packet)
        return len(packets) > 1  # Retry one failed Qth call.
    camera = Camera()
    assert gateway.forward(camera, offer(800), send) and camera.done
    check_ec200(jpeg, offer(800), packets)
    def envelope(packet):
        return json.dumps({"productKey":"demo", "deviceKey":"perch", "type":"RAW",
                           "subtype":"UPLINK", "createdAt":1796990400000,
                           "data":{"raw":base64.b64encode(packet).decode()}})
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "photos.db")
        initialize(db)
        client = make_app(db, "local-test").test_client()
        auth = {"Authorization":"Basic " + base64.b64encode(b"bird:local-test").decode()}
        check_interruption(str(Path(tmp) / "interrupted.db"), jpeg, auth)
        path = "/photo/1234567800000001"
        assert client.get(path).status_code == 401
        assert not store(db, envelope(packets[0]), "wrong", "perch")
        for p in reversed(packets[2:]):
            assert not store(db, envelope(p), "demo", "perch")
        assert client.get(path, headers=auth).status_code == 404
        assert store(db, envelope(packets[0]), "demo", "perch")
        assert not store(db, envelope(packets[1]), "demo", "perch")
        response = client.get(path, headers=auth)
        assert response.mimetype == "image/jpeg" and response.data == jpeg
        assert path.encode() in client.get("/", headers=auth).data
        corrupt_db = str(Path(tmp) / "bad.db")
        initialize(corrupt_db)
        for p in packets[1:]:
            assert not store(corrupt_db, envelope(p[:-1]+bytes([p[-1]^1])), "demo", "perch")
        assert make_app(corrupt_db,"local-test").test_client().get(path,headers=auth).status_code == 404
        history = str(Path(tmp) / "history.db")
        initialize(history)
        chunks = [{"sourceType": "RAW", "msgType": "up", "createTime": 1,
                   "data": base64.b64encode(p).decode()} for p in packets]
        pages = iter([{"hasNextPage": True, "nextPageToken": "next", "records": chunks[1:]},
                      {"hasNextPage": False, "records": [dict(chunks[0], msgType="down"), chunks[0]]}])
        def request_page(method, url, *, json, headers, **options):
            assert method == "POST" and headers["Authorization"] == "test"
            assert json["deviceKey"] == "perch" and json["productKey"] == "demo"
            page = next(pages)
            assert (json.get("nextPageToken") == "next") == (not page["hasNextPage"])
            return SimpleNamespace(status_code=200, json=lambda: {"code": 200, "data": page})
        read_history(history, SimpleNamespace(request=request_page), "test", "demo", "perch", 0, 2)
        assert make_app(history, "local-test").test_client().get(path, headers=auth).data == jpeg
        # An equal timestamp at a page boundary must not lose or repeat photos.
        with closing(sqlite3.connect(db)) as album, album:
            album.executemany("INSERT INTO frames VALUES(?,?,?,?,?,?)",
                              [(f"{n:016x}", len(jpeg), 0, 850, 1000, jpeg) for n in range(32)])
        first = client.get("/", headers=auth).get_data(as_text=True)
        cursor = re.search(r'href="(\?before=[^"]+)"', first)[1]
        second = client.get("/" + cursor, headers=auth).get_data(as_text=True)
        ids_first, ids_second = (re.findall(r'src="\./photo/([a-f0-9]+)"', text)
                                 for text in (first, second))
        assert (len(ids_first), len(ids_second), len(set(ids_first + ids_second))) == (30, 3, 33)
        assert client.get("/?before=invalid", headers=auth).status_code == 400
    print("Passed: both gateways, EC200 serial stream, Qth startup and cloud send acceptance/retry/failure, score gate, reordered and duplicate uplinks, private JPEG, corrupt/incomplete suppression.")


if __name__ == "__main__":
    main()

