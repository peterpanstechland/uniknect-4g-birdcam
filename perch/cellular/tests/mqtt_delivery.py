"""Replay a JPEG through the EC200 forwarding code, a loopback TLS broker and the real album."""
import argparse
import asyncio
import binascii
import hashlib
import ipaddress
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import paho.mqtt.client as mqtt
import requests
from amqtt.broker import Broker
from amqtt.mqtt.puback import PubackPacket
from amqtt.plugins.base import BasePlugin
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from passlib.apps import custom_app_context

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from ec200 import bird_mqtt
from gateway import bird_link


class AlbumReceipts(BasePlugin):
    def __init__(self, context):
        super().__init__(context)
        self.received = threading.Semaphore(0)

    async def on_mqtt_packet_received(self, *, packet, session=None):
        if session and session.client_id == "album-test" and isinstance(packet, PubackPacket):
            self.received.release()


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def issue_certificate(folder):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "loopback bird test")])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(minutes=5))
            .not_valid_after(now + timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]),
                           critical=False).sign(key, hashes.SHA256()))
    (folder / "cert.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (folder / "key.pem").write_bytes(key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))


class Camera:
    def __init__(self, jpg):
        self.jpg, self.header, self.data = jpg, b"", b""
        self.done = False

    def write(self, command):
        op, name, *args = command.split()
        if op == b"DONE":
            self.done = True
            return
        assert op == b"GET"
        offset = int(args[0])
        self.data = self.jpg[offset:offset+bird_link.CHUNK]
        self.header = b"DATA %s %d %d %08x\n" % (name, offset, len(self.data), binascii.crc32(self.data))

    def readline(self):
        result, self.header = self.header, b""
        return result

    def read(self, n):
        result, self.data = self.data[:n], self.data[n:]
        # Match the 115200 8N1 serial link instead of flooding the loopback broker.
        time.sleep(len(result) * 10 / 115200)
        return result


def exchange(folder, port, topic, passwords, jpg, score, receipts):
    web_port = free_port()
    web = f"http://127.0.0.1:{web_port}"
    credentials = ("bird", passwords["viewer"])
    env = dict(os.environ, BIRD_SOURCE="mqtt", BIRD_MQTT_HOST="127.0.0.1", BIRD_MQTT_PORT=str(port),
               BIRD_MQTT_TOPIC=topic, BIRD_MQTT_CLIENT_ID="album-test",
               BIRD_MQTT_USER="album", BIRD_MQTT_PASSWORD=passwords["album"],
               BIRD_MQTT_CA=str(folder/"cert.pem"), BIRD_DB=str(folder/"test.sqlite"),
               BIRD_VIEW_PASSWORD=credentials[1], PORT=str(web_port))
    # On the desktop Paho provides the umqtt calls made by the actual gateway publisher.
    class DesktopPublisher:
        def __init__(self, client_id, host, *, port, user, password, keepalive, ssl, ssl_params, reconn):
            assert ssl and not reconn
            self.host, self.port = host, port
            self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id.decode())
            self.client.username_pw_set(user.decode(), password.decode())
            self.client.tls_set(ca_certs=str(folder/"cert.pem"))

        def connect(self, clean_session):
            assert clean_session
            self.client.connect(self.host, self.port)
            self.client.loop_start()
            return 0

        def publish(self, channel, packet, *, qos, retain):
            assert qos == 1 and not retain
            ack = self.client.publish(channel.decode(), packet, qos=1)
            ack.wait_for_publish(timeout=5)
            return ack.is_published()

        def disconnect(self):
            self.client.disconnect()
            self.client.loop_stop()

    log = folder / "album.log"
    with log.open("wb") as output:
        proc = subprocess.Popen([sys.executable, str(root/"gallery/gallery.py")], env=env,
                                stdout=output, stderr=output)
        try:
            deadline = time.monotonic() + 15
            while b"Subscribed to the bird photo topic at QoS 1" not in log.read_bytes():
                if proc.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError("Album did not subscribe: " + log.read_text(errors="replace")[-600:])
                time.sleep(.1)
            sess = requests.Session()
            sess.trust_env = False
            assert sess.get(web+"/", timeout=3).status_code == 401
            assert sess.get(web+"/photo-count", auth=credentials, timeout=3).json() == 0
            bird_link.time = SimpleNamespace(ticks_ms=lambda: int(time.monotonic()*1000),
                ticks_diff=lambda a,b:a-b, sleep_ms=lambda n:time.sleep(n/1000))
            config = SimpleNamespace(MQTT_CLIENT_ID="device-test", MQTT_HOST="127.0.0.1",
                MQTT_PORT=port, MQTT_USER="device", MQTT_PASSWORD=passwords["device"], MQTT_TOPIC=topic)
            offer = bird_link.parse_offer(b"BIRD 12345678-00000001 %d %08x %d\n" %
                                          (len(jpg), binascii.crc32(jpg), score))
            assert offer is not None
            chunk_count = (len(jpg) + bird_link.CHUNK - 1) // bird_link.CHUNK
            for _ in range(2):
                camera = Camera(jpg)
                assert bird_mqtt.deliver_photo(camera, offer, config, bird_link, DesktopPublisher)
                assert camera.done
                # Wait for forward progress, not a fixed budget for the entire JPEG.
                for _chunk in range(chunk_count):
                    if not receipts.acquire(timeout=10):
                        details = log.read_text(errors="replace")[-600:]
                        raise RuntimeError(f"Album acknowledged {_chunk}/{chunk_count} chunks. {details}")
                assert sess.get(web+"/photo-count", auth=credentials, timeout=3).json() == 1
            path = "/photo/1234567800000001"
            assert path in sess.get(web+"/", auth=credentials, timeout=3).text
            response = sess.get(web+path, auth=credentials, timeout=3)
            assert response.headers["Content-Type"] == "image/jpeg" and response.content == jpg
            print("TLS MQTT QoS 1, duplicate replay, HTTP auth and exact JPEG passed;",
                  len(jpg), "bytes;", chunk_count, "chunks; SHA-256", hashlib.sha256(jpg).hexdigest())
        finally:
            proc.terminate()
            proc.wait(10)


async def main(jpg, score):
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        issue_certificate(folder)
        port, topic = free_port(), "birdcam/perch-01/photo/chunk"
        passwords = {u:secrets.token_urlsafe(20) for u in ("device","album","viewer")}
        users = folder/"users"
        users.write_text("".join(u+":"+custom_app_context.hash(passwords[u], rounds=1500)+"\n"
                                 for u in ("device","album")), encoding="ascii")
        broker = Broker({"listeners":{"default":{"type":"tcp","bind":f"127.0.0.1:{port}","ssl":True,
                    "certfile":str(folder/"cert.pem"),"keyfile":str(folder/"key.pem")}},
                "plugins":{__name__+".AlbumReceipts":{},
                    "amqtt.plugins.authentication.FileAuthPlugin":{"password_file":str(users)},
                    "amqtt.plugins.topic_checking.TopicAccessControlListPlugin":{
                        "publish_acl":{"device":[topic]},"acl":{"album":[topic]}}}})
        await broker.start()
        try:
            receipts = broker.plugins_manager.get_plugin("AlbumReceipts").received
            await asyncio.to_thread(exchange, folder, port, topic, passwords, jpg, score, receipts)
        finally:
            await broker.shutdown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("jpeg", type=Path)
    parser.add_argument("score", type=int, help="Recorded bird score (650–1000)")
    args = parser.parse_args()
    asyncio.run(main(args.jpeg.read_bytes(), args.score))
