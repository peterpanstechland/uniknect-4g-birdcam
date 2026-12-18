"""UniKnect STM32 gateway entry point."""
from bird_link import run


def main():
    import Qth
    import pyb
    from bird_config import PRODUCT_KEY, PRODUCT_SECRET, DEVICE_KEY, MQTT_URL

    uart = pyb.UART(2, 115200, timeout=160, timeout_char=25, read_buf_len=2048)
    Qth.init()
    if not (Qth.setProductInfo(PRODUCT_KEY, PRODUCT_SECRET) and Qth.setDK(DEVICE_KEY)
            and Qth.setServer(MQTT_URL)):
        raise RuntimeError("Check bird_config and Qth server URL")
    Qth.start()
    try:
        run(uart, Qth.state, Qth.sendTrans)
    finally:
        Qth.stop()


if __name__ == "__main__":
    main()
