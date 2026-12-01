from django.db import migrations


def verify_existing_pathchart_releases(apps, schema_editor):
    TerminologyRelease = apps.get_model('terminology', 'TerminologyRelease')
    # Only verify releases matching the official Sept 11, 2026 SEER SMVL release notes
    for ver in ('CPC2024C', 'CPC2025C', 'CPC2026B', 'CPC2027'):
        TerminologyRelease.objects.filter(
            classification_system='PathCHART',
            release_version=ver,
            validation_status='validated',
        ).update(
            clinical_interpretation_verified=True,
            target_icdo_edition='3',
            status_interpretation_version='CPC-SMVL-v1.1-SEER-Sept2026',
            is_default=True,
        )


def reverse_verify(apps, schema_editor):
    TerminologyRelease = apps.get_model('terminology', 'TerminologyRelease')
    TerminologyRelease.objects.filter(classification_system='PathCHART').update(
        clinical_interpretation_verified=False,
    )


class Migration(migrations.Migration):

    dependencies = [
        ('terminology', '0005_missinghistologyreconciliation_and_more'),
    ]

    operations = [
        migrations.RunPython(verify_existing_pathchart_releases, reverse_verify),
    ]
