"""Publish one detected photo at a time to the operator's own MQTT broker."""


def deliver_photo(uart, offer, config, link, client_class):
    client = client_class(config.MQTT_CLIENT_ID.encode(), config.MQTT_HOST,
                          port=config.MQTT_PORT, user=config.MQTT_USER.encode(),
                          password=config.MQTT_PASSWORD.encode(), keepalive=60,
                          ssl=True, ssl_params=getattr(config, "MQTT_SSL_PARAMS", {}),
                          reconn=False)
    topic = config.MQTT_TOPIC.encode()

    def publish(qos, packet):
        result = client.publish(topic, packet, retain=False, qos=qos)
        # QuecPython releases return True/False or raise on failure and return None on success.
        return result is True or result is None

    try:
        if client.connect(clean_session=True) not in (0, None):
            return False
        return link.forward(uart, offer, publish)
    except Exception as error:
        print("Bird MQTT transfer interrupted", type(error).__name__)
        return False
    finally:
        try:
            client.disconnect()
        except Exception:
            try:
                client.close()
            except Exception:
                pass


def run(uart, config, link):
    import checkNet
    try:
        from umqtt import MQTTClient
    except ImportError:
        from usr.umqtt import MQTTClient

    if not all((config.MQTT_HOST, config.MQTT_USER, config.MQTT_PASSWORD,
                config.MQTT_TOPIC, config.MQTT_CLIENT_ID)):
        raise ValueError("Incomplete bird MQTT settings")
    if any(char in config.MQTT_TOPIC for char in ("+", "#", "\x00")):
        raise ValueError("Use a single concrete MQTT topic")

    def deliver(offer):
        stage, state = checkNet.waitNetworkReady(10)
        if stage != 3 or state != 1:
            return False
        return deliver_photo(uart, offer, config, link, MQTTClient)

    link.run_offers(uart, deliver)
