"""车牌识别封装（hyperlpr3 + ONNX 预训练模型，CPU 推理）。

对外只暴露 recognize()，视图层不关心识别实现细节。
"""
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, List

import numpy as np

PLATE_PATTERN = re.compile(
    r"^[京津沪渝冀豫云辽黑湘皖鲁新苏浙赣鄂桂甘晋蒙陕吉闽贵粤青藏川宁琼使领]"
    r"[A-HJ-NP-Z][A-HJ-NP-Z0-9]{4,5}[A-HJ-NP-Z0-9挂学警港澳]$"
)

_catcher = None
_engine_error = ""


def normalize_plate(text: str) -> str:
    """标准化车牌：去空格、转大写、修正常见误识别字符。"""
    if not text:
        return ""
    plate = re.sub(r"[\s\-·]", "", str(text)).upper()
    fix_map = {"I": "1", "O": "0"}
    if len(plate) > 2:
        # 第 3 位及之后不允许出现字母 I、O，统一修正为数字
        plate = plate[:2] + "".join(fix_map.get(ch, ch) for ch in plate[2:])
    return plate


def is_valid_plate(text: str) -> bool:
    return bool(PLATE_PATTERN.match(normalize_plate(text)))


def _load_catcher():
    """惰性加载识别器，权重目录使用项目内本地模型（离线可用）。"""
    global _catcher, _engine_error
    if _catcher is not None or _engine_error:
        return _catcher

    from django.conf import settings

    try:
        model_home = Path(getattr(settings, "PLATE_MODEL_DIR", "./models"))
        # hyperlpr3 在导入时按 HOMEPATH/.hyperlpr3 查找权重，此处重定向到项目内目录，
        # 避免首次识别时联网下载模型。
        os.environ["HOMEPATH"] = str(model_home)
        model_folder = model_home / ".hyperlpr3"
        model_folder.mkdir(parents=True, exist_ok=True)

        import hyperlpr3 as lpr3  # 延迟导入，避免启动耗时

        _catcher = lpr3.LicensePlateCatcher(
            folder=str(model_folder), detect_level=lpr3.DETECT_LEVEL_LOW
        )
    except Exception as exc:  # pragma: no cover - 环境异常时降级为人工录入
        _engine_error = f"车牌识别引擎不可用：{exc}"
        _catcher = None
    return _catcher


def engine_status() -> Dict[str, Any]:
    catcher = _load_catcher()
    return {"available": catcher is not None, "message": _engine_error or "识别引擎已就绪"}


def _decode(image_bytes: bytes):
    import cv2

    array = np.frombuffer(image_bytes, dtype=np.uint8)
    return cv2.imdecode(array, cv2.IMREAD_COLOR)


def recognize(image_bytes: bytes) -> Dict[str, Any]:
    """识别图片中的车牌。

    返回 {success, plate, confidence, box, elapsed_ms, candidates, message}
    """
    started = time.perf_counter()
    result = {
        "success": False,
        "plate": "",
        "confidence": 0.0,
        "box": None,
        "elapsed_ms": 0,
        "candidates": [],
        "message": "",
    }

    catcher = _load_catcher()
    if catcher is None:
        result["message"] = _engine_error or "车牌识别引擎不可用，请人工录入车牌。"
        result["elapsed_ms"] = int((time.perf_counter() - started) * 1000)
        return result

    try:
        image = _decode(image_bytes)
        if image is None:
            result["message"] = "图片解析失败，请重新抓拍。"
            return result

        raw: List[Any] = catcher(image) or []
        candidates = []
        for item in raw:
            plate, confidence = item[0], float(item[1])
            box = list(item[3]) if len(item) > 3 else None
            candidates.append(
                {"plate": normalize_plate(plate), "confidence": round(confidence, 4), "box": box}
            )
        candidates.sort(key=lambda c: c["confidence"], reverse=True)
        result["candidates"] = candidates

        if not candidates:
            result["message"] = "未识别到车牌，请调整车辆位置后重试或人工录入。"
        else:
            best = candidates[0]
            result.update(
                success=True,
                plate=best["plate"],
                confidence=best["confidence"],
                box=best["box"],
                message="识别成功",
            )
    except Exception as exc:  # pragma: no cover
        result["message"] = f"识别过程出错：{exc}"
    finally:
        result["elapsed_ms"] = int((time.perf_counter() - started) * 1000)
    return result
