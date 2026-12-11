"""模板全局上下文。"""
from django.conf import settings

from parking.permissions import is_admin, role_label


def global_context(request):
    context = {
        "SYSTEM_NAME": settings.SYSTEM_NAME,
        "PLATE_CONFIDENCE_THRESHOLD": settings.PLATE_CONFIDENCE_THRESHOLD,
        "ROLE_ADMIN": settings.ROLE_ADMIN,
    }
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        from parking.models import Anomaly

        context.update(
            {
                "current_role": role_label(user),
                "is_admin": is_admin(user),
                "pending_anomaly_count": Anomaly.objects.filter(status="pending").count(),
            }
        )
    return context
