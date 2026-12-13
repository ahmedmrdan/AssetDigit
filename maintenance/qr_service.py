"""Machine QR stickers: tokens, links, SVG codes and the public (no-login) problem report."""
import secrets
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from .models import Asset, WorkRequest
from . import notifications as notif

PUBLIC_ALARMS = [a for a, _ in WorkRequest.ALARM_TYPE_CHOICES if a != 'Production Stop']
BREAKDOWNS = ['Full Breakdown', 'Partial Breakdown', 'Performance Loss']
PRIORITIES = ['Critical', 'High', 'Medium', 'Low']
PER_IP_WINDOW, PER_IP_MAX = 600, 5            # 5 reports per 10 minutes from one address
PER_ASSET_WINDOW, PER_ASSET_MAX = 3600, 15    # 15 per hour for one machine


def ensure_token(asset):
    if not asset.qr_token:
        for _ in range(10):
            t = secrets.token_urlsafe(6)[:8]
            if not Asset.objects.filter(qr_token=t).exists():
                asset.qr_token = t
                asset.save(update_fields=['qr_token'])
                break
    return asset.qr_token


def ensure_tokens(assets):
    for a in assets:
        if not a.qr_token:
            ensure_token(a)
    return assets


def site_base(request):
    """https://host without a trailing slash.  Behind Render's proxy Django sees http, so force https off-localhost."""
    env = getattr(settings, 'SITE_URL', '') or ''
    if env:
        return env.rstrip('/')
    host = request.get_host()
    local = host.startswith(('localhost', '127.', '0.0.0.0', '192.168.', '10.'))
    return f"{'http' if local else 'https'}://{host}"


def asset_url(request, asset):
    return f'{site_base(request)}/q/{ensure_token(asset)}/'


def qr_svg(url):
    import segno
    return segno.make(url, error='m', micro=False).svg_inline(scale=1, border=0, dark='#000', light='#fff',
                                                              omitsize=True)


def client_ip(request):
    fwd = request.META.get('HTTP_X_FORWARDED_FOR', '')
    return (fwd.split(',')[0].strip() if fwd else request.META.get('REMOTE_ADDR', '')) or '?'


def _hit(key, window, limit):
    n = cache.get(key, 0)
    if n >= limit:
        return False
    cache.set(key, n + 1, window)
    return True


def create_public_request(asset, data, ip):
    """Report from a QR sticker without an account.  Returns (wr, errors)."""
    if (data.get('website') or '').strip():                       # honeypot: only bots fill it
        return None, {'form': 'Rejected.'}
    errors = {}
    name = (data.get('name') or '').strip()[:100]
    if len(name) < 2:
        errors['name'] = 'Write your name.'
    alarm = data.get('alarm_type', '')
    if alarm not in PUBLIC_ALARMS:
        errors['alarm_type'] = 'Choose the type of problem.'
    btype = data.get('breakdown_type') or 'Full Breakdown'
    if btype not in BREAKDOWNS:
        errors['breakdown_type'] = 'Choose how the machine is affected.'
    prio = data.get('priority') or 'Medium'
    if prio not in PRIORITIES:
        errors['priority'] = 'Choose the urgency.'
    desc = (data.get('description') or '').strip()
    if len(desc) < 5:
        errors['description'] = 'Describe the problem (at least a few words).'
    if errors:
        return None, errors
    dup = f'qr-dup:{asset.pk}:{hash((ip, desc))}'
    old = cache.get(dup)
    if old:                                                      # double tap / refresh -> same request
        wr = WorkRequest.objects.filter(pk=old).first()
        if wr:
            return wr, {}
    if not _hit(f'qr-ip:{ip}', PER_IP_WINDOW, PER_IP_MAX) or not _hit(f'qr-asset:{asset.pk}', PER_ASSET_WINDOW, PER_ASSET_MAX):
        return None, {'form': 'Too many reports in a short time. Please wait a few minutes or call maintenance.'}
    wr = WorkRequest(
        title=f'{alarm} - {asset.name}'[:200], asset=asset, location=asset.location, alarm_type=alarm,
        breakdown_type=btype, priority=prio, description=desc, reported_by=name,
        reporter_phone=(data.get('phone') or '').strip()[:30], reporter_department='QR sticker (no login)',
        breakdown_time=timezone.now(), created_by=None)
    wr.save()                                                    # machine status is left for maintenance to confirm
    cache.set(dup, wr.pk, 120)
    notif.notify_wr_created(wr, created_by=None)
    return wr, {}
