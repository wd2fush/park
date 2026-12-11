"""智慧停车管理系统数据模型（7 张业务表 + 用户表）。"""
from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone

PLATE_VALIDATOR = RegexValidator(
    regex=r"^[京津沪渝冀豫云辽黑湘皖鲁新苏浙赣鄂桂甘晋蒙陕吉闽贵粤青藏川宁琼使领]"
          r"[A-HJ-NP-Z][A-HJ-NP-Z0-9]{4,5}[A-HJ-NP-Z0-9挂学警港澳]$",
    message="车牌号格式不正确，请输入如“京A12345”“粤B12345学”形式的车牌",
)

PHONE_VALIDATOR = RegexValidator(
    regex=r"^1[3-9]\d{9}$", message="请输入 11 位有效的手机号码"
)

VEHICLE_TYPE_CHOICES = [
    ("小型车", "小型车"),
    ("SUV", "SUV"),
    ("MPV", "MPV"),
    ("新能源", "新能源"),
    ("货车", "货车"),
    ("其他", "其他"),
]

RECORD_STATUS_CHOICES = [
    ("parked", "在场"),
    ("paid", "已收费"),
    ("free", "免费"),
    ("monthly", "月卡"),
    ("abnormal", "异常"),
]

SOURCE_CHOICES = [
    ("auto", "自动识别"),
    ("manual", "人工录入"),
]

ANOMALY_TYPE_CHOICES = [
    ("no_entry", "无入场记录"),
    ("duplicate_entry", "重复入场"),
    ("overtime", "超时未出场"),
    ("low_confidence", "识别低置信"),
    ("lot_full", "车位已满"),
]

ANOMALY_STATUS_CHOICES = [
    ("pending", "待处理"),
    ("resolved", "已处理"),
]

CARD_STATUS_CHOICES = [
    ("active", "生效"),
    ("disabled", "停用"),
]


class ParkingLot(models.Model):
    """车场信息。"""

    name = models.CharField("车场名称", max_length=64, default="校园中心停车场")
    total_spaces = models.PositiveIntegerField("总车位数", default=120)
    address = models.CharField("地址", max_length=128, blank=True, default="")
    is_active = models.BooleanField("启用", default=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        db_table = "parking_lot"
        verbose_name = verbose_name_plural = "车场"

    def __str__(self):
        return f"{self.name}（{self.total_spaces} 个车位）"

    @classmethod
    def get_active(cls):
        lot = cls.objects.filter(is_active=True).order_by("id").first()
        if lot is None:
            lot = cls.objects.create()
        return lot

    @property
    def occupied_count(self):
        return ParkingRecord.objects.filter(status="parked").count()

    @property
    def available_spaces(self):
        return max(self.total_spaces - self.occupied_count, 0)

    @property
    def occupancy_rate(self):
        if not self.total_spaces:
            return 0.0
        return round(self.occupied_count * 100.0 / self.total_spaces, 1)


class Vehicle(models.Model):
    """车辆档案。"""

    STATUS_CHOICES = [("normal", "正常"), ("disabled", "停用")]

    plate_number = models.CharField(
        "车牌号", max_length=16, unique=True, validators=[PLATE_VALIDATOR], db_index=True
    )
    owner_name = models.CharField("车主姓名", max_length=32)
    phone = models.CharField("手机号", max_length=11, validators=[PHONE_VALIDATOR])
    vehicle_type = models.CharField(
        "车型", max_length=16, choices=VEHICLE_TYPE_CHOICES, default="小型车"
    )
    photo = models.ImageField("车辆照片", upload_to="vehicle_photos/%Y%m/", blank=True, null=True)
    status = models.CharField("状态", max_length=10, choices=STATUS_CHOICES, default="normal")
    remark = models.CharField("备注", max_length=128, blank=True, default="")
    created_at = models.DateTimeField("建档时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        db_table = "vehicle"
        verbose_name = verbose_name_plural = "车辆档案"
        ordering = ["-id"]

    def __str__(self):
        return f"{self.plate_number} · {self.owner_name}"

    def save(self, *args, **kwargs):
        self.plate_number = (self.plate_number or "").strip().upper()
        super().save(*args, **kwargs)

    def valid_card(self, at=None):
        """返回当前有效（生效中且未到期）的月卡。"""
        at = at or date.today()
        return self.cards.filter(
            status="active", start_date__lte=at, end_date__gte=at
        ).order_by("-end_date").first()

    @property
    def is_monthly(self):
        return self.valid_card() is not None

    @property
    def card_badge(self):
        card = self.valid_card()
        if not card:
            return "非月卡"
        return f"月卡至 {card.end_date:%Y-%m-%d}"


class MonthlyCard(models.Model):
    """月卡。"""

    vehicle = models.ForeignKey(
        Vehicle, verbose_name="关联车辆", on_delete=models.CASCADE, related_name="cards"
    )
    start_date = models.DateField("生效日期")
    end_date = models.DateField("到期日期")
    amount = models.DecimalField("金额(元)", max_digits=10, decimal_places=2, default=Decimal("0.00"))
    status = models.CharField("状态", max_length=10, choices=CARD_STATUS_CHOICES, default="active")
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        db_table = "monthly_card"
        verbose_name = verbose_name_plural = "月卡"
        ordering = ["-end_date", "-id"]

    def __str__(self):
        return f"{self.vehicle.plate_number} {self.start_date}~{self.end_date}"

    @property
    def is_valid(self):
        today = date.today()
        return self.status == "active" and self.start_date <= today <= self.end_date

    @property
    def days_left(self):
        return (self.end_date - date.today()).days

    @property
    def state_label(self):
        if self.status == "disabled":
            return "已停用"
        today = date.today()
        if self.end_date < today:
            return "已过期"
        if self.start_date > today:
            return "未生效"
        return "生效中"


class BillingRule(models.Model):
    """计费规则。"""

    name = models.CharField("规则名称", max_length=64, default="默认计费规则")
    free_minutes = models.PositiveIntegerField("免费时长(分钟)", default=15)
    billing_unit_minutes = models.PositiveIntegerField("计费单位(分钟)", default=15)
    first_hour_price = models.DecimalField(
        "首小时单价(元)", max_digits=8, decimal_places=2, default=Decimal("5.00")
    )
    extra_hour_price = models.DecimalField(
        "后续每小时单价(元)", max_digits=8, decimal_places=2, default=Decimal("2.00")
    )
    daily_cap = models.DecimalField(
        "单日封顶(元)", max_digits=8, decimal_places=2, default=Decimal("30.00")
    )
    is_active = models.BooleanField("启用", default=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        db_table = "billing_rule"
        verbose_name = verbose_name_plural = "计费规则"
        ordering = ["-id"]

    def __str__(self):
        return self.name

    @classmethod
    def get_active(cls):
        return cls.objects.filter(is_active=True).order_by("-id").first()


class ParkingRecord(models.Model):
    """停车记录。"""

    plate_number = models.CharField("车牌号", max_length=16, db_index=True)
    vehicle = models.ForeignKey(
        Vehicle, verbose_name="车辆档案", on_delete=models.SET_NULL,
        null=True, blank=True, related_name="records"
    )
    entry_time = models.DateTimeField("入场时间", db_index=True)
    exit_time = models.DateTimeField("出场时间", null=True, blank=True, db_index=True)
    duration_minutes = models.PositiveIntegerField("停车时长(分钟)", null=True, blank=True)
    amount = models.DecimalField("金额(元)", max_digits=10, decimal_places=2, default=Decimal("0.00"))
    billing_detail = models.TextField("计费明细", blank=True, default="")
    status = models.CharField(
        "状态", max_length=10, choices=RECORD_STATUS_CHOICES, default="parked", db_index=True
    )
    entry_image = models.ImageField("入口抓拍图", upload_to="captures/%Y%m%d/", blank=True, null=True)
    exit_image = models.ImageField("出口抓拍图", upload_to="captures/%Y%m%d/", blank=True, null=True)
    entry_confidence = models.DecimalField(
        "入场置信度", max_digits=5, decimal_places=4, null=True, blank=True
    )
    exit_confidence = models.DecimalField(
        "出场置信度", max_digits=5, decimal_places=4, null=True, blank=True
    )
    source = models.CharField("数据来源", max_length=10, choices=SOURCE_CHOICES, default="auto")
    operator = models.ForeignKey(
        User, verbose_name="操作员", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="operated_records"
    )
    remark = models.CharField("备注", max_length=128, blank=True, default="")
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        db_table = "parking_record"
        verbose_name = verbose_name_plural = "停车记录"
        ordering = ["-entry_time", "-id"]
        indexes = [models.Index(fields=["plate_number", "status"])]

    def __str__(self):
        return f"{self.plate_number} @ {self.entry_time:%Y-%m-%d %H:%M}"

    @property
    def status_label(self):
        return self.get_status_display()

    @property
    def source_label(self):
        return self.get_source_display()

    @property
    def duration_label(self):
        minutes = self.duration_minutes
        if minutes is None:
            minutes = int((timezone.now() - self.entry_time).total_seconds() // 60)
        hours, mins = divmod(max(minutes, 0), 60)
        if hours and mins:
            return f"{hours} 小时 {mins} 分"
        if hours:
            return f"{hours} 小时"
        return f"{mins} 分钟"

    @property
    def confidence_label(self):
        if self.entry_confidence is None and self.exit_confidence is None:
            return "-"
        value = self.exit_confidence if self.exit_confidence is not None else self.entry_confidence
        return f"{float(value) * 100:.1f}%"

    def mark_parked_abnormal(self, reason):
        self.status = "abnormal"
        self.remark = reason[:128]
        self.save(update_fields=["status", "remark", "updated_at"])


class Anomaly(models.Model):
    """异常台账。"""

    record = models.ForeignKey(
        ParkingRecord, verbose_name="关联记录", on_delete=models.SET_NULL,
        null=True, blank=True, related_name="anomalies"
    )
    plate_number = models.CharField("车牌号", max_length=16, blank=True, default="")
    anomaly_type = models.CharField(
        "异常类型", max_length=20, choices=ANOMALY_TYPE_CHOICES, db_index=True
    )
    description = models.TextField("异常说明", blank=True, default="")
    status = models.CharField(
        "处理状态", max_length=10, choices=ANOMALY_STATUS_CHOICES, default="pending", db_index=True
    )
    handler = models.ForeignKey(
        User, verbose_name="处理人", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="handled_anomalies"
    )
    handled_at = models.DateTimeField("处理时间", null=True, blank=True)
    handle_note = models.CharField("处理说明", max_length=200, blank=True, default="")
    created_at = models.DateTimeField("发生时间", auto_now_add=True)

    class Meta:
        db_table = "anomaly"
        verbose_name = verbose_name_plural = "异常台账"
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.get_anomaly_type_display()} - {self.plate_number}"

    @property
    def type_label(self):
        return self.get_anomaly_type_display()

    @property
    def status_label(self):
        return self.get_status_display()


class OperationLog(models.Model):
    """操作日志。"""

    operator = models.ForeignKey(
        User, verbose_name="操作人", on_delete=models.SET_NULL, null=True, blank=True
    )
    action = models.CharField("动作", max_length=32, db_index=True)
    target = models.CharField("操作对象", max_length=64, blank=True, default="")
    detail = models.TextField("明细", blank=True, default="")
    ip = models.GenericIPAddressField("IP", null=True, blank=True)
    created_at = models.DateTimeField("时间", auto_now_add=True, db_index=True)

    class Meta:
        db_table = "operation_log"
        verbose_name = verbose_name_plural = "操作日志"
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.action} {self.target}"
