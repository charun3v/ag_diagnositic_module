from django.urls import path
from patients import views

urlpatterns = [
    path('', views.patient_list_view, name='patient_list'),
    path('register/', views.patient_create_view, name='patient_create'),
    path('<str:mr_no>/', views.patient_detail_view, name='patient_detail'),
]
