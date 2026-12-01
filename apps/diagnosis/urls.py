from django.urls import path
from diagnosis import views

urlpatterns = [
    path('patient/<str:mr_no>/add/', views.diagnosis_choose_category_view, name='diagnosis_choose_category'),
    path('patient/<str:mr_no>/new/', views.diagnosis_create_view, name='diagnosis_create'),
    path('<int:diagnosis_id>/', views.diagnosis_detail_view, name='diagnosis_detail'),
    path('<int:diagnosis_id>/edit/', views.diagnosis_edit_view, name='diagnosis_edit'),
    path('<int:diagnosis_id>/history/', views.diagnosis_history_view, name='diagnosis_history'),
    path('<int:diagnosis_id>/status/', views.diagnosis_status_update_view, name='diagnosis_status_update'),
    path('<int:diagnosis_id>/retrospective-coding/', views.diagnosis_retrospective_coding_view, name='diagnosis_retrospective_coding'),
    path('<int:diagnosis_id>/coding-review/', views.diagnosis_coding_review_action_view, name='diagnosis_coding_review_action'),
    path('<int:diagnosis_id>/inactivate/', views.diagnosis_inactivate_view, name='diagnosis_inactivate'),
    path('<int:diagnosis_id>/relationships/add/', views.diagnosis_relationship_create_view, name='diagnosis_relationship_create'),
    path('relationships/<int:rel_id>/deactivate/', views.diagnosis_relationship_deactivate_view, name='diagnosis_relationship_deactivate'),
    path('api/preview/', views.diagnosis_preview_api, name='api_diagnosis_preview'),
    path('coding-review/', views.coding_review_dashboard_view, name='diagnosis_coding_review_dashboard'),
    path('export/research/', views.research_export_view, name='diagnosis_research_export'),
]
