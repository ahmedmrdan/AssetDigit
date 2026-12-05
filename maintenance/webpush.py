"""Web Push delivery.  Never raises: a failed push must not break the action that caused it."""
import json
import logging
import threading

from django.conf import settings

log = logging.getLogger(__name__)


def configured():
    return bool(settings.VAPID_PUBLIC_KEY and settings.VAPID_PRIVATE_KEY)


def _deliver(sub_rows, payload):
    try:
        from pywebpush import webpush, WebPushException
    except Exception:                                     # library missing -> silently skip
        return
    from .models import PushSubscription
    for pk, endpoint, p256dh, auth in sub_rows:
        try:
            webpush(subscription_info={'endpoint': endpoint, 'keys': {'p256dh': p256dh, 'auth': auth}},
                    data=payload, vapid_private_key=settings.VAPID_PRIVATE_KEY,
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
