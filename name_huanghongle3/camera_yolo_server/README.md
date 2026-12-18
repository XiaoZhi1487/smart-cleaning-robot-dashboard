# YOLO 视觉服务（污渍识别标注 / 服务编号 7）

工业相机 MJPEG 流的逐帧 YOLO 污渍检测服务，运行在 Jetson（CUDA GPU）上，由
`robot_service_manager.py` 以 **7 号服务** 统一拉起/停止。

## 目录内容

| 文件 | 说明 |
|:---|:---|
| `camera_yolo_server.py` | 服务主程序（Flask + ultralytics YOLO + OpenCV + PIL） |
| `tesch_yolo.pt` | 主用模型（默认优先加载；类别 contusion / scratches / crack / spot） |
| `zsl_yolo.pt` | 备用模型（可通过 `--model` 指定） |

## 启动 / 停止

```bash
# 推荐：由服务管理器编号 7 启动（自动拉起依赖：相机 2 -> HTTP 视频流 3 -> YOLO 7）
python3 /home/nvidia/name_huanghongle3/robot_service_manager.py start 7
python3 /home/nvidia/name_huanghongle3/robot_service_manager.py stop 7
python3 /home/nvidia/name_huanghongle3/robot_service_manager.py restart 7

# 或交互式菜单里输入 7 / s7 / k7
python3 /home/nvidia/name_huanghongle3/robot_service_manager.py

# 也可手动启动（默认即本机相机流 + 8083 端口 + 自动选 GPU）
python3 camera_yolo_server.py --camera http://127.0.0.1:8082/camera --port 8083 --device cuda:0
```

日志：`/tmp/yolo_vision.log`（`tail -f /tmp/yolo_vision.log`）

## 对外接口（端口 8083）

| 路径 | 说明 |
|:---|:---|
| `GET /camera` | 带标注的 MJPEG 视频流（平台前端 `<img>` 直接显示） |
| `GET /status` | 模型/服务健康状况（`loaded`、`error`、`names`、`model`、`device`） |
| `GET /info` | 服务配置；`camera_url` 为浏览器可访问的原始相机流地址（自动按请求 Host 推导，如 `http://192.168.0.2:8082/camera`） |
| `GET /detections` | 最新一帧检测统计（各类别数量、最高置信度） |
| `GET /uptime` | 设备开机时长（秒，直接读本机 `/proc/uptime`） |

访问地址：`http://192.168.0.2:8083/camera`（平台端默认 CAM 地址即此）。

## 常用参数

| 参数 | 默认 | 说明 |
|:---|:---|:---|
| `--camera` | `http://127.0.0.1:8082/camera` | 原始相机 MJPEG 流（本机 8082） |
| `--port` | `8083` | 标注流服务端口 |
| `--host` | `0.0.0.0` | 监听地址 |
| `--model` | 自动查找 `tesch_yolo_server.pt`→`tesch_yolo.pt`→`zsl_yolo.pt`→`yolo11n.pt` | 模型路径 |
| `--device` | `auto`（有 GPU 用 `cuda:0`） | `cuda:0` / `cpu` |
| `--imgsz` | `0`（模型默认） | 推理输入尺寸，调小可提速 |
| `--conf` | `0.7` | 置信度阈值 |
| `--public-camera` | 自动推导 | 前端访问原始相机流所用地址 |

## Jetson 端环境（已验证）

- JetPack 6.2.1 / Ubuntu 22.04 / Python 3.10.12
- torch 2.5.0a0+nv24.08（CUDA 12.6，`cuda True Orin`）、torchvision 0.20.0a0、ultralytics 8.3.213
- Flask 3.1.3、OpenCV 4.5.4、numpy 1.23.5、Pillow 9.0.1
- 中文字体：`/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc`（TTC 序号 2 = SC），找不到时自动回退英文标签
- 实测速度（1280×720，imgsz=640）：GPU 约 32 ms/帧（≈31 FPS），含编码约 42 ms/帧（≈24 FPS），显存约 39 MB

> 注意：机器无外网，**不要**在 Jetson 上执行 `pip install -U torch` 等命令，会覆盖 JetPack 自带的 CUDA 版 PyTorch。