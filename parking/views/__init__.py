from .auth_views import captcha_view, login_view, logout_view  # noqa: F401
from .config_views import config_lot_save, config_rule_save, config_view  # noqa: F401
from .dashboard_views import dashboard, dashboard_charts  # noqa: F401
from .gate_views import api_gate_entry, api_gate_exit, gate_entry, gate_exit  # noqa: F401
from .ledger_views import (  # noqa: F401
    anomaly_handle,
    anomaly_list,
    log_list,
    record_day,
    record_detail,
    record_export,
    record_list,
)
from .vehicle_views import (  # noqa: F401
    card_delete,
    card_import,
    card_list,
    card_renew,
    card_save,
    card_template,
    plate_validate,
    vehicle_delete,
    vehicle_detail,
    vehicle_list,
    vehicle_save,
)
