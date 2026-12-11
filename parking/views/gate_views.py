"""进场抓拍识别与出场结算接口。"""
from datetime import date, datetime
from decimal import Decimal

from django.conf import settings
from django.shortcuts import render
from django.utils import timezone

from parking.models import ParkingLot, ParkingRecord
from parking.services import (
    find_vehicle,
    handle_entry,
    handle_exit,
    low_confidence,
    save_capture,
    scan_overtime,
)
from utils.api import fail, ok
from utils.plate import engine_status, is_valid_plate, normalize_plate
from utils.plate import recognize as plate_recognize


def _base_context(request):
    lot = ParkingLot.get_active()
    return {
        "lot": lot,
        "threshold": float(settings.PLATE_CONFIDENCE_THRESHOLD),
        "engine": engine_status(),
        "parked_count": ParkingRecord.objects.filter(status="parked").count(),
        "parked_records": ParkingRecord.objects.filter(status="parked").order_by("-entry_time")[:8],
    }


def gate_entry(request):
    scan_overtime()
    context = _base_context(request)
    context["today_entries"] = ParkingRecord.objects.filter(
        entry_time__date=date.today()
    ).count()
    return render(request, "gate_entry.html", context)


def gate_exit(request):
    scan_overtime()
    context = _base_context(request)
    today = date.today()
    context["today_exits"] = ParkingRecord.objects.filter(exit_time__date=today).count()
    context["recent_exits"] = (
        ParkingRecord.objects.filter(exit_time__date=today).order_by("-exit_time")[:8]
    )
    return render(request, "gate_exit.html", context)


def _capture_payload(capture):
    if not capture:
        return {"name": "", "url": ""}
    return capture


def _image_result(request):
    """处理上传图片：识别 + 保存抓拍图。返回 (recognition, capture, error)。"""
    image = request.FILES.get("image")
    if image is None:
        return None, None, None
    if image.size > settings.PLATE_IMAGE_MAX_SIZE:
        limit = settings.PLATE_IMAGE_MAX_SIZE // (1024 * 1024)
        return None, None, f"图片超过 {limit}MB，请降低摄像头分辨率后重试。"
    if not (image.content_type or "").startswith("image/"):
        return None, None, "上传的文件不是图片。"

    raw = image.read()
    recognition = plate_recognize(raw)
    image.seek(0)
    capture = save_capture(image)
    return recognition, capture, None


def _record_payload(record):
    if record is None:
        return None
    return {
        "id": record.pk,
        "plate": record.plate_number,
        "entry_time": record.entry_time.strftime("%Y-%m-%d %H:%M:%S"),
        "exit_time": record.exit_time.strftime("%Y-%m-%d %H:%M:%S") if record.exit_time else "",
        "status": record.status,
        "status_label": record.get_status_display(),
        "amount": f"{record.amount:.2f}",
        "duration_label": record.duration_label,
        "source_label": record.get_source_display(),
    }


def _vehicle_payload(vehicle):
    if vehicle is None:
        return None
    card = vehicle.valid_card()
    return {
        "plate": vehicle.plate_number,
        "owner": vehicle.owner_name,
        "type": vehicle.vehicle_type,
        "is_monthly": card is not None,
        "monthly_until": card.end_date.strftime("%Y-%m-%d") if card else "",
        "photo": vehicle.photo.url if vehicle.photo else "",
    }


def api_gate_entry(request):
    if request.method != "POST":
        return fail("仅支持 POST 请求。")

    lot = ParkingLot.get_active()
    manual_plate = normalize_plate(request.POST.get("plate", ""))
    force_manual = request.POST.get("confirm") == "1" or request.POST.get("mode") == "manual"
    capture_name = request.POST.get("capture_name", "")

    recognition, capture, error = _image_result(request)
    if error:
        return fail(error)
    if recognition is None and not capture_name:
        capture = {"name": "", "url": ""}
    if recognition is None and capture_name:
        capture = {"name": capture_name, "url": f"{settings.MEDIA_URL}{capture_name}"}

    recognized_plate = normalize_plate(recognition["plate"]) if recognition and recognition["success"] else ""
    plate = manual_plate or recognized_plate

    payload = {
        "plate": plate,
        "recognized_plate": recognized_plate,
        "confidence": 0.0,
        "confidence_percent": 0.0,
        "box": recognition["box"] if recognition else None,
        "candidates": recognition["candidates"] if recognition else [],
        "elapsed_ms": recognition["elapsed_ms"] if recognition else 0,
        "image_url": (capture or {}).get("url", ""),
        "capture_name": (capture or {}).get("name", ""),
        "threshold": float(settings.PLATE_CONFIDENCE_THRESHOLD),
        "available": lot.available_spaces,
        "engine_message": recognition["message"] if recognition else "",
    }

    if not plate:
        return fail(
            recognition["message"] if recognition else "未获取到车牌，请人工输入车牌。",
            errors={"plate": ["请输入车牌号"]},
            data=payload,
        )
    if not is_valid_plate(plate):
        return fail("车牌格式不正确，请检查后重新输入。",
                    errors={"plate": ["车牌格式不正确"]}, data=payload)

    confidence = request.POST.get("confidence")
    try:
        confidence = float(confidence) if confidence not in (None, "") else (
            float(recognition["confidence"]) if recognition and recognition["success"] else 0.0
        )
    except (TypeError, ValueError):
        confidence = 0.0
    payload["confidence"] = round(confidence, 4)
    payload["confidence_percent"] = round(confidence * 100, 1)

    # 识别成功但置信度低：先让人工确认，不落库
    if recognition and recognition["success"] and low_confidence(confidence) and not force_manual:
        return fail(
            f"识别置信度 {confidence * 100:.1f}% 低于阈值 "
            f"{float(settings.PLATE_CONFIDENCE_THRESHOLD) * 100:.0f}%，请人工确认车牌后再提交。",
            data={**payload, "needs_confirm": True},
        )

    source = "manual" if force_manual or manual_plate else "auto"

    result = handle_entry(
        plate=plate,
        confidence=confidence if recognition else None,
        capture=capture,
        user=request.user,
        request=request,
        source=source,
        vehicle_hint_note="人工确认车牌" if source == "manual" else "",
    )
    payload.update(
        {
            "record": _record_payload(result["record"]),
            "available": result["available"],
            "outcome": result["outcome"],
            "vehicle": _vehicle_payload(find_vehicle(plate)),
            "source": source,
            "source_label": "人工录入" if source == "manual" else "自动识别",
            "needs_confirm": False,
        }
    )

    if result["outcome"] in ("entry_ok", "idempotent"):
        return ok(payload, message=result["message"])
    return fail(result["message"], data=payload)


def _parse_entry_time(text):
    if not text:
        return None
    for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(text.strip(), fmt)
        except ValueError:
            continue
    return None


def api_gate_exit(request):
    if request.method != "POST":
        return fail("仅支持 POST 请求。")

    lot = ParkingLot.get_active()
    manual_plate = normalize_plate(request.POST.get("plate", ""))
    force_manual = request.POST.get("confirm") == "1" or request.POST.get("mode") == "manual"
    capture_name = request.POST.get("capture_name", "")
    entry_time_text = request.POST.get("entry_time", "")

    recognition, capture, error = _image_result(request)
    if error:
        return fail(error)
    if recognition is None and not capture_name:
        capture = {"name": "", "url": ""}
    if recognition is None and capture_name:
        capture = {"name": capture_name, "url": f"{settings.MEDIA_URL}{capture_name}"}

    recognized_plate = normalize_plate(recognition["plate"]) if recognition and recognition["success"] else ""
    plate = manual_plate or recognized_plate

    payload = {
        "plate": plate,
        "recognized_plate": recognized_plate,
        "confidence": 0.0,
        "confidence_percent": 0.0,
        "box": recognition["box"] if recognition else None,
        "candidates": recognition["candidates"] if recognition else [],
        "elapsed_ms": recognition["elapsed_ms"] if recognition else 0,
        "image_url": (capture or {}).get("url", ""),
        "capture_name": (capture or {}).get("name", ""),
        "threshold": float(settings.PLATE_CONFIDENCE_THRESHOLD),
        "available": lot.available_spaces,
    }

    if not plate:
        return fail(recognition["message"] if recognition else "未获取到车牌，请人工输入车牌。",
                    errors={"plate": ["请输入车牌号"]}, data=payload)
    if not is_valid_plate(plate):
        return fail("车牌格式不正确，请检查后重新输入。",
                    errors={"plate": ["车牌格式不正确"]}, data=payload)

    confidence = request.POST.get("confidence")
    try:
        confidence = float(confidence) if confidence not in (None, "") else (
            float(recognition["confidence"]) if recognition and recognition["success"] else 0.0
        )
    except (TypeError, ValueError):
        confidence = 0.0
    payload["confidence"] = round(confidence, 4)
    payload["confidence_percent"] = round(confidence * 100, 1)

    if recognition and recognition["success"] and low_confidence(confidence) and not force_manual:
        return fail(
            f"识别置信度 {confidence * 100:.1f}% 低于阈值，请人工确认车牌后再提交。",
            data={**payload, "needs_confirm": True},
        )

    supplement_entry_time = _parse_entry_time(entry_time_text)
    if entry_time_text and supplement_entry_time is None:
        return fail("补录入场时间格式不正确。", errors={"entry_time": ["时间格式不正确"]}, data=payload)
    if supplement_entry_time and supplement_entry_time > timezone.now():
        return fail("入场时间不能晚于当前时间。", errors={"entry_time": ["入场时间不能晚于当前时间"]},
                    data=payload)

    source = "manual" if force_manual or manual_plate else "auto"
    result = handle_exit(
        plate=plate,
        confidence=confidence if recognition else None,
        capture=capture,
        user=request.user,
        request=request,
        supplement_entry_time=supplement_entry_time,
        source=source,
    )

    payload.update(
        {
            "record": _record_payload(result["record"]),
            "amount": result["amount"],
            "duration": result.get("duration"),
            "status_label": result.get("status_label", ""),
            "billing_detail": result.get("detail", ""),
            "outcome": result["outcome"],
            "vehicle": _vehicle_payload(find_vehicle(plate)),
            "source": source,
            "source_label": "人工录入" if source == "manual" else "自动识别",
            "needs_confirm": False,
        }
    )

    if result["outcome"] == "no_entry":
        return fail(result["message"], data={**payload, "need_entry_time": True})

    amount = Decimal(str(result["amount"] or "0"))
    message = result["message"]
    if amount > 0:
        message = f"应收停车费 {amount:.2f} 元，请收费放行。"
    return ok(payload, message=message)
