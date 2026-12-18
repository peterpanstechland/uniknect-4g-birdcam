try:
    import ubinascii as binascii
    import ustruct as struct
    import utime as time
except ImportError:
    import binascii
    import struct
    import time

CHUNK = 384
MIN_SCORE = 650


def crc32(data):
    # Some MicroPython builds omit binascii.crc32.
    value = 0xffffffff
    for byte in data:
        value ^= byte
        for _ in range(8):
            value = (value >> 1) ^ (0xedb88320 if value & 1 else 0)
    return value ^ 0xffffffff


def parse_offer(line):
    fields = line.split()
    if len(fields) != 5 or fields[0] != b"BIRD":
        return None
    name = fields[1]
    if len(name) != 17 or name[8:9] != b"-":
        return None
    try:
        tag = binascii.unhexlify(name[:8] + name[9:])
        size, checksum, score = int(fields[2]), int(fields[3], 16), int(fields[4])
    except (ValueError, TypeError):
        return None
    if len(tag) != 8 or not (4 <= size <= 96000 and MIN_SCORE <= score <= 1000
                            and 0 <= checksum <= 0xffffffff):
        return None
    return name, tag, size, checksum, score


def get_chunk(uart, name, offset, length):
    uart.write(b"GET %s %d\n" % (name, offset))
    started = time.ticks_ms()
    while time.ticks_diff(time.ticks_ms(), started) < 2000:
        fields = (uart.readline() or b"").split()
        if len(fields) != 5 or fields[0] != b"DATA":
            continue
        try:
            at, count, crc = int(fields[2]), int(fields[3]), int(fields[4], 16)
        except ValueError:
            return None
        if not 0 < count <= CHUNK:
            return None
        data = bytearray()
        while len(data) < count and time.ticks_diff(time.ticks_ms(), started) < 2000:
            data.extend(uart.read(count - len(data)) or b"")
        if (fields[1] == name and at == offset and count == length and
                len(data) == count and crc32(data) == crc):
            return data
    return None


def forward(uart, offer, send):
    name, tag, size, checksum, score = offer
    for offset in range(0, size, CHUNK):
        length = min(CHUNK, size - offset)
        for attempt in range(4):
            chunk = get_chunk(uart, name, offset, length)
            if chunk is not None:
                header = struct.pack(">4s8sIIIH", b"BRD1", tag, size, checksum, offset, score)
                try:
                    if send(1, header + bytes(chunk)):
                        break
                except OSError:
                    # A transient modem error must not terminate the UART listener.
                    print("Cloud write interrupted", name, offset)
            time.sleep_ms(350 * (attempt + 1))
        else:
            return False
    uart.write(b"DONE %s\n" % name)
    return True


def status_packet(line):
    # Optional XIAO heartbeat. No pictures or credentials in these records.
    fields = line.split()
    if len(fields) != 6 or fields[0] != b"BSTAT" or len(line) > 84:
        return None
    try:
        frames, hits, sample, last, age = [int(x) for x in fields[1:]]
    except ValueError:
        return None
    if not (0 <= hits <= frames <= 4294967295 and -1 <= sample <= 1000 and
            -1 <= age <= 2147483647 and
            ((hits == 0 and last == 0 and age == -1) or
             (hits > 0 and MIN_SCORE <= last <= 1000 and age >= 0))):
        return None
    return b"BRS1 " + b" ".join(fields[1:])


def run_offers(uart, deliver, report=None):
    last_done = None

    while True:
        line = uart.readline() or b""
        if report and line.startswith(b"BSTAT "):
            packet = status_packet(line)
            if packet:
                try:
                    report(packet)
                except OSError:
                    pass  # Loss of a sample must not stop photo uploads.
            continue
        offer = parse_offer(line)
        if not offer:
            continue
        if offer == last_done:
            uart.write(b"DONE %s\n" % offer[0])
        elif deliver(offer):
            last_done = offer
            print("Cloud send accepted", offer[0])


def run(uart, online, send):
    run_offers(uart, lambda offer: online() and forward(uart, offer, send),
               lambda packet: online() and send(1, packet))
