"""Offline camera status and matched photo transport. Run python tests/portal.py."""
import base64
import binascii
import json
from pathlib import Path
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from gallery.gallery import initialize, make_app, store_packet, store_chunk, HEADER
from gateway.bird_link import status_packet, run_offers
from usb_view import Camera
from types import SimpleNamespace

class Stop(Exception):
    pass

def test_cloud(path):
    initialize(path)
    c = make_app(path, "test").test_client()
    assert c.get("/observer.json").status_code == 401
    headers = {"Authorization": "Basic "+base64.b64encode(b"bird:test").decode()}
    status = lambda: c.get("/observer.json", headers=headers).json
    assert status()["sample"] is None
    for invalid in [b"BSTAT 2 3 650 750 0", b"BSTAT 30 0 0 750 1",
                    b"BSTAT 0 0 1100 0 -1", b"bad", b"BSTAT 2 0 abc 0 -1"]:
        assert status_packet(invalid) is None
    packets = []
    lines = iter([b"BSTAT 2 0 0 0 -1\n", b"BSTAT 55 8 222 851 12\n"])
    def read():
        line = next(lines, None)
        if line is None: raise Stop()
        return line
    try:
        run_offers(SimpleNamespace(readline=read), lambda o: False, packets.append)
    except Stop:
        pass
    assert packets == [b"BRS1 2 0 0 0 -1", b"BRS1 55 8 222 851 12"]
    for i in [0,1,0]:
        assert not store_chunk(path, base64.b64encode(packets[i]).decode(),1000+i)
    assert status()["sample"] == dict(stamp=1001,frames=55,hits=8,candidate=222,score=851,age=12)
    assert status()["total"] == 0 and not status()["pending"]
    try:
        store_packet(path,b"BRS1 2 0 5000 0 -1",3421)
        assert False
    except ValueError:
        pass
    raw = b"\xff\xd8" + b"X"*1000 + b"\xff\xd9"
    tag = bytes.fromhex("1234567800000001")
    for pos in [384,384,768,0]:
        p = HEADER.pack(b"BRD1",tag,len(raw),binascii.crc32(raw),pos,851)
        stored = store_packet(path,p+raw[pos:pos+384],2222)
        if pos == 384:
            assert status()["pending"] == dict(received=1,expected=3,id=tag.hex(),stamp=2222,score=851)
            assert c.get("/photo/"+tag.hex(),headers=headers).status_code == 404
        assert stored == (pos==0)
    assert status()["latest"]["id"] == tag.hex() and not status()["pending"]
    page = c.get("/",headers=headers).get_data(as_text=True)
    assert '12345678-00000001' in page and '85.1%' in page
    assert c.get("/photo/"+tag.hex(),headers=headers).data == raw
    assert "no-store" in c.get("/observer.json",headers=headers).headers["Cache-Control"]

class FakeUSB:
    def reset_input_buffer(self):
        self.buf=b""
    def write(self,cmd):
        op,token,*keys=cmd.split()
        self.buf = b"diagnostic log\n"
        if op == b"STAT":
            self.buf += b"@BIRDSTATUS "+token+b' {"v":2,"age":1}\n'
        elif keys==[b"00000000"]:
            self.buf += b"@BIRDMISS "+token+b"\n"
        else:
            data=b"\xff\xd8test\xff\xd9"
            self.buf+=b"@BIRDCANDIDATE %s 0.1200\n@BIRDFRAME %s %u %08x 1 0.85 %s\n"%(
                token,token,len(data),binascii.crc32(data),base64.b64encode(data))
    def close(self):
        pass
    @property
    def in_waiting(self):
        return min(11,len(self.buf))
    def read(self,n):
        chunk,self.buf=self.buf[:n],self.buf[n:]
        return chunk

def test_usb():
    c=Camera(None,None)
    c.connection=FakeUSB()
    assert json.loads(c.frame(b"STAT"))["age"]==1
    for command,key in [(b"LAST",b"ab12ab12"),(b"SHOT",b"12345678-00000001"),(b"VIEW",b"")]:
        assert c.frame(command,key)==(b"\xff\xd8test\xff\xd9",1,.85,.12)
    assert c.frame(b"LAST",b"00000000") is None

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        test_cloud(Path(tmp)/"test.sqlite")
    test_usb()
    print("Passed: telemetry, replay ordering, incomplete photo metadata, authorization, USB status and snapshots.")

