from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone


class Role(models.Model):
    """Granular RBAC Role matching Oncology HMS sbtblRole convention."""
    role_id = models.IntegerField(primary_key=True)
    role_name = models.CharField(max_length=100, unique=True)
    role_description = models.CharField(max_length=255, blank=True, default='')
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    cap_login = models.BooleanField(default=True)
    cap_view_patients = models.BooleanField(default=True)
    cap_register_patient = models.BooleanField(default=False)
    cap_edit_demographics = models.BooleanField(default=False)
    cap_enter_clinical = models.BooleanField(default=False)
    cap_manage_terminology = models.BooleanField(default=False)
    cap_approve = models.BooleanField(default=False)
    cap_manage_users = models.BooleanField(default=False)
    cap_manage_roles = models.BooleanField(default=False)
    cap_view_reports = models.BooleanField(default=True)
    cap_export_data = models.BooleanField(default=False)
    cap_override_pathchart = models.BooleanField(default=False)
    cap_review_coding_discrepancies = models.BooleanField(default=False)

    class Meta:
        db_table = 'sbtblRole'
        ordering = ['display_order', 'role_name']

    def __str__(self):
        return self.role_name


class UserProfile(models.Model):
    """Extends auth.User with HMS Role & Clinical Department."""
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    role = models.ForeignKey(Role, on_delete=models.SET_NULL, null=True, blank=True, related_name='users')
    department = models.CharField(max_length=150, blank=True, default='')

    class Meta:
        db_table = 'tblUsers'

    def __str__(self):
        return f"{self.user.username} ({self.role.role_name if self.role else 'No Role'})"


class Department(models.Model):
    """Clinical Departments within the Oncology Hospital."""
    department_id = models.AutoField(primary_key=True)
    name = models.CharField(max_length=150, unique=True)
    code = models.CharField(max_length=32, blank=True, default='')
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'tblDepartment'
        ordering = ['display_order', 'name']

    def __str__(self):
        return self.name


class Consultant(models.Model):
    """Clinicians / Consultants."""
    consultant_id = models.AutoField(primary_key=True)
    consultant_name = models.CharField(max_length=150)
    department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, blank=True)
    display_order = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'tblConsultant'
        ordering = ['display_order', 'consultant_name']

    def __str__(self):
        return self.consultant_name


class AuditLog(models.Model):
    """System-wide HMS Audit Log."""
    log_id = models.BigAutoField(primary_key=True)
    log_datetime = models.DateTimeField(default=timezone.now, db_index=True)
    username = models.CharField(max_length=100)
    full_name = models.CharField(max_length=150, blank=True, default='')
    action = models.CharField(max_length=50)
    table_affected = models.CharField(max_length=100, blank=True, default='')
    record_ref = models.CharField(max_length=100, blank=True, default='')
    notes = models.TextField(blank=True, default='')

    class Meta:
        db_table = 'tblAuditLog'
        ordering = ['-log_datetime']

    def __str__(self):
        return f"[{self.log_datetime:%Y-%m-%d %H:%M}] {self.action} on {self.table_affected} by {self.username}"
