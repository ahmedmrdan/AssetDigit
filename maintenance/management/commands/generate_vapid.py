import base64

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = 'Create the VAPID key pair used for mobile push notifications.'

    def handle(self, *a, **k):
        from cryptography.hazmat.primitives import serialization
        from py_vapid import Vapid01
        v = Vapid01(); v.generate_keys()
        raw = v.public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        pub = base64.urlsafe_b64encode(raw).decode().rstrip('=')
        pem = v.private_pem().decode().strip().replace('\n', '\\n')
        self.stdout.write('Add these two environment variables on Render (keep the private one secret):\n')
        self.stdout.write(f'VAPID_PUBLIC_KEY={pub}')
        self.stdout.write(f'VAPID_PRIVATE_KEY={pem}')
