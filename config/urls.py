from django.contrib import admin
from django.urls import path, include

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('core.urls')),
    path('patients/', include('patients.urls')),
    path('terminology/', include('terminology.urls')),
    path('diagnosis/', include('diagnosis.urls')),
]
