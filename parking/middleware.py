"""登录校验中间件：未登录访问业务页面强制跳转登录页。"""
from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import redirect
from urllib.parse import urlencode


class LoginRequiredMiddleware:
    """全局登录校验。白名单内的路径（登录页、验证码、静态资源）无需登录。"""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path
        if not request.user.is_authenticated and not self._is_white_list(path):
            if self._wants_json(request):
                return JsonResponse(
                    {
                        "status": False,
                        "data": None,
                        "error": "登录状态已失效，请重新登录。",
                        "errors": {},
                        "login_required": True,
                    }
                )
            next_url = request.get_full_path()
            return redirect(f"{settings.LOGIN_URL}?{urlencode({'next': next_url})}")
        return self.get_response(request)

    @staticmethod
    def _is_white_list(path):
        return any(path.startswith(prefix) for prefix in settings.LOGIN_WHITE_LIST)

    @staticmethod
    def _wants_json(request):
        if request.headers.get("x-requested-with") == "XMLHttpRequest":
            return True
        if path := request.path:
            if path.startswith(("/api/", "/gate/api/", "/vehicles/", "/cards/", "/records/")):
                return "application/json" in request.headers.get("accept", "")
        return "application/json" in request.headers.get("accept", "")
