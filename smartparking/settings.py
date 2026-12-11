"""智慧停车管理系统配置文件。"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = "django-insecure-smart-parking-campus-2026-7f3a9c1e5b7d"

DEBUG = True

ALLOWED_HOSTS = ["127.0.0.1", "localhost"]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "parking",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "parking.middleware.LoginRequiredMiddleware",
]

ROOT_URLCONF = "smartparking.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "parking.context_processors.global_context",
            ],
        },
    },
]

WSGI_APPLICATION = "smartparking.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.mysql",
        "NAME": "smart_parking",
        "USER": "root",
        "PASSWORD": "123456",
        "HOST": "127.0.0.1",
        "PORT": "3306",
        "OPTIONS": {
            "charset": "utf8mb4",
            "init_command": "SET sql_mode='STRICT_TRANS_TABLES'",
        },
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
     "OPTIONS": {"min_length": 6}},
]

LANGUAGE_CODE = "zh-hans"
TIME_ZONE = "Asia/Shanghai"
USE_I18N = True
USE_TZ = False

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "/login/"
LOGIN_CAPTCHA_REQUIRED = os.environ.get("SP_LOGIN_CAPTCHA", "1") != "0"
LOGIN_REDIRECT_URL = "/"
SESSION_COOKIE_AGE = 60 * 60 * 8
SESSION_EXPIRE_AT_BROWSER_CLOSE = False

# ------------------ 业务参数（识别阈值、计费等集中配置） ------------------
SYSTEM_NAME = "智慧停车管理系统"

# 车牌识别
PLATE_MODEL_DIR = BASE_DIR / "models"
PLATE_CONFIDENCE_THRESHOLD = 0.75      # 低于该置信度需人工确认
PLATE_REPEAT_SECONDS = 60              # 同车牌幂等窗口（秒）
PLATE_IMAGE_MAX_SIZE = 8 * 1024 * 1024  # 上传图片大小上限 8MB
PLATE_RECOGNIZE_TIMEOUT = 20           # 识别超时（秒）

# 计费默认值（数据库无生效规则时使用）
DEFAULT_BILLING_RULE = {
    "free_minutes": 15,
    "billing_unit_minutes": 15,
    "first_hour_price": "5.00",
    "extra_hour_price": "2.00",
    "daily_cap": "30.00",
}

# 超时未出场判定（小时）
OVERTIME_HOURS = 24

# 系统角色
ROLE_ADMIN = "管理员"
ROLE_CASHIER = "收费员"

LOGIN_WHITE_LIST = [
    "/login/",
    "/captcha/",
    "/static/",
    "/media/",
]

PAGINATION_SIZE = 10

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"parking": {"handlers": ["console"], "level": "INFO"}},
}
