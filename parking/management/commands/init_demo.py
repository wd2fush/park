"""初始化演示数据：账号、角色、车场、计费规则、车辆、月卡与历史停车记录。"""
import random
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import Group, User
from django.core.management.base import BaseCommand
from django.utils import timezone

from parking.models import (
    Anomaly,
    BillingRule,
    MonthlyCard,
    ParkingLot,
    ParkingRecord,
    Vehicle,
)
from utils.billing import BillingRule as BillingRuleData
from utils.billing import calculate_fee

VEHICLES = [
    ("京A12345", "张伟", "13800138001", "小型车"),
    ("京B67890", "李娜", "13800138002", "SUV"),
    ("京C24680", "王强", "13800138003", "新能源"),
    ("京D13579", "赵敏", "13800138004", "MPV"),
    ("京E86420", "陈杰", "13800138005", "小型车"),
    ("京F11223", "刘洋", "13800138006", "货车"),
    ("京G44556", "孙悦", "13800138007", "新能源"),
    ("京H77889", "周涛", "13800138008", "SUV"),
]


class Command(BaseCommand):
    help = "初始化演示数据（幂等，可重复执行）"

    def handle(self, *args, **options):
        self.create_groups_and_users()
        self.create_lot_and_rule()
        vehicles = self.create_vehicles()
        self.create_cards(vehicles)
        self.create_records(vehicles)
        self.stdout.write(self.style.SUCCESS("演示数据初始化完成。"))

    def create_groups_and_users(self):
        admin_group, _ = Group.objects.get_or_create(name=settings.ROLE_ADMIN)
        cashier_group, _ = Group.objects.get_or_create(name=settings.ROLE_CASHIER)

        admin, created = User.objects.get_or_create(
            username="admin", defaults={"is_staff": True, "is_superuser": True,
                                        "email": "admin@example.com"}
        )
        if created:
            admin.set_password("123456")
            admin.save()
        admin.groups.add(admin_group)

        cashier, created = User.objects.get_or_create(
            username="cashier", defaults={"is_staff": True, "email": "cashier@example.com"}
        )
        if created:
            cashier.set_password("123456")
            cashier.save()
        cashier.groups.add(cashier_group)
        self.stdout.write("账号：admin / 123456（管理员）、cashier / 123456（收费员）")

    def create_lot_and_rule(self):
        if not ParkingLot.objects.exists():
            ParkingLot.objects.create(
                name="校园中心停车场", total_spaces=120, address="文汇路 1 号校园东门"
            )
        if not BillingRule.objects.exists():
            BillingRule.objects.create(
                name="默认计费规则",
                free_minutes=settings.DEFAULT_BILLING_RULE["free_minutes"],
                billing_unit_minutes=settings.DEFAULT_BILLING_RULE["billing_unit_minutes"],
                first_hour_price=Decimal(settings.DEFAULT_BILLING_RULE["first_hour_price"]),
                extra_hour_price=Decimal(settings.DEFAULT_BILLING_RULE["extra_hour_price"]),
                daily_cap=Decimal(settings.DEFAULT_BILLING_RULE["daily_cap"]),
            )

    def create_vehicles(self):
        vehicles = []
        for plate, owner, phone, vehicle_type in VEHICLES:
            vehicle, _ = Vehicle.objects.get_or_create(
                plate_number=plate,
                defaults={"owner_name": owner, "phone": phone, "vehicle_type": vehicle_type},
            )
            vehicles.append(vehicle)
        return vehicles

    def create_cards(self, vehicles):
        today = date.today()
        plans = [
            (vehicles[0], today - timedelta(days=10), today + timedelta(days=20), "300.00"),
            (vehicles[1], today - timedelta(days=25), today + timedelta(days=5), "300.00"),
            (vehicles[2], today - timedelta(days=40), today + timedelta(days=3), "450.00"),
            (vehicles[6], today, today + timedelta(days=30), "450.00"),
        ]
        for vehicle, start, end, amount in plans:
            if MonthlyCard.objects.filter(vehicle=vehicle, start_date=start, end_date=end).exists():
                continue
            MonthlyCard.objects.create(
                vehicle=vehicle, start_date=start, end_date=end, amount=Decimal(amount)
            )

    def create_records(self, vehicles):
        if ParkingRecord.objects.exists():
            self.stdout.write("已存在停车记录，跳过历史数据生成。")
            return

        op = User.objects.filter(username="admin").first()
        rule = BillingRule.get_active()
        rule_data = BillingRuleData.build(
            {
                "free_minutes": rule.free_minutes,
                "billing_unit_minutes": rule.billing_unit_minutes,
                "first_hour_price": rule.first_hour_price,
                "extra_hour_price": rule.extra_hour_price,
                "daily_cap": rule.daily_cap,
            }
        )
        now = datetime.now()
        random.seed(20261210)

        for days_ago in range(6, -1, -1):
            day = (now - timedelta(days=days_ago)).date()
            count = random.randint(4, 9)
            for _ in range(count):
                vehicle = random.choice(vehicles)
                entry_hour = random.randint(7, 20)
                entry_minute = random.randint(0, 59)
                entry_time = datetime.combine(day, time(entry_hour, entry_minute))
                stay_minutes = random.choice([8, 18, 35, 55, 75, 100, 150, 220, 300, 420])
                exit_time = entry_time + timedelta(minutes=stay_minutes)
                if exit_time.date() != day and days_ago == 0 and exit_time > now:
                    exit_time = now - timedelta(minutes=random.randint(1, 30))

                card = vehicle.valid_card(day)
                if card:
                    amount = Decimal("0.00")
                    status = "monthly"
                    detail = f"停车 {stay_minutes} 分钟；月卡有效期内免收停车费。"
                else:
                    result = calculate_fee(entry_time, exit_time, rule_data)
                    amount = result["amount"]
                    detail = result["detail"]
                    status = "paid" if amount > 0 else "free"

                ParkingRecord.objects.create(
                    plate_number=vehicle.plate_number,
                    vehicle=vehicle,
                    entry_time=entry_time,
                    exit_time=exit_time,
                    duration_minutes=int((exit_time - entry_time).total_seconds() // 60),
                    amount=amount,
                    billing_detail=detail,
                    status=status,
                    entry_confidence=Decimal(str(round(random.uniform(0.82, 0.99), 4))),
                    exit_confidence=Decimal(str(round(random.uniform(0.80, 0.99), 4))),
                    source=random.choice(["auto"] * 5 + ["manual"]),
                    operator=op,
                )

        # 在场车辆
        for vehicle in vehicles[3:6]:
            ParkingRecord.objects.create(
                plate_number=vehicle.plate_number,
                vehicle=vehicle,
                entry_time=now - timedelta(hours=random.randint(1, 4)),
                status="parked",
                entry_confidence=Decimal("0.9300"),
                operator=op,
            )

        # 示例异常
        Anomaly.objects.get_or_create(
            plate_number=vehicles[7].plate_number,
            anomaly_type="no_entry",
            defaults={"description": "出场时未找到入场记录，需人工补录入场时间后结算。"},
        )
        Anomaly.objects.get_or_create(
            plate_number=vehicles[4].plate_number,
            anomaly_type="low_confidence",
            defaults={"description": "出口识别置信度 62.4%，低于阈值 75%，已人工确认车牌后完成结算。"},
        )
        self.stdout.write("已生成近 7 天停车记录与示例异常。")
