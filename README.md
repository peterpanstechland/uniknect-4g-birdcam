# 鸟来了，手机怎么知道？我的 4G 观鸟器

小鸟在栖木上停留几秒，XIAO ESP32S3 Sense 会把识别到鸟的那一帧留在相机里。通过筛选的原图经串口交给移远 UniKnect EC200U，走 4G 上传到移远 IoT，再由自己的网页相册同步到手机。观鸟器不需要 STM32 底板。

[五分钟演示 PPTX](presentation/BirdCam-4G.pptx) · [讲稿与现场问答 PDF](output/pdf/4G观鸟器-五分钟讲稿与现场问答.pdf) · [55 秒介绍视频](docs/bird-camera-article/UniKnect-BirdCam-Intro.mp4) · [相机 Wi-Fi 二维码](private/BirdCam-30FD.png)

> **私有资料**　二维码能直接读出这台设备的 Wi-Fi 密码。请勿把整个仓库或历史提交公开。对外分享请单独下载演示稿、视频或源码包，勿转发真实入网码。

![观鸟器实板与镜头前的鸟图](docs/bird-camera-pgc/images/02-prototype.jpg)

## 现场演示

1. 在相机附近打开[这台 XIAO 的入网二维码](private/BirdCam-30FD.png)，用手机扫码连接 **BirdCam-30FD**。手机提示没有互联网时选择保持连接，再打开 [192.168.4.1](http://192.168.4.1/)。换用另一块 XIAO 时，请按新板的启动日志获取热点名和密码。
2. 让一张清晰的鸟图占画面约一半。看到绿框后移开鸟图，观察本轮分数和最近命中图的变化。记下网页下方「最近一张送往 4G 的照片」的编号。
3. 手机切回移动网络，登录[4G 观鸟相册](https://emqx.robomon.cn/bird-album/)，核对编号和原图。相机的最新命中可能晚于实际发送的那一帧。设备空闲时约每两分钟上报一次状态。
4. 没有设备时，下载[离线演示](output/观鸟器-离线取景演示.html)，在浏览器中打开，依次切换空场、鸟入镜、鸟飞走和冷却期。离线演示的进度是示例。

## 做一台自己的观鸟器

| 想做什么 | 从这里开始 |
| --- | --- |
| 接线、烧录和配置云端 | [两块板搭建指南](perch/cellular/快速开始.md) · [串口接线图](perch/cellular/xiao-ec200-wiring.png) · [J307 定位与供电提醒](output/J307.png) |
| 编译和更新程序 | [ESP-IDF 工程](perch/cellular/) · [相机代码](perch/cellular/main/) · [EC200U 入口](perch/cellular/ec200/main.py) · [串口转发](perch/cellular/gateway/bird_link.py) |
| 部署照片相册 | [相册程序](perch/cellular/gallery/) · [上传规则和排查](perch/cellular/识别与收图.md) |
| 下载已编译的固件 | [2026-12-18 固件、源码和校验清单](output/BirdCam-Portal-20261218.zip) |
| 用 Laserbox 切外壳 | [四张 300 × 200 × 2 mm 亚克力板](open-perch-4g-4sheet/) · [装配图和孔距核对纸样](open-perch-4g-4sheet/output/pdf/OpenPerch-4G-A4.pdf) · [SolidCraft、STEP、SVG 和 DXF 打包下载](open-perch-4g-4sheet/OpenPerch-4G-4sheet-Laserbox.zip) |

在克隆副本里进入 `perch/cellular`，可以先在独立 Python 环境跑离线测试。

```sh
python -m pip install -r gallery/requirements.txt Pillow pyserial
python check_delivery.py
python tests/portal.py
```

产品密钥、设备配置、相册密码、数据库、SSH 密钥、闪存备份和移远专有 SDK 均不随仓库提供。按搭建指南取得对应 SDK，并用示例配置创建本机文件。项目采用移远云转发。直连 MQTT 目前仅为联调路径，实测的模组固件不能可靠校验服务端主机名。

## 实测和版本说明

[室内 4G 实测](output/观鸟器-实板验收.md)中，一张 18,025 字节的照片被拆成 47 片。相机发出的 JPEG 与手机相册中的原图 SHA-256 相同。样张来自相机拍摄的屏幕鸟图。户外效果、续航、外壳试切和断电恢复仍需实测。

演示稿、文章和视频保留了制作当时的实测记录。第 4 页讲的是早期的 65% 门槛。当前固件保留 65% 的本地门槛，65% 至不足 80% 的画面还需连续两帧在 8 秒内出现重叠的鸟框。达到 80% 可直接提交。模型同时检测到人时不传图，上一张未传完及传完后 30 秒内也不会重复提交。模型只判断有没有鸟，不区分鸟种。GPS 标注还未接入此版相机。

## 视频、图文和样张

- [实板接线视频](docs/bird-camera-article/UniKnect-BirdCam-hardware.mp4) · [23 秒识别与回传演示](docs/bird-camera-demo-20261212/00-bird-camera-demo.mp4) · [空场对照和命中记录](docs/bird-camera-demo-20261212/)
- [五张回传照片](output/pdf/bird-camera-samples.pdf) · [XIAO 命中记录](output/XIAO-命中与发送.png) · [手机收图记录](output/手机相册-4G实测.png)
- [制作实录](docs/bird-camera-article/观鸟器制作实录.md) · [移远社区原帖](https://forumschinese.quectel.com/t/topic/17622) · [项目图解](docs/bird-camera-pgc/移远创客造物志-4G观鸟器.md)
- [观鸟为什么这么迷人](output/pdf/移远创客造物志-观鸟为什么这么迷人.pdf) · [科普报道与出处](docs/birdwatching-feature/) · [小鸟照相馆](docs/birdwatching-column/小鸟照相馆-移远创客造物志.md)

![七页演示稿预览](presentation/preview.png)

[SHA256SUMS.txt](SHA256SUMS.txt) 列出本次归档文件的校验值。
