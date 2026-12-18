# 4G 鸟笼相册

XIAO ESP32S3 Sense 用乐鑫 ESP-DL 的量化 YOLO11n 在板上识别 `bird`，模型输入为 320 × 320。先检查全图，鸟类得分不足 0.65 时，再检查同一帧的一处局部。优先放大鸟候选框附近；没有候选时按轮次查看画面的不同区域。本地识别门槛为 65%。新版将检测到人的画面留在本地。达到 80% 可直接提交，65% 至不足 80% 时需连续两帧在 8 秒内出现重叠的鸟框。网关传输期间继续识别，成功交付后至少间隔 30 秒才传下一张。模型将各鸟种归为同一类。[乐鑫模型说明](https://github.com/espressif/esp-dl/tree/master/models/coco_detect)

```text
日常运行：XIAO 检测到鸟 → UART → EC200U → 4G → 移远 IoT → 阿里云相册自动同步 → 手机
单张直连测试：XIAO → EC200U → 4G → 自有 MQTT broker → 同一相册
```

手机登录 [观鸟相册](https://emqx.robomon.cn/bird-album/)。供电、同步服务及实机结果见[操作记录](MQTT-操作记录.md)。社区复现请从[两板版搭建与验收](快速开始.md)开始。

**12 月 14 日源码更新**　XIAO 先向独立的 2 MiB NVS 分区保存一张待发 JPEG，重启后以同一编号重新发送。相册首页可显示最近一张未完成照片的实收片数。已完成编译和离线回归，尚待实板换电源测试。此次分区表有变化，升级请完整执行 `idf.py -p COM号 flash`，只刷应用无法启用新分区。在已有配置中检查 `CONFIG_NVS_ALLOCATE_CACHE_IN_SPIRAM=y`。旧版已丢失的分片需要原图才能补齐。

## 去掉 STM32 后的接线

适用于 QADP-EC200UCNAA-Arduino V1.1。断电后把 EC200U 扩展板从 NUCLEO 上拔下，用扩展板的 Arduino 数字排针连接。D1 和 D0 的印字以外接主控的方向命名，板上 Q301、Q302 已转换电平。电平转换使用扩展板自产的 3.3 V，串口只接下表三根线。[原理图第 2、3 页](https://github.com/quectel-develop/uniknect-micropython/tree/8f8a66f20c29fc6b376bcefd91486bd30d8a9a3d/docs/schematics)

| XIAO ESP32S3 Sense | EC200U 扩展板 | 信号方向 |
|---|---|---|
| D6 / GPIO43 / TX | D1 | XIAO → EC200U 主串口 RX |
| D7 / GPIO44 / RX | D0 | EC200U 主串口 TX → XIAO |
| GND | GND | 共地 |

J308 分别短接 **1–3、2–4**，让 D1/D0 通向模组主串口。避开 J307 的模组原始串口引脚。XIAO 用自己的 USB 供电，扩展板用 5 V、至少 2 A 的独立电源，S201 拨到 DC/USB。装好 SIM，按实际用卡选择 S501，主天线接 J101。若模组未开机，使用 S204 电源键。扩展板的 J401 是模组原生 USB，可接电脑核对版本。[套件接线与供电](快速开始.md)

## 在 EC200U 上运行照片网关

1. XIAO 使用现有的观鸟固件，检测达到 0.65 时才从 D6/D7 提供这张 JPEG。串口参数为 115200、8N1，双方使用照片分块协议。
2. 用 J401 读取型号和版本。本套件实机原程序为标准 AT 版 `EC200UCNAAR03A17M08`。模组用 QuecPython 运行照片网关，云客户端单独安装为 `/usr/Qth`。移远技术支持发布的 CNAA V0004 包内镜像标识为 `EC200UCNAAR03A04M08_OCPU_QPY`。从标准 AT 切换时会覆盖原模组程序。[CNAA 固件来源](https://forums.quectel.com/t/support-for-ec200u-cnaa-ec200u-cnla/11354/12) · [官方固件烧录说明](https://developer.quectel.com/doc/quecpython/Getting_started/zh/4G/flash_firmware.html)
3. 在移远下载中心选择「模组开发 → LTE Cat.1 模组 → EC200UCN → SDK」，下载资源 487「QthSDK-Py-2.1.1」，解压后将整个 `Qth` 目录上传到模组 `/usr/`。在 USB REPL 运行 `from usr import Qth` 验证安装。将[配置模板](ec200/bird_config.example.py)复制为 `bird_config.py`，本机填写鸟笼产品的 ProductKey、ProductSecret，确认安全 MQTT 地址与产品区域一致。将配置、[bird_link.py](gateway/bird_link.py) 和 [EC200U 的 main.py](ec200/main.py) 一并放进 `/usr/`。[官方下载中心](https://iot.quectelcn.com/download) · [Qth 脚本安装](https://iot-cloud-docs.quectel.com.cn/document/quecPythonSpeediness01) · [透传 API](https://iot-cloud-docs.quectel.com.cn/document/quecPythonAPI05)
4. 在移远云创建或选择鸟笼专用的蜂窝 MQTT 产品，准备激活额度，启用该产品的「透传－设备上行数据」AMQP 订阅。将平台实际显示的 DeviceKey 填入相册的 `QUEC_DEVICE`。SDK 连接后，EC200U 通过 `Qth.sendTrans(1, packet)` 逐块发送，所有调用成功后才向 XIAO 回复 `DONE`。完整送达以相册重组并通过 CRC 的 JPEG 为准。手机打开下文的 HTTPS 相册地址即可查看。

## 使用原套件 STM32 网关

两板分别供电，断电接三根线。XIAO 的 **D6/TX → NUCLEO CN9-4（PD6/RX）**，**D7/RX → CN9-6（PD5/TX）**，**GND → CN9-12**。网关用 USART2 收照片，USART6 通 EC200U。扩展板插好可用 SIM，选择对应卡槽并接 J101 主天线，J308 短接 1–3、2–4。扩展板供电按套件说明配置。前端检测可直接在内存里工作。[套件接线与供电](快速开始.md)

1. **XIAO** 使用 ESP-IDF 5.5.2 编译本目录（`idf.py build`），确认串口后运行 `idf.py -p COM号 flash`。烧录会替换 XIAO 的当前应用及分区表。默认阈值在 [bird_gate.hpp](main/bird_gate.hpp)。
2. **UniKnect 底板**运行带 `Qth` 的[移远官方 MicroPython 固件](https://github.com/quectel-develop/uniknect-micropython/releases)。已在运行其他 STM32 应用的底板需要先备份并切换固件。在移远开发者中心创建或选择本鸟笼的蜂窝 MQTT 产品，准备激活额度和一个专用 DeviceKey。将 [配置模板](gateway/bird_config.example.py) 复制为 `bird_config.py`，在本地填写本产品的 ProductKey、ProductSecret 和 DeviceKey，以及对应区域的安全 MQTT 地址。将它、[bird_link.py](gateway/bird_link.py) 和 [main.py](gateway/main.py) 放到 STM32 文件系统的 `/flash/` 并复位。设备使用 `Qth.sendTrans(1, ...)` 上报二进制。这里按中国区配置，实机须确认 `Qth.state()` 已连接。[官方 UniKnect Qth 示例](https://github.com/quectel-develop/uniknect-micropython/blob/master/modules/cloud/test_uplink_downlink/example_lte.py)
3. **移远云**在 SaaS 管理中创建消息队列和该产品的消息订阅规则，订阅「透传－设备上行数据」，启用订阅。物模型和透传产品均可在该通道上报。记下队列名、该 SaaS 的 AccessKey 和 AccessSecret。它们只配置在相册服务上。[订阅概述](https://iot-cloud-docs.quectelcn.com/document/AMQPinfo) · [接入和签名](https://iot-cloud-docs.quectelcn.com/document/AMQPtoC) · [RAW/UPLINK 数据格式](https://iot-cloud-docs.quectelcn.com/document/dataFormatDefinition)

## 手机实时取景

给 XIAO 上电后，在手机 Wi-Fi 列表连接 `BirdCam-XXXX`。每块板的热点名和独立密码会在启动时打印到 USB 串口（115200）。第一次生成的密码保存在板上，重启后可继续使用。手机若提示热点无法上网，选择保持连接。

在浏览器打开 <http://192.168.4.1/>，边看画面边调整镜头，使栖木落在画面中央。页面连续播放 640 × 480 的相机画面，并显示最近一次检测到鸟的时间和置信度。连续数秒收不到新帧时，页面把上一帧变暗并显示重连提示，连接恢复后自动继续。其他 MJPEG 播放器可打开 `/stream.mjpg`，支持两个流客户端。EC200 只传模型选中的照片。

## 电脑 USB 取景

把 XIAO 插在电脑上，用带有 pyserial 的 Python 运行 `python usb_view.py --port COM29`（其他电脑用实际端口）。浏览器打开 <http://127.0.0.1:8765/>。这是电脑的本地服务，画面走 USB，可以同时用电脑原有的网络上网。关闭取景页后，服务空闲约 3 秒会释放串口；在前台运行时按 Ctrl+C 可停止服务。

## 手机看照片

在能长期在线的服务器上运行 [gallery.py](gallery/gallery.py)。本观鸟器使用 HTTPS 从移远读取指定产品、设备的上行记录，约每 20 秒查询一次。首次回看的小时数由 `BIRD_HISTORY_LOOKBACK_HOURS` 指定，默认 1，当前阿里云部署设为 6。重启后从上次进度续读。相册把通过长度和 CRC 校验的完整 JPEG 保存到 SQLite，按手机时区显示云端消息时间，每页 30 张。登录名为 `bird`。[移远设备历史上下行查询](https://iot-cloud-docs.quectel.com.cn/api/doc/1/datastorageDataHistoryPost)

在服务器的 `gallery` 目录运行 `python -m pip install -r requirements.txt`。通过服务器环境配置以下变量，再运行 `python gallery.py`。

| 变量 | 填写内容 |
|---|---|
| `QUEC_ACCESS_KEY`、`QUEC_ACCESS_SECRET` | 移远 SaaS 订阅凭据 |
| `QUEC_SOURCE` | 本机设为 `https`。已有 AMQP 部署可沿用默认的 `amqp` |
| `BIRD_SOURCE` | 当前阿里云服务设为 `mqtt+https`，一边订阅自有 MQTT，一边读取移远的照片记录 |
| `QUEC_QUEUE` | 使用 AMQP 时填写消息队列名称 |
| `QUEC_PRODUCT`、`QUEC_DEVICE` | 与网关一致的 ProductKey 和 DeviceKey |
| `BIRD_VIEW_PASSWORD` | 自设的相册登录密码 |
| `BIRD_DB` | 可选，照片库的持久化路径，默认为当前目录的 `birds.sqlite` |

服务默认监听 `127.0.0.1:8080`。手机远程查看时，将已有 HTTPS 域名反向代理到该地址。例如，域名解析到服务器且已安装 Caddy 后，把下列配置的示例域名替换为自己的域名并加载配置。手机用浏览器打开这个 HTTPS 地址，使用相册密码登录。

```caddyfile
birds.example.com {
    reverse_proxy 127.0.0.1:8080
}
```

## 联调

- EC200U-CNAA 实板已从 `EC200UCNAAR03A17M08` 切换到 `EC200UCNAAR03A04M08_OCPU_QPY`。两板串口已双向验证，移远 HTTPS 设备历史回读得到 5 张完整 JPEG。最新测试原图为 33,202 字节，87 个分片，CRC32 为 `692c3bbf`。[实拍和录像记录](../../docs/bird-camera-demo-20261212/README.md)
- 让栖木占据画面中央，先对着空笼，再将一张清晰鸟照放到栖木处。只有模型命中才发起照片传输。模型可能漏掉远处小鸟，也可能误判，需用实地的鸟和空笼照校准阈值。
- 核对 XIAO 串口的照片编号、网关的 `Cloud send accepted` 和相册里的 JPEG。相册地址使用去掉中间连字符的同一编号。网关日志表示发送端已获得确认，相册校验通过后才会显示完整照片。
- 网关逐块请求 JPEG 并重试，云端按编号和偏移重组，处理重复和乱序。待发位只容纳一张，等待网关确认期间仍会识别，后续命中不排队。用 `restored` 日志确认重启恢复。若日志出现 `RAM-only uploads` 或 `photo save failed`，该次断电前请等到完整照片入库。
- 取景页显示最近一轮推理的候选分数，以及上次达到门槛的时间。模型后处理没有返回鸟候选时显示“本轮未发现鸟候选”。USB 串口约每 10 秒打印一次 `inference`，命中时立即打印；`full bird` 是整帧分数，`best bird` 是这一轮的最高鸟类分数。
- [离线回归](check_delivery.py) 覆盖串口、Qth 分片和模拟移远消息到网页的路径。独立 MQTT 实板连接用户服务器以及手机通过外网访问，需按[直连操作记录](MQTT-操作记录.md)验收。

