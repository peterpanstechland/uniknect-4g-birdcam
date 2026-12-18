# 自有 MQTT 联调备忘

当前设备默认通过移远 IoT 转发。自有 MQTT 路径只用于联调。测试时这版 EC200U 未能可靠核验服务端主机名，请勿给它配置长期发布凭据。

## 1. 在自己的 broker 准备一个设备主题

记录能从 SIM 所在网络访问的 broker 域名、MQTT over TLS 的 TCP 端口（示例为 8883）和主题。以下示例使用 `birdcam/perch-01/photo/chunk`。给 EC200U 一个可发布该主题的账号，给相册另一个可订阅该主题的账号。每台设备用独立主题。本版相册实例及数据库对应一台设备。

相册使用固定 MQTT 客户端 ID 和持久会话，先启动相册并确认订阅成功，再启动设备。需要相册短时离线补收时，在 broker 开启会话持久化并给离线队列留出容量。一张 33,202 字节的照片占 87 条消息。

## 2. 启动服务器相册

下面以有 systemd 的 Linux 主机为例。把本目录中的 `gallery/` 复制到服务器 `/opt/bird-gallery/`，在该目录执行：

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
sudo install -m 600 mqtt.env.example /etc/bird-gallery.env
sudoedit /etc/bird-gallery.env
```

在配置里填入 `BIRD_MQTT_HOST`、端口、主题、相册订阅账号及密码，另设 `BIRD_VIEW_PASSWORD` 给手机登录。broker 采用私有 CA 时，把 PEM 根证书放在服务可读位置并填写 `BIRD_MQTT_CA`。将 `BIRD_DB` 设为 `/var/lib/bird-gallery/birds.sqlite`，保留 `BIRD_SOURCE=mqtt`。可用 `BIRD_MQTT_CLIENT_ID` 指定固定订阅者 ID。

将以下服务配置保存为 `/etc/systemd/system/bird-gallery.service`：

```ini
[Unit]
Description=Bird photo gallery
After=network-online.target
Wants=network-online.target

[Service]
DynamicUser=yes
StateDirectory=bird-gallery
WorkingDirectory=/opt/bird-gallery
EnvironmentFile=/etc/bird-gallery.env
ExecStart=/opt/bird-gallery/.venv/bin/python /opt/bird-gallery/gallery.py
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now bird-gallery
sudo journalctl -u bird-gallery -n 30
```

看到 `Subscribed to the bird photo topic at QoS 1` 表示 broker 已接受订阅。网页默认在服务器 `127.0.0.1:8080`。通过已有 HTTPS 站点反向代理到该地址，手机打开实际域名，用 `bird` 和网页密码登录。反向代理示例见[相册配置](README.md#手机看照片)。

## 3. 配置 EC200U

1. 在电脑上保存当前 EC200U 的 `/usr/main.py`、`/usr/bird_link.py` 和私有配置 `/usr/bird_config.py`，便于恢复原移远网关。
2. 将 [直连模板](ec200/bird_config.mqtt.example.py)复制为本地 `bird_config.py`。填 broker 域名、TLS 端口、相同的主题和设备发布账号。设备的 `MQTT_CLIENT_ID` 与相册订阅者 ID 分开。保留 `TRANSPORT = "mqtt"`。
3. 用 QPYcom 连接 EC200U 的 USB REPL，确认 `from umqtt import MQTTClient` 和 `import checkNet` 均成功。在模块的 `/usr/` 上传 [bird_link.py](gateway/bird_link.py)、[bird_mqtt.py](ec200/bird_mqtt.py)、私有的 `bird_config.py` 和 [main.py](ec200/main.py)，再重启 EC200U。若固件缺少内置 umqtt，按移远文档将其官方 `umqtt.py` 放入 `/usr/`，网关会从该位置导入。[QuecPython MQTT 接口](https://developer.quectel.com/doc/quecpython/API_reference/en/networklib/umqtt.html)
4. 直连模式使用 TLS。确认证书中的主机名与域名匹配，并用测试账号核验实际固件对无效服务器证书的拒绝行为。双向 TLS 的客户端证书和密钥可通过模板的 `MQTT_SSL_PARAMS` 传入，具体取决于模组固件。[QuecPython TLS 接口](https://developer.quectel.com/doc/quecpython/API_reference/en/networklib/ussl.html)

上面的切换发生在 EC200U；XIAO 继续使用原有识别程序。恢复先前保存的三个文件并重启即可切回移远。

## 4. 验收设备、服务器、手机

1. 通过 USB 取景确认一只鸟在画面中央。触发上传后保持两板供电，查看 EC200U 的 `Cloud send accepted` 记录。这里表示 broker 已确认该照片的所有 QoS 1 分片。
2. 相册日志出现 `Stored a complete MQTT photo` 表示服务器收齐分片、校验整图 CRC32 并入库。打开网页中的原图核对现场画面。页面在前台每 10 秒检查新照片。
3. 在手机上关闭 Wi-Fi，使用移动数据打开自己的 HTTPS 域名。看到刚拍的新照片后，再记录实测时间、分数、字节数以及实测域名。部署前的本机回放证据单列。

## 5. 在本机复现 MQTT 传图

从本文所在的 `perch/cellular` 目录，在独立的桌面 Python 3.13 虚拟环境运行：

```sh
python -m pip install -r gallery/requirements.txt amqtt==0.11.3 cryptography Pillow
python tests/mqtt_delivery.py ../../docs/bird-camera-demo-20261212/cloud-photos/cloud-014339-692c3bbf.jpg 731
python check_delivery.py
```

脚本在回环地址启动临时 TLS broker 和真正的网页服务，使用独立的发布、订阅账号。以已拍到的 JPEG 模拟 XIAO 的串口响应，在桌面用 Paho 代替固件中的 umqtt 客户端，运行网关的取片与发送代码。随后重复发送同一照片编号，从需登录的网页取回原图，逐字节比较并检查只生成一条照片记录。测试结束时关闭临时服务。

本次网页取回文件的 SHA-256 为 `3036ef8eae9c91e95ab5330a29cd7c449db631eb9c6876293e0efaaeed3a57a2`。

## 主题载荷

MQTT 3.1.1、QoS 1、`retain=false`。每个消息是二进制 `BRD1` 包，包头格式为网络字节序 `>4s8sIIIH`。字段依次为四字节魔数、八字节照片 ID、原图字节数、整图 CRC32、当前片偏移、0–1000 的鸟类分数，后接最多 384 字节 JPEG 数据。消息按照片 ID 和偏移去重，收齐并通过校验后才出现在相册。已拍样例对应 0.731，即线上的整数 731。
