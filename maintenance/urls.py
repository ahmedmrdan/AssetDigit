from django.urls import path
from . import views
from . import views_pmplan as pmv
from . import views_kpi as kv
from . import views_mobile as mv
from . import views_inventory as iv
from . import views_qr as vq
from . import views_cost as cv
from . import views_utilities as uv
from django.views.generic import RedirectView

urlpatterns = [
    # Dashboard
    path('', views.dashboard, name='dashboard'),

    # Assets
    path('assets/', views.asset_list, name='asset_list'),
    path('assets/add/', views.asset_create, name='asset_create'),
    path('assets/<int:pk>/', views.asset_detail, name='asset_detail'),
    path('assets/<int:pk>/edit/', views.asset_edit, name='asset_edit'),
    path('assets/<int:pk>/delete/', views.asset_delete, name='asset_delete'),

    # Work Orders
    path('workorders/', views.wo_list, name='wo_list'),
    path('workorders/add/', views.wo_create, name='wo_create'),
    path('workorders/<int:pk>/', views.wo_detail, name='wo_detail'),
    path('workorders/<int:wo_pk>/safety-permit/new/', views.safety_permit_create, name='safety_permit_create_for_wo'),
    path('workorders/<int:pk>/edit/', views.wo_edit, name='wo_edit'),
    path('workorders/<int:pk>/delete/', views.wo_delete, name='wo_delete'),
    path('workorders/<int:pk>/status/', views.wo_update_status, name='wo_update_status'),

    # PM Schedule
    # Monthly Preventive Maintenance Plan (form EG-FR-36)
    path('costs/', cv.cost_report, name='cost_report'),
    path('costs/print/', cv.cost_print, name='cost_print'),
    path('costs/export/', cv.cost_export, name='cost_export'),
    path('costs/entry/', cv.cost_entry, name='cost_entry'),
    path('costs/machines/', cv.cost_setup, name='cost_setup'),
    path('costs/machine/<int:pk>/', cv.cost_machine, name='cost_machine'),
    path('costs/compare/', cv.cost_compare, name='cost_compare'),
    path('assets/qr/', vq.qr_select, name='qr_select'),
    path('assets/qr/print/', vq.qr_print, name='qr_print'),
    path('inventory/', iv.inv_dashboard, name='inv_dashboard'),
    path('inventory/items/', iv.inv_items, name='inv_items'),
    path('inventory/items/add/', iv.inv_item_add, name='inv_item_add'),
    path('inventory/items/export/', iv.inv_export_items, name='inv_export_items'),
    path('inventory/items/<int:pk>/', iv.inv_item_detail, name='inv_item_detail'),
    path('inventory/items/<int:pk>/edit/', iv.inv_item_edit, name='inv_item_edit'),
    path('inventory/items/<int:pk>/toggle/', iv.inv_item_toggle, name='inv_item_toggle'),
    path('inventory/items/<int:pk>/delete/', iv.inv_item_delete, name='inv_item_delete'),
    path('inventory/items/<int:pk>/adjust/', iv.inv_adjust, name='inv_adjust'),
    path('inventory/api/items/', iv.inv_api_items, name='inv_api_items'),
    path('inventory/issue/', iv.inv_issue, name='inv_issue'),
    path('inventory/receive/', iv.inv_receive, name='inv_receive'),
    path('inventory/movements/', iv.inv_movements, name='inv_movements'),
    path('inventory/movements/export/', iv.inv_export_movements, name='inv_export_movements'),
    path('inventory/movements/<int:pk>/return/', iv.inv_return, name='inv_return'),
    path('inventory/low/', iv.inv_low, name='inv_low'),
    path('inventory/valuation/', iv.inv_valuation_print, name='inv_valuation_print'),
    path('inventory/requests/', iv.inv_requests, name='inv_requests'),
    path('inventory/requests/new/', iv.inv_request_new, name='inv_request_new'),
    path('inventory/requests/<int:pk>/', iv.inv_request_detail, name='inv_request_detail'),
    path('inventory/requests/<int:pk>/print/', iv.inv_request_print, name='inv_request_print'),
    path('inventory/requests/<int:pk>/receive/', iv.inv_request_receive, name='inv_request_receive'),
    path('inventory/requests/<int:pk>/<str:action>/', iv.inv_request_action, name='inv_request_action'),
    path('inventory/import/', iv.inv_import, name='inv_import'),
    path('inventory/import/confirm/', iv.inv_import_confirm, name='inv_import_confirm'),
    path('inventory/import/template/', iv.inv_import_template, name='inv_import_template'),
    path('m/', mv.m_home, name='m_home'),
    path('m/new/', mv.m_new, name='m_new'),
    path('m/offline/', mv.m_offline, name='m_offline'),
    path('m/requests/<int:pk>/', mv.m_detail, name='m_detail'),
    path('m/inbox/', mv.m_inbox, name='m_inbox'),
    path('m/inbox/<int:pk>/', mv.m_inbox_detail, name='m_inbox_detail'),
    path('m/inbox/<int:pk>/convert/', mv.m_convert, name='m_convert'),
    path('m/pm/', mv.m_pm, name='m_pm'),
    path('m/permits/', mv.m_permits, name='m_permits'),
    path('m/permits/new/', mv.m_permit_new, name='m_permit_new'),
    path('m/permits/<int:pk>/', mv.m_permit_detail, name='m_permit_detail'),
    path('m/notifications/', mv.m_notifications, name='m_notifications'),
    path('m/notifications/<int:pk>/', mv.m_notification_open, name='m_notification_open'),
    path('m/push/subscribe/', mv.m_push_subscribe, name='m_push_subscribe'),
    path('m/push/test/', mv.m_push_test, name='m_push_test'),
    path('m/push/status/', mv.m_push_status, name='m_push_status'),
    path('m/push/unsubscribe/', mv.m_push_unsubscribe, name='m_push_unsubscribe'),
    path('kpi/', kv.kpi_dashboard, name='kpi_dashboard'),
    path('kpi/entries/', kv.kpi_entries, name='kpi_entries'),
    path('kpi/targets/', kv.kpi_targets, name='kpi_targets'),
    path('kpi/import/', kv.kpi_import, name='kpi_import'),
    path('kpi/machines/setup/', kv.kpi_machine_setup, name='kpi_machine_setup'),
    path('kpi/print/', kv.kpi_print, name='kpi_print'),
    path('kpi/<int:year>/<int:month>/hours/', kv.kpi_hours, name='kpi_hours'),
    path('kpi/export/', kv.kpi_export, name='kpi_export'),
    path('kpi/<int:year>/<int:month>/', kv.kpi_month_edit, name='kpi_month_edit'),
    path('kpi/<int:year>/<int:month>/machines/', kv.kpi_machines, name='kpi_machines'),
    path('kpi/<int:year>/<int:month>/approve/', kv.kpi_month_approve, name='kpi_month_approve'),
    path('kpi/<int:year>/<int:month>/reopen/', kv.kpi_month_reopen, name='kpi_month_reopen'),
    path('kpi/action/<int:objective_id>/<int:year>/<int:month>/', kv.kpi_action_add, name='kpi_action_add'),
    path('kpi/action/<int:pk>/status/', kv.kpi_action_status, name='kpi_action_status'),
    path('pm-plan/', pmv.monthplan_list, name='monthplan_list'),
    path('pm-plan/upload/', pmv.monthplan_upload, name='monthplan_upload'),
    path('pm-plan/template/', pmv.monthplan_template, name='monthplan_template'),
    path('pm-plan/day/<int:pk>/', pmv.monthplan_day, name='monthplan_day'),
    path('pm-plan/<int:pk>/', pmv.monthplan_detail, name='monthplan_detail'),
    path('pm-plan/<int:pk>/edit/', pmv.monthplan_edit, name='monthplan_edit'),
    path('pm-plan/<int:pk>/export/', pmv.monthplan_export, name='monthplan_export'),
    path('pm-plan/<int:pk>/delete/', pmv.monthplan_delete, name='monthplan_delete'),

    path('pm/', views.pm_list, name='pm_list'),
    path('pm/add/', views.pm_create, name='pm_create'),
    path('pm/<int:pk>/edit/', views.pm_edit, name='pm_edit'),
    path('pm/<int:pk>/complete/', views.pm_complete, name='pm_complete'),
    path('pm/<int:pk>/delete/', views.pm_delete, name='pm_delete'),

    # Work Requests
    path('workrequests/', views.wr_list, name='wr_list'),
    path('workrequests/add/', views.wr_create, name='wr_create'),
    path('workrequests/<int:pk>/', views.wr_detail, name='wr_detail'),
    path('workrequests/<int:pk>/edit/', views.wr_edit, name='wr_edit'),
    path('workrequests/<int:pk>/delete/', views.wr_delete, name='wr_delete'),
    path('workrequests/<int:pk>/status/', views.wr_update_status, name='wr_update_status'),
    path('workrequests/<int:pk>/convert/', views.wr_convert, name='wr_convert'),

    # Reports
    path('reports/', views.reports, name='reports'),

    # Notifications
    path('notifications/', views.notification_list, name='notification_list'),
    path('notifications/read-all/', views.notification_mark_all_read, name='notification_mark_all_read'),
    path('notifications/<int:pk>/read/', views.notification_mark_read, name='notification_mark_read'),
    path('notifications/<int:pk>/delete/', views.notification_delete, name='notification_delete'),
    path('notifications/api/count/', views.notification_count_api, name='notification_count_api'),

    # ISO Dashboard
    path('iso/', views.iso_dashboard, name='iso_dashboard'),

    # Calibration Management
    path('iso/calibration/', views.instrument_list, name='instrument_list'),
    path('iso/calibration/add/', views.instrument_create, name='instrument_create'),
    path('iso/calibration/<int:pk>/', views.instrument_detail, name='instrument_detail'),
    path('iso/calibration/<int:pk>/edit/', views.instrument_edit, name='instrument_edit'),
    path('iso/calibration/<int:pk>/delete/', views.instrument_delete, name='instrument_delete'),
    path('iso/calibration/<int:instrument_pk>/record/', views.calibration_add, name='calibration_add'),

    # NCR & Corrective Actions
    path('iso/ncr/', views.ncr_list, name='ncr_list'),
    path('iso/ncr/add/', views.ncr_create, name='ncr_create'),
    path('iso/ncr/<int:pk>/', views.ncr_detail, name='ncr_detail'),
    path('iso/ncr/<int:pk>/edit/', views.ncr_edit, name='ncr_edit'),
    path('iso/ncr/<int:pk>/delete/', views.ncr_delete, name='ncr_delete'),

    # ISO Documents
    path('iso/documents/', views.iso_doc_list, name='iso_doc_list'),
    path('iso/documents/add/', views.iso_doc_create, name='iso_doc_create'),
    path('iso/documents/<int:pk>/edit/', views.iso_doc_edit, name='iso_doc_edit'),
    path('iso/documents/<int:pk>/delete/', views.iso_doc_delete, name='iso_doc_delete'),

    # Internal Audits
    path('iso/audits/', views.audit_list, name='audit_list'),
    path('iso/audits/add/', views.audit_create, name='audit_create'),
    path('iso/audits/<int:pk>/', views.audit_detail, name='audit_detail'),
    path('iso/audits/<int:pk>/edit/', views.audit_edit, name='audit_edit'),
    path('iso/audits/<int:pk>/delete/', views.audit_delete, name='audit_delete'),

    # Environmental Aspects
    path('iso/environment/', views.env_list, name='env_list'),
    path('iso/environment/add/', views.env_create, name='env_create'),
    path('iso/environment/<int:pk>/edit/', views.env_edit, name='env_edit'),
    path('iso/environment/<int:pk>/delete/', views.env_delete, name='env_delete'),

    # Predictive Maintenance
    path('predictive/', views.predictive_list, name='predictive_list'),
    path('predictive/add/', views.predictive_create, name='predictive_create'),
    path('predictive/<int:pk>/delete/', views.predictive_delete, name='predictive_delete'),

    # Proactive Maintenance
    path('proactive/', views.proactive_list, name='proactive_list'),
    path('proactive/add/', views.proactive_create, name='proactive_create'),
    path('proactive/<int:pk>/edit/', views.proactive_edit, name='proactive_edit'),
    path('proactive/<int:pk>/delete/', views.proactive_delete, name='proactive_delete'),

    # Breakdown Analysis
    path('bda/', views.bda_list, name='bda_list'),
    path('bda/add/', views.bda_create, name='bda_create'),
    path('bda/<int:pk>/', views.bda_detail, name='bda_detail'),
    path('bda/<int:pk>/print/', views.bda_print, name='bda_print'),
    path('bda/<int:pk>/edit/', views.bda_edit, name='bda_edit'),
    path('bda/<int:pk>/delete/', views.bda_delete, name='bda_delete'),

    # Utilities (formerly Facilities Management)
    path('utilities/', uv.util_dashboard, name='util_dashboard'),
    path('facilities/', RedirectView.as_view(pattern_name='util_dashboard', permanent=True), name='facility_list'),
    path('utilities/stations/add/', views.facility_create, name='facility_create'),
    path('utilities/stations/<int:pk>/', uv.util_station, name='util_station'),
    path('utilities/stations/<int:pk>/edit/', views.facility_edit, name='facility_edit'),
    path('utilities/stations/<int:pk>/delete/', views.facility_delete, name='facility_delete'),
    path('utilities/stations/<int:pk>/components/add/', uv.util_component_add, name='util_component_add'),
    path('utilities/stations/<int:pk>/components/bulk/', uv.util_bulk_add, name='util_bulk_add'),
    path('utilities/stations/<int:pk>/round/', uv.util_round_entry, name='util_round_entry'),
    path('utilities/stations/<int:pk>/sheet/', uv.util_sheet_blank, name='util_sheet_blank'),
    path('utilities/components/<int:pk>/edit/', uv.util_component_edit, name='util_component_edit'),
    path('utilities/components/<int:pk>/delete/', uv.util_component_delete, name='util_component_delete'),
    path('utilities/rounds/', uv.util_rounds, name='util_rounds'),
    path('utilities/rounds/<int:pk>/', uv.util_round_detail, name='util_round_detail'),
    path('utilities/rounds/<int:pk>/print/', uv.util_round_print, name='util_round_print'),
    path('utilities/rounds/<int:pk>/review/', uv.util_round_review, name='util_round_review'),
    path('utilities/rounds/<int:pk>/reopen/', uv.util_round_reopen, name='util_round_reopen'),
    path('utilities/trends/', uv.util_trend, name='util_trend'),
    path('utilities/catalogue/', uv.util_catalogue, name='util_catalogue'),
    path('utilities/catalogue/add/', uv.util_catalogue_edit, name='util_catalogue_add'),
    path('utilities/catalogue/reset/', uv.util_catalogue_reset, name='util_catalogue_reset'),
    path('utilities/catalogue/<int:pk>/', uv.util_catalogue_edit, name='util_catalogue_edit'),
    path('utilities/service-requests/', views.service_request_list, name='service_request_list'),
    path('utilities/service-requests/add/', views.service_request_create, name='service_request_create'),
    path('utilities/service-requests/<int:pk>/edit/', views.service_request_edit, name='service_request_edit'),
    path('utilities/service-requests/<int:pk>/delete/', views.service_request_delete, name='service_request_delete'),

    # Safety Permits (Permit to Work)
    path('safety/', views.safety_permit_list, name='safety_permit_list'),
    path('safety/add/', views.safety_permit_create, name='safety_permit_create'),
    path('safety/<int:pk>/', views.safety_permit_detail, name='safety_permit_detail'),
    path('safety/<int:pk>/edit/', views.safety_permit_edit, name='safety_permit_edit'),
    path('safety/<int:pk>/approve/', views.safety_permit_approve, name='safety_permit_approve'),
    path('safety/<int:pk>/activate/', views.safety_permit_activate, name='safety_permit_activate'),
    path('safety/<int:pk>/close/', views.safety_permit_close, name='safety_permit_close'),
    path('safety/<int:pk>/delete/', views.safety_permit_delete, name='safety_permit_delete'),

    # Backup & Restore (Admin Only)
    path('backup/', views.backup_page, name='backup_page'),
    path('backup/download/', views.backup_download, name='backup_download'),
    path('backup/export-json/', views.backup_export_json, name='backup_export_json'),
    path('backup/export-excel/', views.backup_export_excel, name='backup_export_excel'),

    # Company Settings (Admin Only)
    path('settings/', views.company_settings_view, name='company_settings'),

    # User Management (Admin Only)
    path('users/', views.user_list, name='user_list'),
    path('users/add/', views.user_create, name='user_create'),
    path('users/<int:pk>/edit/', views.user_edit, name='user_edit'),
    path('users/<int:pk>/delete/', views.user_delete, name='user_delete'),
    path('users/<int:pk>/toggle/', views.user_toggle_active, name='user_toggle_active'),
    path('users/<int:pk>/apply-role/', views.user_apply_role, name='user_apply_role'),
]
