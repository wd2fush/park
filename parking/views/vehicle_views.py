"""车辆档案、月卡管理与车牌校验。"""
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone

from parking.forms import MonthlyCardForm, VehicleForm
from parking.models import MonthlyCard, Vehicle
from parking.permissions import admin_required
from parking.services import log_operation
from utils.api import fail, form_error_payload, ok
from utils.plate import is_valid_plate, normalize_plate


def _querystring(request, exclude=("page",)):
    params = request.GET.copy()
    for key in exclude:
        params.pop(key, None)
    encoded = params.urlencode()
    return f"&{encoded}" if encoded else ""


def _is_ajax(request):
    return request.headers.get("x-requested-with") == "XMLHttpRequest" or request.GET.get("partial") == "1"


def _vehicle_payload(vehicle):
    card = vehicle.valid_card()
    return {
        "id": vehicle.pk,
        "plate_number": vehicle.plate_number,
        "owner_name": vehicle.owner_name,
        "phone": vehicle.phone,
        "vehicle_type": vehicle.vehicle_type,
        "status": vehicle.status,
        "status_label": vehicle.get_status_display(),
        "photo": vehicle.photo.url if vehicle.photo else "",
        "remark": vehicle.remark,
        "is_monthly": card is not None,
        "card_text": f"{card.start_date:%Y-%m-%d} 至 {card.end_date:%Y-%m-%d}" if card else "非月卡",
    }


# ------------------------------------------------------------------ 车辆档案


@admin_required
def vehicle_list(request):
    keyword = (request.GET.get("q") or "").strip()
    vehicles = Vehicle.objects.all()
    if keyword:
        vehicles = vehicles.filter(
            Q(plate_number__icontains=keyword.upper())
            | Q(owner_name__icontains=keyword)
            | Q(phone__icontains=keyword)
        )
    paginator = Paginator(vehicles, 10)
    page = paginator.get_page(request.GET.get("page"))
    context = {
        "page_obj": page,
        "keyword": keyword,
        "total": paginator.count,
        "querystring": _querystring(request),
        "vehicle_types": [c[0] for c in Vehicle._meta.get_field("vehicle_type").choices],
    }
    template = "parking/_vehicle_table.html" if _is_ajax(request) else "vehicles.html"
    return render(request, template, context)


@admin_required
def vehicle_save(request):
    if request.method != "POST":
        return fail("仅支持 POST 请求。")

    vehicle_id = request.POST.get("id")
    instance = Vehicle.objects.filter(pk=vehicle_id).first() if vehicle_id else None
    if vehicle_id and instance is None:
        return fail("车辆不存在或已被删除。")

    form = VehicleForm(request.POST, request.FILES, instance=instance)
    if not form.is_valid():
        return form_error_payload(form)

    vehicle = form.save()
    action = "编辑车辆" if instance else "新增车辆"
    log_operation(request.user, action, vehicle.plate_number,
                  f"{vehicle.owner_name} / {vehicle.phone} / {vehicle.vehicle_type}", request)
    return ok(
        {"item": _vehicle_payload(vehicle), "message": f"{action}成功。"},
        message=f"{action}成功。",
    )


@admin_required
def vehicle_delete(request):
    if request.method != "POST":
        return fail("仅支持 POST 请求。")
    vehicle = Vehicle.objects.filter(pk=request.POST.get("id")).first()
    if vehicle is None:
        return fail("车辆不存在或已被删除。")
    if vehicle.records.filter(status="parked").exists():
        return fail("该车辆当前仍在场内，无法删除。")
    plate = vehicle.plate_number
    vehicle.delete()
    log_operation(request.user, "删除车辆", plate, "", request)
    return ok({"message": f"车辆 {plate} 已删除。"})


def vehicle_detail(request, pk):
    vehicle = Vehicle.objects.filter(pk=pk).first()
    if vehicle is None:
        return fail("车辆不存在。")
    return ok(_vehicle_payload(vehicle))


def plate_validate(request):
    """前端实时校验车牌格式（扩展功能 7）。"""
    plate = normalize_plate(request.GET.get("plate", ""))
    if not plate:
        return ok({"valid": False, "plate": "", "message": ""})
    if not is_valid_plate(plate):
        return ok({"valid": False, "plate": plate, "message": "车牌格式不正确"})
    exists = Vehicle.objects.filter(plate_number=plate).first()
    return ok(
        {
            "valid": True,
            "plate": plate,
            "exists": exists is not None,
            "message": f"已建档：{exists.owner_name}（{exists.vehicle_type}）" if exists else "格式正确，未建档",
        }
    )


# ------------------------------------------------------------------ 月卡


def _card_payload(card):
    return {
        "id": card.pk,
        "vehicle_id": card.vehicle_id,
        "plate_number": card.vehicle.plate_number,
        "owner_name": card.vehicle.owner_name,
        "start_date": card.start_date.strftime("%Y-%m-%d"),
        "end_date": card.end_date.strftime("%Y-%m-%d"),
        "amount": f"{card.amount:.2f}",
        "status": card.status,
        "state_label": card.state_label,
        "days_left": card.days_left,
    }


@admin_required
def card_list(request):
    keyword = (request.GET.get("q") or "").strip()
    state = request.GET.get("state") or ""
    cards = MonthlyCard.objects.select_related("vehicle")
    if keyword:
        cards = cards.filter(
            Q(vehicle__plate_number__icontains=keyword.upper()) | Q(vehicle__owner_name__icontains=keyword)
        )

    today = date.today()
    if state == "valid":
        cards = cards.filter(status="active", start_date__lte=today, end_date__gte=today)
    elif state == "expired":
        cards = cards.filter(Q(end_date__lt=today) | Q(status="disabled"))
    elif state == "soon":
        cards = cards.filter(
            status="active", end_date__gte=today, end_date__lte=today + timedelta(days=7)
        )

    paginator = Paginator(cards, 10)
    page = paginator.get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    context = {
        "page_obj": page,
        "keyword": keyword,
        "state": state,
        "total": paginator.count,
        "base_query": params.urlencode(),
        "vehicles": Vehicle.objects.filter(status="normal").order_by("plate_number"),
        "today": today,
    }
    template = "parking/_card_table.html" if _is_ajax(request) else "cards.html"
    return render(request, template, context)


@admin_required
def card_save(request):
    if request.method != "POST":
        return fail("仅支持 POST 请求。")

    card_id = request.POST.get("id")
    instance = MonthlyCard.objects.filter(pk=card_id).first() if card_id else None
    if card_id and instance is None:
        return fail("月卡不存在或已被删除。")

    form = MonthlyCardForm(request.POST, instance=instance)
    if not form.is_valid():
        return form_error_payload(form)

    card = form.save()
    action = "编辑月卡" if instance else "新增月卡"
    log_operation(request.user, action, card.vehicle.plate_number,
                  f"{card.start_date} ~ {card.end_date}，金额 {card.amount}", request)
    return ok({"item": _card_payload(card), "message": f"{action}成功。"},
              message=f"{action}成功。")


@admin_required
def card_delete(request):
    if request.method != "POST":
        return fail("仅支持 POST 请求。")
    card = MonthlyCard.objects.select_related("vehicle").filter(pk=request.POST.get("id")).first()
    if card is None:
        return fail("月卡不存在或已被删除。")
    plate, period = card.vehicle.plate_number, f"{card.start_date} ~ {card.end_date}"
    card.delete()
    log_operation(request.user, "删除月卡", plate, period, request)
    return ok({"message": f"{plate} 的月卡已删除。"})


@admin_required
def card_renew(request):
    """月卡续费：在原有到期日基础上顺延。"""
    if request.method != "POST":
        return fail("仅支持 POST 请求。")
    card = MonthlyCard.objects.select_related("vehicle").filter(pk=request.POST.get("id")).first()
    if card is None:
        return fail("月卡不存在。")
    try:
        days = int(request.POST.get("days") or 30)
    except ValueError:
        days = 30
    if days <= 0 or days > 365:
        return fail("续费天数需在 1~365 天之间。")

    base = max(card.end_date, date.today())
    card.end_date = base + timedelta(days=days)
    card.status = "active"
    card.save(update_fields=["end_date", "status", "updated_at"])
    log_operation(request.user, "月卡续费", card.vehicle.plate_number,
                  f"顺延 {days} 天，到期日 {card.end_date}", request)
    return ok({"item": _card_payload(card), "message": f"续费成功，新的到期日为 {card.end_date:%Y-%m-%d}。"})


def card_template(request):
    """下载月卡批量导入模板。"""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "月卡导入"
    headers = ["车牌号", "生效日期", "到期日期", "金额", "状态(生效/停用，可空)"]
    sheet.append(headers)
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F6F5C")
        cell.alignment = Alignment(horizontal="center")
    sheet.append(["京A12345", "2026-01-01", "2026-01-31", 300, "生效"])
    for column, width in zip("ABCDE", (16, 14, 14, 10, 22)):
        sheet.column_dimensions[column].width = width

    response = HttpResponse(
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    response["Content-Disposition"] = 'attachment; filename="monthly_card_template.xlsx"'
    workbook.save(response)
    return response


def _parse_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%Y%m%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _parse_amount(value):
    if value in (None, ""):
        return Decimal("0.00")
    try:
        return Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None


@admin_required
def card_import(request):
    """Excel 批量导入月卡。车牌已有有效月卡的记录跳过并统计。"""
    if request.method != "POST":
        return fail("仅支持 POST 请求。")
    upload = request.FILES.get("file")
    if upload is None:
        return fail("请选择要导入的 Excel 文件。")
    if not upload.name.lower().endswith((".xlsx", ".xlsm")):
        return fail("仅支持 .xlsx 格式的 Excel 文件。")

    from openpyxl import load_workbook

    try:
        workbook = load_workbook(upload, data_only=True)
    except Exception:
        return fail("Excel 文件解析失败，请使用标准模板。")

    sheet = workbook.active
    created, skipped, errors = 0, 0, []
    today = date.today()

    for row_index, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
        if row is None or all(cell in (None, "") for cell in row):
            continue
        plate = normalize_plate(row[0] if len(row) > 0 else "")
        start = _parse_date(row[1] if len(row) > 1 else None)
        end = _parse_date(row[2] if len(row) > 2 else None)
        amount = _parse_amount(row[3] if len(row) > 3 else None)
        status_text = str(row[4]).strip() if len(row) > 4 and row[4] else ""

        if not plate:
            errors.append({"row": row_index, "plate": "", "reason": "车牌号为空"})
            continue
        if not is_valid_plate(plate):
            errors.append({"row": row_index, "plate": plate, "reason": "车牌号格式不正确"})
            continue
        if not start or not end:
            errors.append({"row": row_index, "plate": plate, "reason": "日期格式错误（应为 YYYY-MM-DD）"})
            continue
        if end < start:
            errors.append({"row": row_index, "plate": plate, "reason": "到期日期早于生效日期"})
            continue
        if amount is None:
            errors.append({"row": row_index, "plate": plate, "reason": "金额格式错误"})
            continue

        vehicle = Vehicle.objects.filter(plate_number=plate).first()
        if vehicle is None:
            errors.append({"row": row_index, "plate": plate, "reason": "车牌未建档，请先新增车辆"})
            continue

        exists = MonthlyCard.objects.filter(
            vehicle=vehicle, status="active", start_date__lte=end, end_date__gte=start
        ).exists()
        if exists:
            skipped += 1
            continue

        MonthlyCard.objects.create(
            vehicle=vehicle,
            start_date=start,
            end_date=end,
            amount=amount,
            status="disabled" if status_text in ("停用", "disabled") else "active",
        )
        created += 1

    log_operation(request.user, "导入月卡", upload.name,
                  f"新增 {created} 条，跳过 {skipped} 条，失败 {len(errors)} 条", request)
    return ok(
        {
            "created": created,
            "skipped": skipped,
            "errors": errors[:50],
            "message": f"导入完成：新增 {created} 条，跳过 {skipped} 条（已有有效月卡），失败 {len(errors)} 条。",
        }
    )
