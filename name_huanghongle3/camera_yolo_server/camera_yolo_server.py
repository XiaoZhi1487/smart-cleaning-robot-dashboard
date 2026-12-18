#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
幕墙清洁机器人 - 工业相机 MJPEG 视频流 YOLO 污渍标注服务（Jetson 端 / 服务编号 7）
================================================================================
读取本机 HTTP 视频流服务(8082)输出的原始相机 MJPEG 流，逐帧用 YOLO 模型做污渍检测并绘制标注框，
再以 MJPEG 形式对外提供带标注的视频流，供平台前端 <img> 直接显示。

部署位置:
    /home/nvidia/name_huanghongle3/camera_yolo_server/camera_yolo_server.py
启动方式（推荐由服务管理器编号 7 拉起）:
    python3 /home/nvidia/name_huanghongle3/robot_service_manager.py start 7
手动启动:
    python3 camera_yolo_server.py --camera http://127.0.0.1:8082/camera --port 8083 --device cuda:0

接口:
    GET /camera      带标注的 MJPEG 视频流
    GET /status      模型/服务健康状况
    GET /info        服务配置（含前端可访问的原始相机基址）
    GET /detections  最新一帧检测统计（污渍类型/数量/置信度）
    GET /uptime      设备开机时长（秒）

兼容 Windows / Linux(Jetson)，自动选择 CUDA 或 CPU。
"""

import os

# 避免 MKL 与 torch 重复加载 OpenMP 导致崩溃（Windows 开发机常见）
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
# Jetson 端通常无外网：关闭 ultralytics 联网检查，避免启动/推理被超时拖慢
os.environ.setdefault("YOLO_OFFLINE", "True")

import argparse
import logging
import threading
import time
import urllib.request
from functools import lru_cache
from urllib.parse import urlparse

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from flask import Flask, Response, jsonify, request

# paramiko 仅用于“跨主机查询 uptime”的可选场景；本机运行直接读 /proc/uptime，不依赖它
try:
    import paramiko
except Exception:  # noqa: BLE001
    paramiko = None

# 抑制 Flask 每帧访问日志(GET /camera 200 会刷屏),仅保留 ERROR 级别
logging.getLogger("werkzeug").setLevel(logging.ERROR)

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# ===== 可调参数 =====
CONF_THRESHOLD = 0.7      # 检测置信度阈值
PX_PER_CM = 20.0          # 像素->厘米换算系数(每厘米像素数)，按实际相机标定调整
JPEG_QUALITY = 100        # 输出 JPEG 质量(0-100)
STREAM_FPS = 10           # 对外输出 MJPEG 的帧率上限


def _parse_args():
    parser = argparse.ArgumentParser(description="工业相机 MJPEG 视频流 YOLO 标注服务")
    parser.add_argument("--camera", default="http://127.0.0.1:8082/camera",
                        help="原始相机 MJPEG 流地址(与相机同机运行时用 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8083,
                        help="带标注流服务端口(默认 8083)")
    parser.add_argument("--host", default="0.0.0.0",
                        help="监听地址(默认 0.0.0.0，局域网内可访问)")
    parser.add_argument("--model", default=None,
                        help="YOLO 模型路径(默认按脚本目录顺序查找 tesch_yolo_server.pt / tesch_yolo.pt / zsl_yolo.pt / yolo11n.pt)")
    parser.add_argument("--device", default=None,
                        help="推理设备 auto/cuda:0/cpu(默认 auto，有 GPU 自动启用)")
    parser.add_argument("--imgsz", type=int, default=0,
                        help="推理输入尺寸，0=使用模型默认(调小可提速)")
    parser.add_argument("--conf", type=float, default=CONF_THRESHOLD,
                        help="检测置信度阈值(默认 0.7)")
    parser.add_argument("--public-camera", default=None,
                        help="前端/浏览器访问原始相机时使用的地址(默认按请求 Host 自动推导，例如 http://192.168.0.2:8082/camera)")
    parser.add_argument("--device-host", default=None,
                        help="可选：跨主机查询 uptime 的 SSH 主机(同机运行无需设置，默认直接读 /proc/uptime)")
    parser.add_argument("--device-user", default=None, help="可选：SSH 用户名(配合 --device-host)")
    parser.add_argument("--device-pass", default=None, help="可选：SSH 密码(配合 --device-host)")
    return parser.parse_args()


ARGS = _parse_args()
CAMERA_URL = ARGS.camera
PORT = ARGS.port
HOST = ARGS.host
CONF_THRESHOLD = ARGS.conf


def _pick_model_path():
    """选择模型文件：优先 --model，否则按优先级挑选脚本目录下实际存在的 .pt 文件"""
    if ARGS.model:
        return ARGS.model
    for name in ("tesch_yolo_server.pt", "tesch_yolo.pt", "zsl_yolo.pt", "yolo11n.pt"):
        p = os.path.join(_SCRIPT_DIR, name)
        if os.path.exists(p):
            return p
    return os.path.join(_SCRIPT_DIR, "tesch_yolo_server.pt")


MODEL_PATH = _pick_model_path()


def _pick_device():
    """推理设备：显式指定优先；auto 时有 CUDA 用 cuda:0，否则 CPU"""
    if ARGS.device in ("cpu", "cuda:0", "cpu:0"):
        return ARGS.device
    if ARGS.device in ("cuda", "gpu"):
        return "cuda:0"
    try:
        import torch
        if torch.cuda.is_available():
            return "cuda:0"
    except Exception:  # noqa: BLE001
        pass
    return "cpu"


DEVICE = _pick_device()
IMGSZ = ARGS.imgsz or None      # None = 用模型默认 imgsz

app = Flask(__name__)

# ===== 全局运行状态 =====
_latest_raw = None              # 最新原始帧(只保留最新，推理忙时自动丢帧)
_latest_jpg = None              # 最新已标注帧
_latest_lock = threading.Lock()
_model = None
_model_status = {"loaded": False, "error": None, "names": [], "model": None, "device": DEVICE}
# 最新一帧检测统计(供前端展示污渍类型/数量/置信度)
_latest_detections = {"model_loaded": False, "total": 0, "items": []}


def load_model():
    """加载 YOLO 模型(启动时调用一次)"""
    global _model
    try:
        from ultralytics import YOLO
        _model = YOLO(MODEL_PATH)
        _model_status.update({
            "loaded": True,
            "error": None,
            "names": list(_model.names.values()) if _model.names else [],
            "model": os.path.basename(MODEL_PATH),
            "device": DEVICE,
        })
        print(f"[OK] 模型加载成功: {MODEL_PATH}")
        print(f"[OK] 类别: {_model.names}")
    except Exception as e:          # noqa: BLE001
        _model_status.update({"loaded": False, "error": str(e)})
        print(f"[ERROR] 模型加载失败: {e}")


# ===== 中文字体 =====
# 候选路径按优先级排列：Linux(Jetson) Noto CJK SC -> 其它 Linux 中文字体 -> Windows 中文字体
_FONT_CANDIDATES = (
    # (路径, TTC 内字体序号; 0 为普通 ttf)
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 2),   # 2 = Noto Sans CJK SC
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Medium.ttc", 2),
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 2),
    ("/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc", 2),
    ("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", 0),
    ("/usr/share/fonts/truetype/arphic/uming.ttc", 0),
    (os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "simhei.ttf"), 0),
    (os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "msyh.ttc"), 0),
    (os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "simsun.ttc"), 0),
)


@lru_cache(maxsize=16)
def _load_chinese_font(size):
    """按字号缓存加载系统中文 TTF/TTC 字体；找不到返回 None(调用方回退英文)。
    OpenCV 的 Hershey 字体不含中文，需用 PIL 才能正确渲染中文标签。"""
    for path, index in _FONT_CANDIDATES:
        if not os.path.exists(path):
            continue
        try:
            return ImageFont.truetype(path, size, index=index)
        except Exception:  # noqa: BLE001
            continue
    return None


# 类别 -> 框/文字颜色(BGR):保证同一类别的框和标签文字同色
_CLASS_COLORS = {
    "contusion": (255, 144, 30),    # 橙
    "scratches": (0, 215, 255),     # 黄
    "crack": (255, 0, 0),           # 蓝
    "spot": (203, 192, 255),        # 粉紫
}


def _cls_color(name):
    return _CLASS_COLORS.get(name, (0, 255, 0))


def _cls_name(names, idx):
    """从模型 names 中取类别名；兼容 dict/list/缺失场景"""
    if isinstance(names, dict):
        return str(names.get(idx, f"class_{idx}"))
    if isinstance(names, (list, tuple)) and idx < len(names):
        return str(names[idx])
    return f"class_{idx}"


def draw_status_overlay(frame):
    """在画面左上角叠加 "YOLO11N 识别中" 字样，左下角叠加推理参数"""
    h, w = frame.shape[:2]
    # 半透明黑底条，保证文字在任何画面上都清晰可读
    bar_w, bar_h = min(230, w), 36
    overlay = frame.copy()
    cv2.rectangle(overlay, (0, 0), (bar_w, bar_h), (0, 0, 0), -1)
    cv2.addWeighted(overlay, 0.55, frame, 0.45, 0, frame)

    font = _load_chinese_font(22)
    if font is not None:
        pil = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        ImageDraw.Draw(pil).text((10, (bar_h - 22) // 2), "YOLO11N 识别中", font=font, fill=(0, 255, 0))
        frame = cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)
    else:
        # 找不到中文字体时回退为纯英文，避免出现问号乱码
        cv2.putText(frame, "YOLO11N YOLO RUNNING", (10, bar_h - 12),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.1, (0, 255, 0), 2, cv2.LINE_AA)

    # 左下角：显示 YOLO 推理参数（置信度/输入尺寸/设备）
    info = f"YOLO  conf {CONF_THRESHOLD}  imgsz {IMGSZ if IMGSZ else 'default'}  {DEVICE}"
    font2 = _load_chinese_font(16)
    if font2 is not None:
        b2_h = 26
        pil = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        bbox = ImageDraw.Draw(pil).textbbox((10, h - b2_h), info, font=font2)
        bg_w = (bbox[2] - bbox[0]) + 12
        overlay = pil.copy()
        ImageDraw.Draw(overlay).rectangle([0, h - b2_h, bg_w, h], fill=(0, 0, 0))
        pil = Image.blend(pil, overlay, 0.55)
        ImageDraw.Draw(pil).text((10, h - b2_h + 3), info, font=font2, fill=(0, 255, 255))
        frame = cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)
    return frame


def process_jpeg(jpg_bytes):
    """对单个 JPEG 帧做检测标注，并更新最新标注帧与检测统计"""
    global _latest_jpg, _latest_detections
    frame = cv2.imdecode(np.frombuffer(jpg_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        return

    if _model is not None:
        try:
            kwargs = dict(conf=CONF_THRESHOLD, verbose=False, device=DEVICE)
            if IMGSZ:
                kwargs["imgsz"] = IMGSZ
            results = _model.predict(frame, **kwargs)
            annotated = frame.copy()          # 自定义绘制，完全控制框/文字颜色
            boxes = results[0].boxes
            names = getattr(_model, "names", None)
            stat = {}

            if boxes is not None and len(boxes) > 0:
                font = _load_chinese_font(20)
                xyxy = boxes.xyxy.cpu().numpy()
                for (x1, y1, x2, y2), cls_id, conf in zip(xyxy, boxes.cls.tolist(), boxes.conf.tolist()):
                    cls_name = _cls_name(names, int(cls_id))
                    color = _cls_color(cls_name)
                    cv2.rectangle(annotated, (int(x1), int(y1)), (int(x2), int(y2)), color, 2)
                    cx, cy = int(round((x1 + x2) / 2)), int(round((y1 + y2) / 2))
                    area_cm = round((x2 - x1) * (y2 - y1) / (PX_PER_CM ** 2), 1)
                    label = f"{cls_name} {conf:.2f} 中心({cx},{cy}) 面积{area_cm}cm²"
                    if font is not None:
                        pil = Image.fromarray(cv2.cvtColor(annotated, cv2.COLOR_BGR2RGB))
                        ty = int(y1) - 26
                        if ty < 0:
                            ty = int(y1) + 4
                        bbox = ImageDraw.Draw(pil).textbbox((int(x1), ty), label, font=font)
                        bg_w, bg_h = (bbox[2] - bbox[0]) + 8, (bbox[3] - bbox[1]) + 4
                        overlay = pil.copy()
                        ImageDraw.Draw(overlay).rectangle(
                            [bbox[0] - 3, bbox[1] - 2, bbox[0] - 3 + bg_w, bbox[1] - 2 + bg_h], fill=(0, 0, 0))
                        pil = Image.blend(pil, overlay, 0.55)
                        ImageDraw.Draw(pil).text((int(x1), ty), label, font=font,
                                                 fill=(color[2], color[1], color[0]))
                        annotated = cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)

                # 统计本帧检测明细：各类别数量与最高置信度
                for cls_id, conf in zip(boxes.cls.tolist(), boxes.conf.tolist()):
                    key = _cls_name(names, int(cls_id))
                    cur = stat.get(key)
                    if cur is None:
                        stat[key] = {"count": 1, "max_conf": round(conf, 3)}
                    else:
                        cur["count"] += 1
                        if conf > cur["max_conf"]:
                            cur["max_conf"] = round(conf, 3)

            items = [{"name": k, **v} for k, v in stat.items()]
            with _latest_lock:
                _latest_detections = {
                    "model_loaded": True,
                    "total": len(boxes) if boxes is not None else 0,
                    "items": items,
                }
        except Exception as e:                  # noqa: BLE001
            print(f"[WARN] 推理异常: {e}")
            annotated = frame
            _latest_detections["model_loaded"] = True
    else:
        annotated = frame

    # 叠加状态标签(始终显示，用于确认识别服务状态)
    annotated = draw_status_overlay(annotated)

    ok_jpg, buf = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
    if ok_jpg:
        with _latest_lock:
            _latest_jpg = buf.tobytes()


def _grab_loop():
    """采集线程：以浏览器 <img> 相同方式拉取 multipart/x-mixed-replace MJPEG 流，
    按 JPEG 帧边界切帧，只保留最新一帧(推理忙时后到的帧覆盖旧帧，即自动丢帧)；断流自动重连。"""
    global _latest_raw
    print(f"[INFO] 正在连接相机流: {CAMERA_URL}")
    while True:
        stream = None
        try:
            req = urllib.request.Request(CAMERA_URL, headers={"User-Agent": "Mozilla/5.0"})
            stream = urllib.request.urlopen(req, timeout=10)
            ctype = stream.headers.get("Content-Type", "")
            print(f"[OK] 已连接相机流: {CAMERA_URL} ({ctype}), 推理设备: {DEVICE}")
            _model_status["error"] = None

            buf = b""
            while True:
                chunk = stream.read(65536)
                if not chunk:
                    print("[WARN] 流已结束(相机断开)，尝试重连...")
                    break
                buf += chunk
                while True:
                    start = buf.find(b"\xff\xd8")
                    if start < 0:
                        buf = b""
                        break
                    end = buf.find(b"\xff\xd9", start + 2)
                    if end < 0:
                        buf = buf[start:]
                        break
                    jpg = buf[start:end + 2]
                    buf = buf[end + 2:]
                    with _latest_lock:
                        _latest_raw = jpg
        except Exception as e:                  # noqa: BLE001
            _model_status["error"] = f"无法连接相机: {CAMERA_URL} ({e})"
            print(f"[ERROR] 相机连接失败: {e}，3 秒后重试")
        finally:
            if stream is not None:
                try:
                    stream.close()
                except Exception:               # noqa: BLE001
                    pass
        time.sleep(3.0)


def _infer_loop():
    """推理线程：不断取最新原始帧做检测。取走即消费，推理期间来的新帧自动覆盖旧帧，
    保证永远处理最新帧、延迟不累积。"""
    global _latest_raw
    while True:
        with _latest_lock:
            raw = _latest_raw
            _latest_raw = None
        if raw is None:
            time.sleep(0.005)
            continue
        try:
            process_jpeg(raw)
        except Exception as e:                  # noqa: BLE001
            print(f"[WARN] 处理帧异常: {e}")


def gen_mjpeg():
    """MJPEG 生成器：按帧输出 multipart/x-mixed-replace"""
    boundary = b"--boundary"
    interval = 1.0 / max(1, STREAM_FPS)
    while True:
        with _latest_lock:
            jpg = _latest_jpg
        if jpg is None:
            time.sleep(0.2)     # 尚未就绪，短暂等待
            continue
        yield (boundary + b"\r\n"
               b"Content-Type: image/jpeg\r\n"
               + ("Content-Length: %d\r\n\r\n" % len(jpg)).encode()
               + jpg + b"\r\n")
        time.sleep(interval)


# ===== HTTP 接口 =====
@app.route("/camera")
def camera_stream():
    """带标注的 MJPEG 流，前端 <img> 直接引用"""
    return Response(gen_mjpeg(), mimetype="multipart/x-mixed-replace; boundary=--boundary")


# ===== 设备开机时长 =====
_uptime_cache = {"value": -1, "ts": 0}
_uptime_lock = threading.Lock()
_UPTIME_TTL = 10  # 秒，避免频繁查询


def _read_local_uptime():
    """读取本机 /proc/uptime(秒)；不可用时返回 None"""
    try:
        with open("/proc/uptime", "r", encoding="utf-8") as f:
            return float(f.read().split()[0])
    except Exception:  # noqa: BLE001
        return None


def _read_remote_uptime_ssh():
    """可选：SSH 到 --device-host 读取 /proc/uptime；未配置或失败返回 None"""
    if not (ARGS.device_host and ARGS.device_user and paramiko is not None):
        return None
    client = None
    try:
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        client.connect(ARGS.device_host, username=ARGS.device_user,
                       password=ARGS.device_pass, timeout=4)
        _, stdout, _ = client.exec_command("cat /proc/uptime", timeout=6)
        out = stdout.read().decode("utf-8", "replace").strip()
        return float(out.split()[0])
    except Exception:  # noqa: BLE001
        return None
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:  # noqa: BLE001
                pass


def _get_uptime_seconds():
    """返回设备开机秒数；失败返回 -1。结果缓存 _UPTIME_TTL 秒。"""
    global _uptime_cache
    now = time.time()
    with _uptime_lock:
        if now - _uptime_cache["ts"] < _UPTIME_TTL and _uptime_cache["value"] > 0:
            return _uptime_cache["value"]
    secs = _read_local_uptime()
    if secs is None:
        secs = _read_remote_uptime_ssh()
    with _uptime_lock:
        _uptime_cache = {"value": secs if secs is not None else -1, "ts": now}
    return _uptime_cache["value"]


@app.route("/uptime")
def uptime():
    """设备开机时长(秒)；不可用时返回 -1"""
    return jsonify({"uptime": _get_uptime_seconds()})


@app.route("/status")
def status():
    """健康状况接口"""
    return jsonify(**_model_status)


def _public_camera_url():
    """返回前端(浏览器)可访问的原始相机流地址。
    服务端拉流用的 CAMERA_URL 可能是 127.0.0.1，浏览器不能直接用；
    因此若为回环地址，则用本次请求的 Host + 相机端口拼出局域网可访问地址。"""
    if ARGS.public_camera:
        return ARGS.public_camera
    parsed = urlparse(CAMERA_URL)
    if parsed.hostname not in ("127.0.0.1", "localhost", "::1"):
        return CAMERA_URL
    req_host = (request.host or "").split(":")[0]
    if not req_host or req_host in ("127.0.0.1", "localhost"):
        return CAMERA_URL
    port = parsed.port or 80
    return f"{parsed.scheme}://{req_host}:{port}{parsed.path or '/camera'}"


@app.route("/info")
def info():
    """服务配置信息：暴露浏览器可访问的原始相机流地址，供前端定位彩色/深度/红外流"""
    return jsonify({
        "camera_url": _public_camera_url(),   # 浏览器可访问的原始相机流，如 http://192.168.0.2:8082/camera
        "camera_source": CAMERA_URL,          # 本服务实际拉取的相机流地址(通常为 127.0.0.1)
        "port": PORT,
        "device": DEVICE,
        "model": os.path.basename(MODEL_PATH),
        "imgsz": IMGSZ or "default",
        "conf": CONF_THRESHOLD,
    })


@app.after_request
def add_cors_headers(resp):
    """允许前端跨端口/跨主机 fetch 检测统计等接口"""
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return resp


@app.route("/detections")
def detections():
    """最新一帧检测统计(污渍类型/数量/置信度)"""
    with _latest_lock:
        return jsonify(**_latest_detections)


if __name__ == "__main__":
    load_model()
    print(f"[OK] 推理设备: {DEVICE}{'  imgsz=' + str(IMGSZ) if IMGSZ else ''}")
    print(f"[OK] 模型文件: {MODEL_PATH}")

    # 启动后台采集 / 推理两线程(各自独立，推理忙时丢帧以降低延迟)
    threading.Thread(target=_grab_loop, name="grab", daemon=True).start()
    threading.Thread(target=_infer_loop, name="infer", daemon=True).start()

    print(f"\n[OK] 带标注视频流服务已启动: http://{HOST}:{PORT}/camera")
    print(f"     健康状况:     http://127.0.0.1:{PORT}/status")
    print(f"     检测统计:     http://127.0.0.1:{PORT}/detections")
    print("按 Ctrl+C 停止服务...\n")

    try:
        app.run(host=HOST, port=PORT, threaded=True, debug=False, use_reloader=False)
    except KeyboardInterrupt:
        print("\n[OK] 服务已停止")