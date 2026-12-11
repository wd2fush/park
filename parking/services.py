"""核心业务逻辑：进场判定、出场结算、异常与操作日志。

视图层只做参数收集与响应封装，业务规则集中在此处。
"""
import logging
import os
import uuid
from datetime import date, timedelta

from django.conf import settings
from django.core.files.storage import default_storage
from django.utils import timezone

from parking.models import (
    Anomaly,
    BillingRule,
    MonthlyCard,
    OperationLog,
    ParkingLot,
    ParkingRecord,
    Vehicle,
)
from utils.billing import BillingRule as BillingRuleData
from utils.billing import calculate_fee

logger = logging.getLogger("parking")

ALLOWED_IMAGE_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


# ----------------------------------------------------------------- 基础工具


def rule_snapshot() -> dict:
    """读取生效计费规则（数据库优先，其次配置默认值）。"""
    rule = BillingRule.get_active()
    if rule is None:
        return dict(settings.DEFAULT_BILLING_RULE)
    return {
        "free_minutes": rule.free_minutes,
        "billing_unit_minutes": rule.billing_unit_minutes,
        "first_hour_price": rule.first_hour_price,
        "extra_hour_price": rule.extra_hour_price,
        "daily_cap": rule.daily_cap,
    }


def log_operation(user, action, target="", detail="", request=None):
    ip = None
    if request is not None:
        ip = request.META.get("REMOTE_ADDR")
    OperationLog.objects.create(
        operator=user if getattr(user, "is_authenticated", False) else None,
        action=action,
        target=str(target)[:64],
        detail=detail,
        ip=ip,
    )
    logger.info("[操作] %s %s %s", action, target, detail)


def create_anomaly(anomaly_type, plate, description, record=None):
    return Anomaly.objects.create(
        record=record,
        plate_number=plate or "",
        anomaly_type=anomaly_type,
        description=description,
    )


def save_capture(uploaded_file) -> dict:
    """保存抓拍图，返回 {name, url}。"""
    if not uploaded_file:
        return {"name": "", "url": ""}
    ext = os.path.splitext(uploaded_file.name)[1].lower()
    if ext not in ALLOWED_IMAGE_EXT:
        ext = ".jpg"
    rel_path = f"captures/{date.today():%Y%m%d}/{uuid.uuid4().hex}{ext}"
    saved = default_storage.save(rel_path, uploaded_file)
    return {"name": saved, "url": default_storage.url(saved)}


def attach_capture(record, field_name, capture_name):
    """把已保存的抓拍图挂到记录字段上。"""
    if not capture_name or not default_storage.exists(capture_name):
        return
    setattr(record, field_name, capture_name)
    record.save(update_fields=[field_name, "updated_at"])


def find_vehicle(plate):
    return Vehicle.objects.filter(plate_number=plate).first()


def low_confidence(confidence) -> bool:
    if confidence is None:
        return False
    return float(confidence) < float(settings.PLATE_CONFIDENCE_THRESHOLD)


# ----------------------------------------------------------------- 进场


def handle_entry(plate, confidence=None, capture=None, user=None, request=None,
                 source="auto", vehicle_hint_note=""):
    """判定并创建在场记录。

    返回 {outcome, record, message, available, info}
    outcome: entry_ok / idempotent / duplicate / lot_full
    """
    plate = plate.strip().upper()
    lot = ParkingLot.get_active()
    now = timezone.now()

    existing = (
        ParkingRecord.objects.filter(plate_number=plate, status="parked")
        .order_by("-entry_time", "-id")
        .first()
    )
    if existing:
        seconds = (now - existing.entry_time).total_seconds()
        if seconds <= int(settings.PLATE_REPEAT_SECONDS):
            return {
                "outcome": "idempotent",
                "record": existing,
                "available": lot.available_spaces,
                "message": f"{int(settings.PLATE_REPEAT_SECONDS)} 秒内重复提交，已按幂等处理，未重复建单。",
            }
        create_anomaly(
            "duplicate_entry", plate,
            f"车辆已于 {existing.entry_time:%Y-%m-%d %H:%M:%S} 入场且尚未出场，本次进场记为重复入场。",
            record=existing,
        )
        log_operation(user, "重复入场", plate, "存在未结束的在场记录", request)
        return {
            "outcome": "duplicate",
            "record": existing,
            "available": lot.available_spaces,
            "message": f"该车辆仍在场内（入场时间 {existing.entry_time:%Y-%m-%d %H:%M}），已记“重复入场”异常。",
        }

    if lot.available_spaces <= 0:
        create_anomaly("lot_full", plate, f"车位已满（{lot.total_spaces} 个车位全部占用），拒绝车辆入场。")
        log_operation(user, "车位已满拒绝入场", plate, "", request)
        return {
            "outcome": "lot_full",
            "record": None,
            "available": 0,
            "message": f"车位已满（共 {lot.total_spaces} 个车位），已拒绝入场并记录异常。",
        }

    vehicle = find_vehicle(plate)
    record = ParkingRecord.objects.create(
        plate_number=plate,
        vehicle=vehicle,
        entry_time=now,
        entry_confidence=confidence,
        status="parked",
        source=source,
        operator=user if getattr(user, "is_authenticated", False) else None,
        remark=vehicle_hint_note[:128],
    )
    if capture and capture.get("name"):
        attach_capture(record, "entry_image", capture["name"])
    if low_confidence(confidence) or source == "manual":
        create_anomaly(
            "low_confidence", plate,
            f"入场识别置信度 {float(confidence or 0) * 100:.1f}%，低于阈值"
            f" {float(settings.PLATE_CONFIDENCE_THRESHOLD) * 100:.0f}%，已人工确认车牌。",
            record=record,
        )
    log_operation(user, "车辆入场", plate,
                  f"记录 #{record.pk}，置信度 {confidence or 0}，来源 {record.get_source_display()}", request)
    message = f"车辆 {plate} 已入场"
    if vehicle:
        message += f"（车主 {vehicle.owner_name}）"
        card = vehicle.valid_card()
        if card:
            message += f"，月卡有效至 {card.end_date:%Y-%m-%d}"
    else:
        message += "，该车牌尚未建档"
    return {
        "outcome": "entry_ok",
        "record": record,
        "available": lot.available_spaces,
        "message": message + "。",
    }


# ----------------------------------------------------------------- 出场


def handle_exit(plate, confidence=None, capture=None, user=None, request=None,
                supplement_entry_time=None, source="auto", remark=""):
    """出场结算。

    返回 {outcome, record, amount, message, detail}
    outcome: exit_ok / no_entry
    """
    plate = plate.strip().upper()
    now = timezone.now()

    record = (
        ParkingRecord.objects.filter(plate_number=plate, status="parked")
        .order_by("-entry_time", "-id")
        .first()
    )

    if record is None:
        if supplement_entry_time is None:
            create_anomaly(
                "no_entry", plate,
                f"{now:%Y-%m-%d %H:%M:%S} 出场时未找到对应入场记录，需人工补录入场时间后结算。",
            )
            log_operation(user, "无入场记录出场", plate, "等待人工补录", request)
            return {
                "outcome": "no_entry",
                "record": None,
                "amount": None,
                "message": "未找到该车辆的入场记录，请补录入场时间后完成结算。",
            }
        vehicle = find_vehicle(plate)
        record = ParkingRecord.objects.create(
            plate_number=plate,
            vehicle=vehicle,
            entry_time=supplement_entry_time,
            exit_time=None,
            status="parked",
            source="manual",
            operator=user if getattr(user, "is_authenticated", False) else None,
            remark="出场时无入场记录，人工补录入场时间",
        )
        log_operation(user, "补录入场时间", plate,
                      f"记录 #{record.pk}，补录入场时间 {supplement_entry_time:%Y-%m-%d %H:%M}", request)
    elif supplement_entry_time is not None:
        record.entry_time = supplement_entry_time
        record.remark = (remark or "人工调整入场时间")[:128]
        record.save(update_fields=["entry_time", "remark", "updated_at"])
        log_operation(user, "补录入场时间", plate,
                      f"记录 #{record.pk}，修正为 {supplement_entry_time:%Y-%m-%d %H:%M}", request)

    if now <= record.entry_time:
        now = record.entry_time + timedelta(minutes=1)

    vehicle = record.vehicle or find_vehicle(plate)
    if vehicle and record.vehicle_id is None:
        record.vehicle = vehicle

    card = vehicle.valid_card() if vehicle else None
    if card:
        duration = max(int((now - record.entry_time).total_seconds() // 60), 1)
        amount = 0
        detail = (
            f"停车 {duration} 分钟；车辆持有有效期至 {card.end_date:%Y-%m-%d} 的月卡，"
            f"按规则免收停车费。"
        )
        status = "monthly"
    else:
        result = calculate_fee(record.entry_time, now, BillingRuleData.build(rule_snapshot()))
        duration = result["minutes"]
        amount = result["amount"]
        detail = result["detail"]
        status = "paid" if amount > 0 else "free"

    record.exit_time = now
    record.duration_minutes = duration
    record.amount = amount
    record.billing_detail = detail
    record.status = status
    record.exit_confidence = confidence
    if source == "manual":
        record.source = "manual"
    record.operator = user if getattr(user, "is_authenticated", False) else record.operator
    if remark:
        record.remark = remark[:128]
    record.save()

    if capture and capture.get("name"):
        attach_capture(record, "exit_image", capture["name"])

    if source == "manual":
        create_anomaly(
            "low_confidence", plate,
            f"出场识别置信度 {float(confidence or 0) * 100:.1f}%，已人工确认车牌后完成结算。",
            record=record,
        )

    log_operation(user, "车辆出场", plate,
                  f"记录 #{record.pk}，时长 {duration} 分钟，金额 {amount} 元，状态 {record.get_status_display()}",
                  request)

    status_text = {"monthly": "月卡免费", "free": "免费放行", "paid": "已收费"}.get(status, status)
    return {
        "outcome": "exit_ok",
        "record": record,
        "amount": str(amount),
        "duration": duration,
        "status_label": status_text,
        "detail": detail,
        "message": f"车辆 {plate} 出场结算完成，应收 {amount} 元（{status_text}）。",
    }


# ----------------------------------------------------------------- 定时扫描


def scan_overtime():
    """扫描超时未出场车辆并登记异常（同一记录只登记一次）。"""
    threshold = timezone.now() - timedelta(hours=int(settings.OVERTIME_HOURS))
    created = 0
    for record in ParkingRecord.objects.filter(status="parked", entry_time__lt=threshold):
        exists = Anomaly.objects.filter(record=record, anomaly_type="overtime").exists()
        if exists:
            continue
        create_anomaly(
            "overtime", record.plate_number,
            f"入场时间 {record.entry_time:%Y-%m-%d %H:%M}，已超过 {settings.OVERTIME_HOURS} 小时未出场。",
            record=record,
        )
        created += 1
    return created


def monthly_card_alert(days=7):
    """月卡到期提醒：返回 N 天内到期的有效月卡。"""
    today = date.today()
    return MonthlyCard.objects.filter(
        status="active", end_date__gte=today, end_date__lte=today + timedelta(days=days)
    ).select_related("vehicle").order_by("end_date")
