"""Web Push delivery.  Never raises: a failed push must not break the action that caused it."""
import json
import logging
import threading

from django.conf import settings

log = logging.getLogger(__name__)


def configured():
    return bool(settings.VAPID_PUBLIC_KEY and settings.VAPID_PRIVATE_KEY)


def vapid_key():
    """The private key in the form pywebpush needs. Accepts PEM text (what generate_vapid prints, with real or
    literal \\n line breaks) or the bare base64 key."""
    from py_vapid import Vapid
    raw = (settings.VAPID_PRIVATE_KEY or '').strip().strip('"').strip("'").replace('\\n', '\n')
    if 'BEGIN' in raw:
        return Vapid.from_pem(raw.encode())
    return Vapid.from_string(raw)


def _deliver(sub_rows, payload):
    try:
        from pywebpush import webpush, WebPushException
    except Exception:                                     # library missing -> silently skip
        return
    from .models import PushSubscription
    try:
        key = vapid_key()
    except Exception as e:
        log.warning('push: private key unreadable: %s', e)
        return
    for pk, endpoint, p256dh, auth in sub_rows:
        try:
            webpush(subscription_info={'endpoint': endpoint, 'keys': {'p256dh': p256dh, 'auth': auth}},
                    data=payload, vapid_private_key=key,
                    vapid_claims={'sub': settings.VAPID_CLAIM_EMAIL}, ttl=86400)
        except WebPushException as e:
            code = getattr(getattr(e, 'response', None), 'status_code', None)
            if code in (404, 410):                        # phone uninstalled / revoked permission
                PushSubscription.objects.filter(pk=pk).delete()
            else:
                log.warning('push failed: %s', e)
        except Exception as e:
            log.warning('push error: %s', e)


def push_to_user(user, title, body, url='/m/', tag='', urgent=False):
    if not configured():
        return 0
    rows = list(user.push_subscriptions.values_list('pk', 'endpoint', 'p256dh', 'auth'))
    if not rows:
        return 0
    payload = json.dumps({'title': title[:100], 'body': body[:180], 'url': url, 'tag': tag, 'urgent': urgent})
    if getattr(settings, 'PUSH_SYNC', False):             # tests
        _deliver(rows, payload)
    else:
        threading.Thread(target=_deliver, args=(rows, payload), daemon=True).start()
    return len(rows)


def test_user(user):
    """Send one test push right now and report what happened for each registered phone (for the Test button)."""
    out = {'configured': configured(), 'devices': []}
    if not out['configured']:
        out['error'] = 'Server push keys (VAPID) are not set.'
        return out
    try:
        from pywebpush import webpush, WebPushException
    except Exception as e:
        out['error'] = f'pywebpush missing: {e}'
        return out
    from .models import PushSubscription
    try:
        key = vapid_key()
    except Exception as e:
        out['error'] = f'The private key on the server cannot be read ({e}). Re-copy VAPID_PRIVATE_KEY.'
        return out
    payload = json.dumps({'title': '🔔 AssetDigit test', 'body': 'Notifications work on this phone.', 'url': '/m/', 'tag': 'test', 'urgent': True})
    for sub in user.push_subscriptions.all():
        dev = {'agent': (sub.user_agent or '')[:60], 'host': sub.endpoint.split('/')[2] if '//' in sub.endpoint else ''}
        try:
            webpush(subscription_info={'endpoint': sub.endpoint, 'keys': {'p256dh': sub.p256dh, 'auth': sub.auth}},
                    data=payload, vapid_private_key=key,
                    vapid_claims={'sub': settings.VAPID_CLAIM_EMAIL}, ttl=300)
            dev['result'] = 'sent'
        except WebPushException as e:
            code = getattr(getattr(e, 'response', None), 'status_code', None)
            dev['result'] = f'rejected ({code})'
            dev['detail'] = str(e)[:200]
            if code in (404, 410):
                sub.delete()
                dev['result'] = 'expired - removed, press Repair'
        except Exception as e:
            dev['result'] = 'error'
            dev['detail'] = str(e)[:200]
        out['devices'].append(dev)
    return out
