"""
One-time fix: turn on sensible notification defaults for ALL existing users
based on their current role, WITHOUT touching any assets, work orders,
work requests, or any other data.

Run once:
    python manage.py fix_notifications
"""
from django.core.management.base import BaseCommand
from maintenance.models import UserProfile


class Command(BaseCommand):
    help = "Fix missing notification preferences for existing users (safe, one-time)"

    def handle(self, *args, **options):
        profiles = UserProfile.objects.all()
        count = 0
        for profile in profiles:
            profile.apply_role_defaults()
            profile.save()
            count += 1
            self.stdout.write(self.style.SUCCESS(
                f"✅ Updated: {profile.user.username} ({profile.role})"
            ))
        self.stdout.write(self.style.SUCCESS(
            f"\n🎉 Done! Fixed permissions + notifications for {count} user(s)."
        ))
        self.stdout.write("ℹ️  No assets, work orders, or work requests were touched.")
