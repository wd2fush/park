"""角色与权限辅助。"""
from functools import wraps

from django.conf import settings
from django.shortcuts import redirect
from django.urls import reverse

from utils.api import fail


def is_admin(user) -> bool:
    if not user.is_authenticated:
        return False
    return user.is_superuser or user.groups.filter(name=settings.ROLE_ADMIN).exists()


def is_cashier(user) -> bool:
    if not user.is_authenticated:
        return False
    return user.groups.filter(name=settings.ROLE_CASHIER).exists()


def role_label(user) -> str:
    if is_admin(user):
        return settings.ROLE_ADMIN
    if is_cashier(user):
        return settings.ROLE_CASHIER
    return "普通用户"


def admin_required(view_func):
    """仅管理员可访问；Ajax 请求返回统一错误结构，页面请求跳转。"""

    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if is_admin(request.user):
            return view_func(request, *args, **kwargs)
        if request.headers.get("x-requested-with") == "XMLHttpRequest" or "/api/" in request.path:
            return fail("仅管理员可执行该操作。")
        return redirect(f"{reverse('parking:dashboard')}?denied=1")

    return wrapper
