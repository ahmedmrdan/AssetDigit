from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [('maintenance', '0015_inventory')]

    operations = [
        migrations.AddField(model_name='asset', name='qr_token', field=models.CharField(blank=True, editable=False, help_text='Random code printed in the machine QR sticker', max_length=16, null=True, unique=True)),
    ]
