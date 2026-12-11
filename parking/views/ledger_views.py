"""停车记录台账、异常台账与操作日志。"""
from datetime import date

from django.core.paginator import Paginator
from django.db.models import Q, Sum
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.utils.dateparse import parse_date

from parking.models import ANOMALY_TYPE_CHOICES, Anomaly, OperationLog, ParkingRecord
from parking.permissions import admin_required, is_admin
from parking.services import log_operation
from utils.api import fail, ok


def _filtered_records(request):
    records = ParkingRecord.objects.select_related("vehicle", "operator")
    plate = (request.GET.get("plate") or "").strip()
    status = request.GET.get("status") or ""
    date_from = request.GET.get("date_from") or ""
    date_to = request.GET.get("date_to") or ""

    if plate:
        records = records.filter(plate_number__icontains=plate.upper())
    if status:
        records = records.filter(status=status)
    if date_from:
        records = records.filter(entry_time__date__gte=parse_date(date_from) or date_from)
    if date_to:
        records = records.filter(entry_time__date__lte=parse_date(date_to) or date_to)
    return records, {"plate": plate, "status": status, "date_from": date_from, "date_to": date_to}


def record_list(request):
    records, filters = _filtered_records(request)
    summary = records.aggregate(total_amount=Sum("amount"))
    paginator = Paginator(records, 12)
    page = paginator.get_page(request.GET.get("page"))

    params = request.GET.copy()
    params.pop("page", None)
    querystring = params.urlencode()

    context = {
        "page_obj": page,
        "filters": filters,
        "querystring": f"&{querystring}" if querystring else "",
        "filter_querystring": querystring,
        "total": paginator.count,
        "total_amount": summary["total_amount"] or 0,
        "status_choices": ParkingRecord._meta.get_field("status").choices,
        "can_export": is_admin(request.user),
    }
    template = "parking/_record_table.html" if request.GET.get("partial") == "1" else "records.html"
    return render(request, template, context)


def record_detail(request, pk):
    record = ParkingRecord.objects.select_related("vehicle", "operator").filter(pk=pk).first()
    if record is None:
        return fail("记录不存在。")
    anomalies = [
        {
            "type": a.get_anomaly_type_display(),
            "description": a.description,
            "status": a.get_status_display(),
            "created_at": a.created_at.strftime("%Y-%m-%d %H:%M"),
        }
        for a in record.anomalies.all()
    ]
    return ok(
        {
            "id": record.pk,
            "plate_number": record.plate_number,
            "owner_name": record.vehicle.owner_name if record.vehicle else "未建档",
            "vehicle_type": record.vehicle.vehicle_type if record.vehicle else "-",
            "entry_time": record.entry_time.strftime("%Y-%m-%d %H:%M:%S"),
            "exit_time": record.exit_time.strftime("%Y-%m-%d %H:%M:%S") if record.exit_time else "-",
            "duration_label": record.duration_label,
            "amount": f"{record.amount:.2f}",
            "status": record.status,
            "status_label": record.get_status_display(),
            "billing_detail": record.billing_detail,
            "entry_image": record.entry_image.url if record.entry_image else "",
            "exit_image": record.exit_image.url if record.exit_image else "",
            "confidence_label": record.confidence_label,
            "source_label": record.get_source_display(),
            "operator": record.operator.username if record.operator else "-",
            "remark": record.remark,
            "anomalies": anomalies,
        }
    )


@admin_required
def record_export(request):
    """按当前筛选条件导出 Excel。"""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    records, filters = _filtered_records(request)
    records = records.order_by("-entry_time")

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "停车记录"
    headers = ["序号", "车牌号", "车主", "车型", "入场时间", "出场时间", "停车时长",
               "金额(元)", "状态", "计费明细", "来源", "操作员", "置信度"]
    sheet.append(headers)
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F6F5C")
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for index, record in enumerate(records, start=1):
        sheet.append([
            index,
            record.plate_number,
            record.vehicle.owner_name if record.vehicle else "",
            record.vehicle.vehicle_type if record.vehicle else "",
            record.entry_time.strftime("%Y-%m-%d %H:%M:%S"),
            record.exit_time.strftime("%Y-%m-%d %H:%M:%S") if record.exit_time else "",
            record.duration_label if record.exit_time else "在场",
            float(record.amount),
            record.get_status_display(),
            record.billing_detail,
            record.get_source_display(),
            record.operator.username if record.operator else "",
            record.confidence_label,
        ])

    widths = [6, 14, 10, 10, 20, 20, 14, 12, 10, 60, 10, 12, 10]
    for idx, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(idx)].width = width
    sheet.freeze_panes = "A2"

    log_operation(request.user, "导出停车记录", "Excel",
                  f"筛选条件：{filters}，导出 {records.count()} 条", request)

    response = HttpResponse(
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    filename = f"parking_records_{date.today():%Y%m%d}.xlsx"
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    workbook.save(response)
    return response


def record_day(request):
    """图表联动：某日流水明细。"""
    day = parse_date(request.GET.get("date", "")) or date.today()
    records = ParkingRecord.objects.filter(exit_time__date=day).select_related("vehicle").order_by("-exit_time")
    items = [
        {
            "id": r.pk,
            "plate_number": r.plate_number,
            "exit_time": r.exit_time.strftime("%H:%M") if r.exit_time else "",
            "duration_label": r.duration_label,
            "amount": f"{r.amount:.2f}",
            "status_label": r.get_status_display(),
        }
        for r in records
    ]
    return ok(
        {
            "date": day.strftime("%Y-%m-%d"),
            "count": len(items),
            "amount": f"{sum(float(i['amount']) for i in items):.2f}",
            "items": items,
        }
    )


# ------------------------------------------------------------------ 异常台账


def anomaly_list(request):
    anomalies = Anomaly.objects.select_related("record", "handler")
    anomaly_type = request.GET.get("type") or ""
    status = request.GET.get("status") or ""
    plate = (request.GET.get("plate") or "").strip()

    if anomaly_type:
        anomalies = anomalies.filter(anomaly_type=anomaly_type)
    if status:
        anomalies = anomalies.filter(status=status)
    if plate:
        anomalies = anomalies.filter(plate_number__icontains=plate.upper())

    paginator = Paginator(anomalies, 15)
    page = paginator.get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    querystring = params.urlencode()

    context = {
        "page_obj": page,
        "total": paginator.count,
        "type_choices": ANOMALY_TYPE_CHOICES,
        "filters": {"type": anomaly_type, "status": status, "plate": plate},
        "querystring": f"&{querystring}" if querystring else "",
        "pending_count": Anomaly.objects.filter(status="pending").count(),
    }
    template = "parking/_anomaly_table.html" if request.GET.get("partial") == "1" else "anomalies.html"
    return render(request, template, context)


def anomaly_handle(request):
    if request.method != "POST":
        return fail("仅支持 POST 请求。")
    if not is_admin(request.user):
        return fail("仅管理员可处理异常。")
    anomaly = Anomaly.objects.filter(pk=request.POST.get("id")).first()
    if anomaly is None:
        return fail("异常记录不存在。")
    if anomaly.status == "resolved":
        return fail("该异常已处理，无需重复操作。")

    anomaly.status = "resolved"
    anomaly.handler = request.user
    anomaly.handled_at = timezone.now()
    anomaly.handle_note = (request.POST.get("note") or "已核实处理")[:200]
    anomaly.save(update_fields=["status", "handler", "handled_at", "handle_note"])
    log_operation(request.user, "处理异常", f"{anomaly.plate_number} {anomaly.get_anomaly_type_display()}",
                  anomaly.handle_note, request)
    return ok({"message": f"异常已标记为处理完成（处理人 {request.user.username}）。"})


# ------------------------------------------------------------------ 操作日志


def log_list(request):
    logs = OperationLog.objects.select_related("operator")
    keyword = (request.GET.get("q") or "").strip()
    action = request.GET.get("action") or ""
    if keyword:
        logs = logs.filter(
            Q(target__icontains=keyword) | Q(detail__icontains=keyword)
            | Q(operator__username__icontains=keyword)
        )
    if action:
        logs = logs.filter(action=action)

    paginator = Paginator(logs, 20)
    page = paginator.get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    querystring = params.urlencode()

    actions = (
        OperationLog.objects.order_by("action").values_list("action", flat=True).distinct()
    )
    return render(
        request,
        "logs.html",
        {
            "page_obj": page,
            "total": paginator.count,
            "keyword": keyword,
            "action": action,
            "actions": list(actions),
            "querystring": f"&{querystring}" if querystring else "",
        },
    )
