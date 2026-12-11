"""数据统计看板。"""
from datetime import date, timedelta

from django.db.models import Count, Sum
from django.db.models.functions import ExtractHour, TruncDate
from django.shortcuts import render
from django.utils import timezone

from parking.models import Anomaly, ParkingLot, ParkingRecord
from parking.permissions import is_admin
from parking.services import monthly_card_alert, scan_overtime
from utils.api import ok


def _trend(days=7):
    today = date.today()
    start = today - timedelta(days=days - 1)
    rows = (
        ParkingRecord.objects.filter(exit_time__date__gte=start)
        .annotate(day=TruncDate("exit_time"))
        .values("day")
        .annotate(income=Sum("amount"), orders=Count("id"))
        .order_by("day")
    )
    mapping = {row["day"]: row for row in rows}
    labels, income, orders, dates = [], [], [], []
    for offset in range(days):
        day = start + timedelta(days=offset)
        labels.append(day.strftime("%m-%d"))
        dates.append(day.strftime("%Y-%m-%d"))
        row = mapping.get(day)
        income.append(round(float(row["income"]), 2) if row and row["income"] else 0.0)
        orders.append(row["orders"] if row else 0)
    return labels, income, orders, dates


def _type_distribution():
    rows = (
        ParkingRecord.objects.filter(vehicle__isnull=False)
        .values("vehicle__vehicle_type")
        .annotate(count=Count("id"))
        .order_by("-count")
    )
    items = [
        {"name": row["vehicle__vehicle_type"] or "其他", "value": row["count"]} for row in rows
    ]
    unbound = ParkingRecord.objects.filter(vehicle__isnull=True).count()
    if unbound:
        items.append({"name": "未建档", "value": unbound})
    return items


def _hour_distribution(day):
    rows = (
        ParkingRecord.objects.filter(entry_time__date=day)
        .annotate(hour=ExtractHour("entry_time"))
        .values("hour")
        .annotate(count=Count("id"))
        .order_by("hour")
    )
    mapping = {row["hour"]: row["count"] for row in rows}
    return [mapping.get(hour, 0) for hour in range(24)]


def _metrics():
    today = date.today()
    lot = ParkingLot.get_active()
    today_records = ParkingRecord.objects.filter(entry_time__date=today)
    today_income = (
        ParkingRecord.objects.filter(exit_time__date=today).aggregate(total=Sum("amount"))["total"] or 0
    )
    return {
        "today_entries": today_records.count(),
        "today_exits": ParkingRecord.objects.filter(exit_time__date=today).count(),
        "parked": lot.occupied_count,
        "total_spaces": lot.total_spaces,
        "available": lot.available_spaces,
        "occupancy_rate": lot.occupancy_rate,
        "today_income": f"{float(today_income):.2f}",
        "pending_anomalies": Anomaly.objects.filter(status="pending").count(),
        "today_free": ParkingRecord.objects.filter(exit_time__date=today, status="free").count(),
        "today_monthly": ParkingRecord.objects.filter(exit_time__date=today, status="monthly").count(),
        "today_manual": today_records.filter(source="manual").count(),
    }


def _payload():
    labels, income, orders, dates = _trend()
    today = date.today()
    return {
        "metrics": _metrics(),
        "trend": {"labels": labels, "income": income, "orders": orders, "dates": dates},
        "type_distribution": _type_distribution(),
        "hour_distribution": _hour_distribution(today),
        "today": today.strftime("%Y-%m-%d"),
    }


def dashboard(request):
    scan_overtime()
    data = _payload()
    context = {
        **data,
        "chart_data": data,
        "lot": ParkingLot.get_active(),
        "recent_records": ParkingRecord.objects.select_related("vehicle").order_by("-entry_time")[:6],
        "pending_list": Anomaly.objects.filter(status="pending").order_by("-created_at")[:5],
        "expiring_cards": monthly_card_alert(7),
        "can_export": is_admin(request.user),
        "denied": request.GET.get("denied") == "1",
    }
    return render(request, "dashboard.html", context)


def dashboard_charts(request):
    return ok(_payload())
