from django.urls import path

from parking import views

app_name = "parking"

urlpatterns = [
    # 认证
    path("", views.dashboard, name="dashboard"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("captcha/", views.captcha_view, name="captcha"),
    # 车辆档案
    path("vehicles/", views.vehicle_list, name="vehicle_list"),
    path("vehicles/save/", views.vehicle_save, name="vehicle_save"),
    path("vehicles/delete/", views.vehicle_delete, name="vehicle_delete"),
    path("vehicles/<int:pk>/", views.vehicle_detail, name="vehicle_detail"),
    path("api/plate/validate/", views.plate_validate, name="plate_validate"),
    # 月卡
    path("cards/", views.card_list, name="card_list"),
    path("cards/save/", views.card_save, name="card_save"),
    path("cards/delete/", views.card_delete, name="card_delete"),
    path("cards/renew/", views.card_renew, name="card_renew"),
    path("cards/import/", views.card_import, name="card_import"),
    path("cards/template/", views.card_template, name="card_template"),
    # 出入口
    path("gate/entry/", views.gate_entry, name="gate_entry"),
    path("gate/exit/", views.gate_exit, name="gate_exit"),
    path("gate/api/entry/", views.api_gate_entry, name="api_gate_entry"),
    path("gate/api/exit/", views.api_gate_exit, name="api_gate_exit"),
    # 台账
    path("records/", views.record_list, name="record_list"),
    path("records/export/", views.record_export, name="record_export"),
    path("records/day/", views.record_day, name="record_day"),
    path("records/<int:pk>/", views.record_detail, name="record_detail"),
    path("anomalies/", views.anomaly_list, name="anomaly_list"),
    path("anomalies/handle/", views.anomaly_handle, name="anomaly_handle"),
    path("logs/", views.log_list, name="log_list"),
    path("config/", views.config_view, name="config"),
    path("config/rule/save/", views.config_rule_save, name="config_rule_save"),
    path("config/lot/save/", views.config_lot_save, name="config_lot_save"),
    path("api/dashboard/charts/", views.dashboard_charts, name="dashboard_charts"),
]
