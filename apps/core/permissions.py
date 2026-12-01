from functools import wraps
from django.core.exceptions import PermissionDenied
from django.contrib.auth.views import redirect_to_login


def get_user_role(user):
    if not user or not user.is_authenticated:
        return None
    profile = getattr(user, 'profile', None)
    if profile and profile.role and profile.role.is_active:
        return profile.role
    return None


def can_view_patients(user):
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    role = get_user_role(user)
    if role:
        return bool(role.cap_view_patients)
    return user.has_perm('patients.view_patient') or user.is_staff


def can_enter_clinical(user):
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    role = get_user_role(user)
    if role:
        return bool(role.cap_enter_clinical)
    return user.has_perm('diagnosis.add_patientdiagnosis') or user.has_perm('diagnosis.change_patientdiagnosis')


def can_manage_terminology(user):
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    role = get_user_role(user)
    if role:
        return bool(role.cap_manage_terminology or role.cap_manage_roles)
    return user.is_staff or user.has_perm('terminology.change_icd11entity')


def can_export_research(user):
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    role = get_user_role(user)
    if role:
        return bool(role.cap_export_data)
    return user.has_perm('diagnosis.export_diagnosis_data')


def can_export_identifiable(user):
    return can_export_research(user) and can_view_patients(user)


def can_override_pathchart(user):
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    role = get_user_role(user)
    if role:
        return bool(role.cap_override_pathchart)
    return user.has_perm('diagnosis.override_pathchart_validation')


def can_review_coding_discrepancies(user):
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    role = get_user_role(user)
    if role:
        return bool(role.cap_review_coding_discrepancies or role.cap_manage_terminology)
    return user.has_perm('diagnosis.review_coding_discrepancies') or user.is_staff


def capability_required(check_fn):
    """Decorator enforcing login + server-side capability check."""
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if not check_fn(request.user):
                raise PermissionDenied("You do not have permission to perform this action.")
            return view_func(request, *args, **kwargs)
        return _wrapped
    return decorator
