"""登录认证与图片验证码。"""
import io
import random
import string

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache

from parking.services import log_operation
from utils.api import fail, ok

CAPTCHA_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CAPTCHA_SESSION_KEY = "login_captcha"


def _captcha_code(length=4):
    return "".join(random.choices(CAPTCHA_CHARS, k=length))


@never_cache
def captcha_view(request):
    """生成图片验证码，验证码明文存放于 session。"""
    from PIL import Image, ImageDraw, ImageFont

    code = _captcha_code()
    request.session[CAPTCHA_SESSION_KEY] = code

    width, height = 130, 44
    image = Image.new("RGB", (width, height), (238, 244, 250))
    draw = ImageDraw.Draw(image)

    try:
        font = ImageFont.truetype("arial.ttf", 30)
    except OSError:
        font = ImageFont.load_default()

    for index, char in enumerate(code):
        color = tuple(random.randint(20, 110) for _ in range(3))
        draw.text((16 + index * 26 + random.randint(-2, 2), 4 + random.randint(-2, 3)),
                  char, font=font, fill=color)

    for _ in range(4):
        draw.line(
            [
                (random.randint(0, width), random.randint(0, height)),
                (random.randint(0, width), random.randint(0, height)),
            ],
            fill=tuple(random.randint(120, 200) for _ in range(3)),
            width=1,
        )
    for _ in range(60):
        draw.point((random.randint(0, width), random.randint(0, height)),
                   fill=tuple(random.randint(90, 200) for _ in range(3)))

    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    response = HttpResponse(buffer.getvalue(), content_type="image/png")
    response["Cache-Control"] = "no-store, no-cache, must-revalidate"
    response["Pragma"] = "no-cache"
    return response


def login_view(request):
    """用户名 + 密码 + 验证码登录。"""
    if request.user.is_authenticated:
        return redirect(_landing_url(request.user))

    next_url = request.POST.get("next") or request.GET.get("next") or ""

    if request.method == "GET":
        return render(request, "login.html", {"next": next_url})

    username = (request.POST.get("username") or "").strip()
    password = request.POST.get("password") or ""
    captcha = (request.POST.get("captcha") or "").strip().upper()

    errors = {}
    if settings.LOGIN_CAPTCHA_REQUIRED:
        expected = request.session.get(CAPTCHA_SESSION_KEY, "")
        if not captcha:
            errors["captcha"] = ["请输入验证码。"]
        elif captcha != expected.upper():
            errors["captcha"] = ["验证码不正确，请重新输入。"]
    if not username:
        errors["username"] = ["请输入用户名。"]
    if not password:
        errors["password"] = ["请输入密码。"]

    if errors:
        request.session.pop(CAPTCHA_SESSION_KEY, None)
        first = next(iter(errors.values()))[0]
        return fail(first, errors=errors)

    user = authenticate(request, username=username, password=password)
    if user is None:
        request.session.pop(CAPTCHA_SESSION_KEY, None)
        return fail("用户名或密码错误。", errors={"password": ["用户名或密码错误。"]})
    if not user.is_active:
        return fail("账号已被停用，请联系管理员。")

    login(request, user)
    request.session.pop(CAPTCHA_SESSION_KEY, None)
    log_operation(user, "登录系统", username, "登录成功", request)
    target = next_url if next_url.startswith("/") else _landing_url(user)
    return ok({"redirect": target})


def logout_view(request):
    if request.user.is_authenticated:
        log_operation(request.user, "退出登录", request.user.username, "", request)
    logout(request)
    return redirect(reverse("parking:login"))


def _landing_url(user):
    from parking.permissions import is_admin

    return reverse("parking:dashboard") if is_admin(user) else reverse("parking:gate_entry")
