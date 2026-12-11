"""车场与计费规则配置（管理员）。"""
from django.shortcuts import render

from parking.forms import BillingRuleForm, ParkingLotForm
from parking.models import BillingRule, ParkingLot
from parking.permissions import admin_required
from parking.services import log_operation
from utils.api import fail, form_error_payload, ok


@admin_required
def config_view(request):
    rule = BillingRule.get_active()
    lot = ParkingLot.get_active()
    return render(
        request,
        "config.html",
        {
            "rule": rule,
            "lot": lot,
            "rule_form": BillingRuleForm(instance=rule),
            "lot_form": ParkingLotForm(instance=lot),
            "rules": BillingRule.objects.all()[:10],
        },
    )


@admin_required
def config_rule_save(request):
    if request.method != "POST":
        return fail("仅支持 POST 请求。")
    rule = BillingRule.get_active()
    form = BillingRuleForm(request.POST, instance=rule)
    if not form.is_valid():
        return form_error_payload(form)
    rule = form.save()
    log_operation(
        request.user, "修改计费规则", rule.name,
        f"免费 {rule.free_minutes} 分钟，首小时 {rule.first_hour_price} 元，"
        f"之后 {rule.extra_hour_price} 元/小时，单日封顶 {rule.daily_cap} 元",
        request,
    )
    return ok({"message": "计费规则已保存，后续出场结算立即生效。"})


@admin_required
def config_lot_save(request):
    if request.method != "POST":
        return fail("仅支持 POST 请求。")
    lot = ParkingLot.get_active()
    form = ParkingLotForm(request.POST, instance=lot)
    if not form.is_valid():
        return form_error_payload(form)
    lot = form.save()
    log_operation(request.user, "修改车场配置", lot.name,
                  f"总车位 {lot.total_spaces}，地址 {lot.address}", request)
    return ok({"message": "车场信息已保存。"})
