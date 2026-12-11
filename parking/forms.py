"""表单定义：ModelForm 校验 + 字段级错误。"""
from datetime import date, timedelta

from django import forms
from django.utils import timezone

from parking.models import BillingRule, MonthlyCard, ParkingLot, Vehicle


class VehicleForm(forms.ModelForm):
    class Meta:
        model = Vehicle
        fields = ["plate_number", "owner_name", "phone", "vehicle_type", "photo", "status", "remark"]
        widgets = {
            "plate_number": forms.TextInput(
                attrs={"class": "form-control text-uppercase", "placeholder": "如 京A12345",
                       "maxlength": 8, "autocomplete": "off"}
            ),
            "owner_name": forms.TextInput(attrs={"class": "form-control", "placeholder": "车主姓名"}),
            "phone": forms.TextInput(attrs={"class": "form-control", "placeholder": "11 位手机号",
                                             "maxlength": 11}),
            "vehicle_type": forms.Select(attrs={"class": "form-select"}),
            "status": forms.Select(attrs={"class": "form-select"}),
            "remark": forms.TextInput(attrs={"class": "form-control", "placeholder": "选填"}),
            "photo": forms.ClearableFileInput(attrs={"class": "form-control", "accept": "image/*"}),
        }

    def clean_plate_number(self):
        plate = (self.cleaned_data.get("plate_number") or "").strip().upper()
        exists = Vehicle.objects.filter(plate_number=plate)
        if self.instance.pk:
            exists = exists.exclude(pk=self.instance.pk)
        if exists.exists():
            raise forms.ValidationError("该车牌号已建档，请勿重复添加。")
        return plate


class MonthlyCardForm(forms.ModelForm):
    class Meta:
        model = MonthlyCard
        fields = ["vehicle", "start_date", "end_date", "amount", "status"]
        widgets = {
            "vehicle": forms.Select(attrs={"class": "form-select"}),
            "start_date": forms.DateInput(attrs={"class": "form-control", "type": "date"}, format="%Y-%m-%d"),
            "end_date": forms.DateInput(attrs={"class": "form-control", "type": "date"}, format="%Y-%m-%d"),
            "amount": forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0"}),
            "status": forms.Select(attrs={"class": "form-select"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["vehicle"].queryset = Vehicle.objects.filter(status="normal").order_by("plate_number")
        self.fields["vehicle"].label_from_instance = lambda obj: f"{obj.plate_number}（{obj.owner_name}）"
        self.fields["start_date"].input_formats = ["%Y-%m-%d"]
        self.fields["end_date"].input_formats = ["%Y-%m-%d"]
        if not self.instance.pk:
            today = date.today()
            self.fields["start_date"].initial = today
            self.fields["end_date"].initial = today + timedelta(days=30)

    def clean_start_date(self):
        start = self.cleaned_data.get("start_date")
        if start is None:
            raise forms.ValidationError("请选择生效日期。")
        return start

    def clean_end_date(self):
        end = self.cleaned_data.get("end_date")
        start = self.cleaned_data.get("start_date")
        if end is None:
            raise forms.ValidationError("请选择到期日期。")
        if start and end < start:
            raise forms.ValidationError(f"到期日期不能早于生效日期（{start:%Y-%m-%d}）。")
        return end

    def clean(self):
        cleaned = super().clean()
        vehicle = cleaned.get("vehicle")
        start = cleaned.get("start_date")
        end = cleaned.get("end_date")
        if vehicle and start and end and end >= start:
            overlapped = MonthlyCard.objects.filter(
                vehicle=vehicle, status="active", start_date__lte=end, end_date__gte=start
            )
            if self.instance.pk:
                overlapped = overlapped.exclude(pk=self.instance.pk)
            card = overlapped.first()
            if card:
                self.add_error(
                    "vehicle",
                    f"该车辆已存在区间重叠的月卡（{card.start_date:%Y-%m-%d} ~ {card.end_date:%Y-%m-%d}）。",
                )
        return cleaned


class BillingRuleForm(forms.ModelForm):
    """计费规则配置表单。"""

    class Meta:
        model = BillingRule
        fields = ["name", "free_minutes", "billing_unit_minutes", "first_hour_price",
                  "extra_hour_price", "daily_cap"]
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "free_minutes": forms.NumberInput(attrs={"class": "form-control", "min": "0", "max": "120"}),
            "billing_unit_minutes": forms.NumberInput(attrs={"class": "form-control", "min": "1", "max": "60"}),
            "first_hour_price": forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0"}),
            "extra_hour_price": forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0"}),
            "daily_cap": forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0"}),
        }

    def clean_daily_cap(self):
        cap = self.cleaned_data.get("daily_cap")
        first = self.cleaned_data.get("first_hour_price")
        if cap is not None and first is not None and cap < first:
            raise forms.ValidationError("单日封顶金额不能小于首小时单价。")
        return cap


class ParkingLotForm(forms.ModelForm):
    """车场信息配置表单。"""

    class Meta:
        model = ParkingLot
        fields = ["name", "total_spaces", "address"]
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "total_spaces": forms.NumberInput(attrs={"class": "form-control", "min": "1", "max": "5000"}),
            "address": forms.TextInput(attrs={"class": "form-control"}),
        }
