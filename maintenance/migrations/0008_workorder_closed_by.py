from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('maintenance', '0007_iso_permissions'),
    ]

    operations = [
        migrations.AddField(
            model_name='workorder',
            name='closed_by',
            field=models.CharField(max_length=150, blank=True,
                                   verbose_name='Closed / Completed By'),
        ),
    ]
