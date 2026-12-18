# Copy to /usr/bird_config.py on the EC200U. Use a broker account limited to publishing this topic.
TRANSPORT = "mqtt"
MQTT_HOST = ""
MQTT_PORT = 8883
MQTT_CLIENT_ID = "birdcam-perch-01"
MQTT_TOPIC = "birdcam/perch-01/photo/chunk"
MQTT_USER = ""
MQTT_PASSWORD = ""
# Optional ussl settings supported by the installed QuecPython firmware.
MQTT_SSL_PARAMS = {}
