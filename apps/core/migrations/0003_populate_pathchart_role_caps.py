from django.db import migrations


def populate_pathchart_role_caps(apps, schema_editor):
    Role = apps.get_model('core', 'Role')
    Role.objects.filter(cap_approve=True).update(
        cap_override_pathchart=True,
        cap_review_coding_discrepancies=True,
    )


def reverse_pathchart_role_caps(apps, schema_editor):
    Role = apps.get_model('core', 'Role')
    Role.objects.update(
        cap_override_pathchart=False,
        cap_review_coding_discrepancies=False,
    )


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0002_role_cap_override_pathchart_and_more'),
    ]

    operations = [
        migrations.RunPython(populate_pathchart_role_caps, reverse_pathchart_role_caps),
    ]
