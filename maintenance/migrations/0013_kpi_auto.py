from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("maintenance", "0012_utilities"),
    ]

    operations = [
        migrations.AddField(
            model_name="asset",
            name="kpi_tracked",
            field=models.BooleanField(default=False, help_text="Include this machine in the automatic KPI calculation"),
        ),
        migrations.AddField(
            model_name="asset",
            name="kpi_division",
            field=models.CharField(blank=True, max_length=60, help_text="KPI group, e.g. Extrusion, Insulation"),
        ),
    ]
