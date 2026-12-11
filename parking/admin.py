from django.contrib import admin

from parking.models import (
    Anomaly,
    BillingRule,
    MonthlyCard,
    OperationLog,
    ParkingLot,
    ParkingRecord,
    Vehicle,
)


@admin.register(Vehicle)
class VehicleAdmin(admin.ModelAdmin):
    list_display = ("plate_number", "owner_name", "phone", "vehicle_type", "status", "created_at")
    search_fields = ("plate_number", "owner_name", "phone")
    list_filter = ("vehicle_type", "status")


@admin.register(MonthlyCard)
class MonthlyCardAdmin(admin.ModelAdmin):
    list_display = ("vehicle", "start_date", "end_date", "amount", "status")
    search_fields = ("vehicle__plate_number",)
    list_filter = ("status",)


@admin.register(ParkingRecord)
class ParkingRecordAdmin(admin.ModelAdmin):
    list_display = ("plate_number", "entry_time", "exit_time", "duration_minutes",
                    "amount", "status", "source", "operator")
    search_fields = ("plate_number",)
    list_filter = ("status", "source")


@admin.register(BillingRule)
class BillingRuleAdmin(admin.ModelAdmin):
    list_display = ("name", "free_minutes", "first_hour_price", "extra_hour_price",
                    "daily_cap", "is_active")


@admin.register(ParkingLot)
class ParkingLotAdmin(admin.ModelAdmin):
    list_display = ("name", "total_spaces", "address", "is_active")


@admin.register(Anomaly)
class AnomalyAdmin(admin.ModelAdmin):
    list_display = ("anomaly_type", "plate_number", "status", "handler", "handled_at", "created_at")
    list_filter = ("anomaly_type", "status")


@admin.register(OperationLog)
class OperationLogAdmin(admin.ModelAdmin):
    list_display = ("action", "target", "operator", "ip", "created_at")
    list_filter = ("action",)
