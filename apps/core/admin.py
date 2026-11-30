from django.contrib import admin
from core.models import Role, UserProfile, Department, Consultant, AuditLog

admin.site.register(Role)
admin.site.register(UserProfile)
admin.site.register(Department)
admin.site.register(Consultant)
admin.site.register(AuditLog)
