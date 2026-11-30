from core.permissions import (
    get_user_role,
    can_view_patients,
    can_enter_clinical,
    can_manage_terminology,
    can_export_research,
)


def app_context(request):
    user = getattr(request, 'user', None)
    return {
        'APP_TITLE': 'Oncology HMS — Diagnosis & Histopathology Module',
        'APP_VERSION': 'Phase 1 v1.0',
        'CURRENT_ROLE': get_user_role(user),
        'CAN_VIEW_PATIENTS': can_view_patients(user),
        'CAN_ENTER_CLINICAL': can_enter_clinical(user),
        'CAN_MANAGE_TERMINOLOGY': can_manage_terminology(user),
        'CAN_EXPORT_DATA': can_export_research(user),
    }
