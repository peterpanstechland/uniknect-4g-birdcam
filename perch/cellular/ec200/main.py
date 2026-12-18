"""QuecPython entry point on the EC200U, with the official QthSDK-Py package."""
try:
    import utime as time
except ImportError:
    import time


class CameraUART:
    """Keep bytes following a DATA header for the following binary read."""

    def __init__(self, port):
        self.port = port
        self.buffer = b""
        self.discard_line = False

    def write(self, data):
        return self.port.write(data)

    def _fill(self):
        available = self.port.any()
        if available > 0:
            self.buffer += self.port.read(min(available, 512)) or b""
        else:
            time.sleep_ms(5)

    def readline(self):
        start = time.ticks_ms()
        while time.ticks_diff(time.ticks_ms(), start) < 150:
            end = self.buffer.find(b"\n")
            if end >= 0:
                line, self.buffer = self.buffer[:end+1], self.buffer[end+1:]
                if self.discard_line or end > 95:
                    self.discard_line = False
                    continue
                return line
            if len(self.buffer) > 95:
                self.discard_line = True
                self.buffer = b""
            self._fill()
        return b""

    def read(self, count):
        if not self.buffer:
            self._fill()
        data, self.buffer = self.buffer[:count], self.buffer[count:]
        return data


def serve(port, sdk, config, link):
    if not (config.PRODUCT_KEY and config.PRODUCT_SECRET and config.SERVER):
        print("Bird gateway waiting for product configuration in /usr/bird_config.py")
        return
    if sdk.init() is False:
        raise RuntimeError("Qth initialization failed")
    if not (sdk.setProductInfo(config.PRODUCT_KEY, config.PRODUCT_SECRET)
            and sdk.setServer(config.SERVER)):
        raise RuntimeError("Check bird product and secure MQTT server")
    if sdk.start() is False:
        raise RuntimeError("Qth connection setup failed")
    try:
        link.run(CameraUART(port), sdk.state, sdk.sendTrans)
    finally:
        sdk.stop()


def main():
    from machine import UART
    from usr import bird_link, bird_config

    port = UART(UART.UART2, 115200, 8, 0, 1, 0)
    try:
        transport = getattr(bird_config, "TRANSPORT", "quectel")
        if transport == "mqtt":
            from usr import bird_mqtt
            bird_mqtt.run(CameraUART(port), bird_config, bird_link)
        elif transport == "quectel":
            from usr import Qth
            serve(port, Qth, bird_config, bird_link)
        else:
            raise ValueError("Unknown bird gateway transport")
    finally:
        port.close()


if __name__ == "__main__":
    main()
