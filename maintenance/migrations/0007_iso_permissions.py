from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('maintenance', '0006_workorder_completed_at'),
    ]

    operations = [
        migrations.AddField(model_name='userprofile', name='can_access_iso',
            field=models.BooleanField(default=False, verbose_name='Can Access ISO Dashboard')),
        migrations.AddField(model_name='userprofile', name='can_access_calibration',
            field=models.BooleanField(default=False, verbose_name='Can Access Calibration')),
        migrations.AddField(model_name='userprofile', name='can_access_ncr',
            field=models.BooleanField(default=False, verbose_name='Can Access NCR / Corrective Actions')),
        migrations.AddField(model_name='userprofile', name='can_access_iso_docs',
            field=models.BooleanField(default=False, verbose_name='Can Access ISO Documents')),
        migrations.AddField(model_name='userprofile', name='can_access_audits',
            field=models.BooleanField(default=False, verbose_name='Can Access Internal Audits')),
        migrations.AddField(model_name='userprofile', name='can_access_environmental',
            field=models.BooleanField(default=False, verbose_name='Can Access Environmental Aspects')),
        migrations.AddField(model_name='userprofile', name='can_access_predictive',
            field=models.BooleanField(default=False, verbose_name='Can Access Predictive Maintenance')),
        migrations.AddField(model_name='userprofile', name='can_access_proactive',
            field=models.BooleanField(default=False, verbose_name='Can Access Proactive Maintenance')),
        migrations.AddField(model_name='userprofile', name='can_access_bda',
            field=models.BooleanField(default=False, verbose_name='Can Access Breakdown Analysis')),
        migrations.AddField(model_name='userprofile', name='can_access_facilities',
            field=models.BooleanField(default=False, verbose_name='Can Access Facilities Management')),
    ]
