"""通用 Ajax 响应封装，统一 {"status", "data", "error"} 结构。"""
from django.http import JsonResponse


def ok(data=None, **extra):
    payload = {"status": True, "data": data, "error": None, "errors": {}, **extra}
    return JsonResponse(payload)


def fail(error, errors=None, data=None, **extra):
    payload = {"status": False, "data": data, "error": error, "errors": errors or {}, **extra}
    return JsonResponse(payload)


def form_error_payload(form):
    """把 ModelForm 的错误整理为字段级结构。"""
    errors = {}
    for field, messages in form.errors.items():
        key = "non_field" if field == "__all__" else field
        errors.setdefault(key, []).extend([str(m) for m in messages])
    first = next((msgs[0] for msgs in errors.values() if msgs), "表单校验未通过")
    return fail(first, errors=errors)
