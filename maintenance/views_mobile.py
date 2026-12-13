"""
Operator mobile app (installable web app / PWA).

Operators see ONLY the requests they raised themselves.  Everything here works for any
user who may create work requests, but every list is filtered to the logged-in user.
"""
import json
import uuid

from django.conf import settings
from django.contrib import messages
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import notifications as notif_service
from . import webpush
from .decorators import require_access
from .models import Asset, Notification, PushSubscription, WorkRequest

BREAKDOWN_FOR_MOBILE = ['Full Breakdown', 'Partial Breakdown', 'Performance Loss']
PRIORITIES_FOR_MOBILE = ['Critical', 'High', 'Medium', 'Low']
STEPS = ['New', 'Under Review', 'Approved', 'Converted']


def _mine(user):
    return WorkRequest.objects.filter(created_by=user).select_related('asset', 'converted_to_wo')


def create_request(user, data):
    """Validate and save one request.  Returns (wr, created, errors)."""
    uid = (data.get('client_uid') or '').strip()[:40]
    if uid:
        old = WorkRequest.objects.filter(created_by=user, client_uid=uid).first()
        if old:                                           # retried upload -> same request, not a duplicate
            return old, False, {}
    errors = {}
    asset = Asset.objects.filter(pk=data.get('asset') or 0).first()
    if not asset:
        errors['asset'] = 'Choose the machine.'
    alarm = data.get('alarm_type', '')
    if alarm not in dict(WorkRequest.ALARM_TYPE_CHOICES):
        errors['alarm_type'] = 'Choose the type of problem.'
    btype = data.get('breakdown_type') or 'Full Breakdown'
    if btype not in BREAKDOWN_FOR_MOBILE:
        errors['breakdown_type'] = 'Choose how the machine is affected.'
    prio = data.get('priority') or 'Medium'
    if prio not in PRIORITIES_FOR_MOBILE:
        errors['priority'] = 'Choose the urgency.'
    desc = (data.get('description') or '').strip()
    if len(desc) < 5:
        errors['description'] = 'Describe the problem (at least a few words).'
    if errors:
        return None, False, errors
    when = timezone.now()
    raw = (data.get('occurred_at') or '').strip()          # time the operator pressed the button offline
    if raw:
        try:
            from datetime import datetime
            t = datetime.fromisoformat(raw.replace('Z', '+00:00'))
            if timezone.is_naive(t):
                t = timezone.make_aware(t)
            if t <= timezone.now():
                when = t
        except ValueError:
            pass
    name = user.get_full_name() or user.username
    wr = WorkRequest(
        title=f'{alarm} - {asset.name}'[:200], asset=asset, location=asset.location, alarm_type=alarm,
        breakdown_type=btype, priority=prio, description=desc,
        symptoms=(data.get('symptoms') or '').strip()[:1000],
        reported_by=name, reporter_phone=(data.get('phone') or '').strip()[:30],
        breakdown_time=when, created_by=user, client_uid=uid)
    wr.save()
    if btype == 'Full Breakdown' and asset.status != 'Offline':
        asset.status = 'Offline'
        asset.save(update_fields=['status'])
    notif_service.notify_wr_created(wr, created_by=user)
    return wr, True, {}


def _can_report(user):
    p = getattr(user, 'profile', None)
    return bool(user.is_staff or (p and p.can_create_wr))


def _ctx(request, **extra):
    base = {
        'can_report': _can_report(request.user),
        'unread': request.user.notifications.filter(is_read=False).count(),
        'vapid_key': settings.VAPID_PUBLIC_KEY if webpush.configured() else '',
        'push_devices': request.user.push_subscriptions.count(),
        'now': timezone.localtime(),
    }
    base.update(extra)
    return base


@require_access('can_access_dashboard')
def m_home(request):
    qs = _mine(request.user)
    open_n = qs.exclude(status__in=['Converted', 'Rejected']).count()
    return render(request, 'maintenance/m_home.html', _ctx(
        request, requests=qs[:15], open_n=open_n, total=qs.count()))


@require_access('can_create_wr')
def m_new(request):
    if request.method == 'POST':
        is_json = request.content_type == 'application/json'
        try:
            data = json.loads(request.body or b'{}') if is_json else request.POST
        except ValueError:
            return JsonResponse({'ok': False, 'errors': {'_': 'Bad data'}}, status=400)
        wr, created, errors = create_request(request.user, data)
        if is_json or request.headers.get('x-requested-with') == 'fetch':
            if errors:
                return JsonResponse({'ok': False, 'errors': errors}, status=400)
            return JsonResponse({'ok': True, 'id': wr.pk, 'number': wr.wr_number, 'created': created,
                                 'url': f'/m/requests/{wr.pk}/'})
        if errors:
            for msg in errors.values():
                messages.error(request, msg)
        else:
            messages.success(request, f'Request {wr.wr_number} sent. We will notify you when it moves.')
            return redirect('m_detail', pk=wr.pk)
    pre = Asset.objects.filter(asset_id=request.GET.get('asset', '')).first()
    assets = Asset.objects.exclude(status='Retired').order_by('location', 'name') if \
        'Retired' in dict(Asset.STATUS_CHOICES) else Asset.objects.order_by('location', 'name')
    from .qr_service import ensure_tokens
    ensure_tokens(assets)
    alarms = [a for a, _ in WorkRequest.ALARM_TYPE_CHOICES if a != 'Production Stop']
    return render(request, 'maintenance/m_new.html', _ctx(
        request, assets=assets, pre=pre, alarms=alarms, uid=uuid.uuid4().hex))


@require_access('can_access_dashboard')
def m_detail(request, pk):
    wr = get_object_or_404(_mine(request.user), pk=pk)
    wo = wr.converted_to_wo
    idx = STEPS.index(wr.status) if wr.status in STEPS else -1
    steps = [{'name': s, 'done': i <= idx, 'now': i == idx} for i, s in enumerate(STEPS)] if wr.status != 'Rejected' else None
    return render(request, 'maintenance/m_detail.html', _ctx(request, wr=wr, wo=wo, steps=steps))


@require_access('can_access_dashboard')
def m_notifications(request):
    if request.method == 'POST':
        request.user.notifications.filter(is_read=False).update(is_read=True)
        return redirect('m_notifications')
    items = list(request.user.notifications.select_related('work_request')[:40])
    for n in items:
        n.mobile_url = f'/m/requests/{n.work_request_id}/' if n.work_request_id and n.work_request and \
            n.work_request.created_by_id == request.user.id else ''
    return render(request, 'maintenance/m_notifications.html', _ctx(request, items=items))


@require_access('can_access_dashboard')
def m_notification_open(request, pk):
    n = get_object_or_404(Notification, pk=pk, recipient=request.user)
    n.is_read = True
    n.save(update_fields=['is_read'])
    if n.work_request_id and n.work_request.created_by_id == request.user.id:
        return redirect('m_detail', pk=n.work_request_id)
    return redirect('m_notifications')


@require_POST
@require_access('can_access_dashboard')
def m_push_subscribe(request):
    try:
        d = json.loads(request.body)
        ep, k = d['endpoint'], d['keys']
        p256, auth = k['p256dh'], k['auth']
    except (ValueError, KeyError, TypeError):
        return JsonResponse({'ok': False}, status=400)
    PushSubscription.objects.update_or_create(
        endpoint=ep, defaults={'user': request.user, 'p256dh': p256, 'auth': auth,
                               'user_agent': request.META.get('HTTP_USER_AGENT', '')[:250]})
    return JsonResponse({'ok': True})


@require_POST
@require_access('can_access_dashboard')
def m_push_unsubscribe(request):
    try:
        ep = json.loads(request.body)['endpoint']
    except (ValueError, KeyError, TypeError):
        return JsonResponse({'ok': False}, status=400)
    PushSubscription.objects.filter(user=request.user, endpoint=ep).delete()
    return JsonResponse({'ok': True})


@require_POST
@require_access('can_access_dashboard')
def m_push_test(request):
    from . import webpush
    return JsonResponse(webpush.test_user(request.user))


@require_access('can_access_dashboard')
def m_push_status(request):
    from . import webpush
    return JsonResponse({'configured': webpush.configured(), 'devices': request.user.push_subscriptions.count()})


def m_offline(request):
    return render(request, 'maintenance/m_offline.html')


# ── served from the site root (outside the language prefix) ───────────────
def manifest(request):
    data = {
        'name': 'AssetDigit Operator', 'short_name': 'AssetDigit', 'start_url': '/m/', 'scope': '/',
        'display': 'standalone', 'orientation': 'portrait', 'background_color': '#f1f5f9',
        'theme_color': '#1e3a5f', 'description': 'Report machine problems and follow their status.',
        'icons': [
            {'src': '/static/maintenance/pwa/icon-192.png', 'sizes': '192x192', 'type': 'image/png', 'purpose': 'any maskable'},
            {'src': '/static/maintenance/pwa/icon-512.png', 'sizes': '512x512', 'type': 'image/png', 'purpose': 'any maskable'}],
        'shortcuts': [{'name': 'Report a problem', 'url': '/m/new/'}],
    }
    return HttpResponse(json.dumps(data), content_type='application/manifest+json')


SW = r"""
const V = 'assetdigit-m-v3';
self.addEventListener('install', e => { e.waitUntil(caches.open(V).then(c => c.add('/m/offline/')).then(() => self.skipWaiting())); });
self.addEventListener('activate', e => { e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== V).map(k => caches.delete(k)))).then(() => self.clients.claim())); });
self.addEventListener('fetch', e => {
  const r = e.request; if (r.method !== 'GET') return;
  const u = new URL(r.url); if (u.origin !== location.origin) return;
  if (u.pathname.startsWith('/static/')) {                       // static files: cache first
    e.respondWith(caches.match(r).then(m => m || fetch(r).then(x => { const c = x.clone(); caches.open(V).then(ch => ch.put(r, c)); return x; })));
    return;
  }
  if (r.mode === 'navigate' && /^\/(ar\/)?m\//.test(u.pathname)) {   // app pages: network first, last copy if offline
    e.respondWith(fetch(r).then(x => { if (x.ok) { const c = x.clone(); caches.open(V).then(ch => ch.put(r, c)); } return x; })
      .catch(() => caches.match(r).then(m => m || caches.match('/m/offline/'))));
  }
});
self.addEventListener('push', e => {
  let d = {}; try { d = e.data.json(); } catch (_) {}
  e.waitUntil(self.registration.showNotification(d.title || 'AssetDigit', {
    body: d.body || '', icon: '/static/maintenance/pwa/icon-192.png', badge: '/static/maintenance/pwa/icon-192.png',
    tag: d.tag || undefined, renotify: !!d.urgent, requireInteraction: !!d.urgent,
    data: { url: d.url || '/m/' }, vibrate: d.urgent ? [400, 150, 400, 150, 600] : [120, 60, 120],
    actions: d.urgent ? [{ action: 'open', title: 'Open' }] : [] }));
});
self.addEventListener('notificationclick', e => {
  e.notification.close(); const url = (e.notification.data && e.notification.data.url) || '/m/';
  e.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(cs => {
    for (const c of cs) { if ('focus' in c) { c.navigate(url); return c.focus(); } }
    return self.clients.openWindow(url); }));
});
"""


def service_worker(request):
    resp = HttpResponse(SW, content_type='application/javascript')
    resp['Cache-Control'] = 'no-cache'
    resp['Service-Worker-Allowed'] = '/'
    return resp


# ═══ Maintenance staff screens (same app, extra tiles by permission) ═══════
import datetime as _dt

from django.contrib.auth.models import User
from django.db.models import Q

from . import wr_service
from .forms import SafetyPermitForm, WRConvertForm
from .models import PMMonthlyPlan, PMPlanDay, PMSchedule, SafetyPermit, WorkOrder


def _can(user, field):
    p = getattr(user, 'profile', None)
    return bool(user.is_staff or (p and p.is_active and getattr(p, field, False)))


def _can_write(user):
    p = getattr(user, 'profile', None)
    return bool(user.is_staff or (p and p.role not in ('viewer', 'operator')))


def _is_staff_user(user):
    p = getattr(user, 'profile', None)
    return bool(user.is_staff or (p and p.role != 'operator'))


def staff_ctx(user):
    """Counters for the maintenance home screen and the bottom bar."""
    if not _is_staff_user(user):
        return {'is_maint': False}
    today = timezone.localdate()
    c = {'is_maint': True,
         'can_inbox': _can(user, 'can_access_workrequest'), 'can_convert': _can(user, 'can_convert_wr'),
         'can_pm': _can(user, 'can_access_pm'), 'can_permits': _can(user, 'can_access_safety'),
         'can_write': _can_write(user)}
    c['can_utilities'] = _can(user, 'can_access_facilities')
    if c['can_inbox']:
        c['n_new'] = WorkRequest.objects.filter(status='New').count()
        c['n_review'] = WorkRequest.objects.filter(status__in=['Under Review', 'Approved']).count()
    if c['can_pm']:
        c['n_pm_today'] = PMPlanDay.objects.filter(date=today, status='Planned').count()
        c['n_pm_late'] = PMPlanDay.objects.filter(date__lt=today, status='Planned').count() + \
            PMSchedule.objects.filter(status='Active', next_due__lt=today).count()
    if c['can_permits']:
        c['n_permits'] = SafetyPermit.objects.filter(status__in=['Pending', 'Approved', 'Active']).count()
    return c


_orig_ctx = _ctx


def _ctx(request, **extra):          # every mobile page also knows the staff counters
    return _orig_ctx(request, **{**staff_ctx(request.user), **extra})


@require_access('can_access_workrequest')
def m_inbox(request):
    if not _is_staff_user(request.user):
        return redirect('m_home')
    tab = request.GET.get('tab', 'new')
    qs = WorkRequest.objects.select_related('asset', 'converted_to_wo')
    qs = {'new': qs.filter(status='New'), 'open': qs.filter(status__in=['New', 'Under Review', 'Approved']),
          'all': qs}.get(tab, qs.filter(status='New'))
    return render(request, 'maintenance/m_inbox.html', _ctx(request, items=qs[:60], tab=tab))


@require_access('can_access_workrequest')
def m_inbox_detail(request, pk):
    if not _is_staff_user(request.user):
        raise Http404
    wr = get_object_or_404(WorkRequest.objects.select_related('asset', 'converted_to_wo', 'created_by'), pk=pk)
    if request.method == 'POST':
        act = request.POST.get('action')
        if not _can(request.user, 'can_convert_wr'):
            messages.error(request, 'You do not have permission to process requests.')
        elif wr.status in ('Converted', 'Rejected'):
            messages.error(request, 'This request is already closed.')
        elif act == 'review':
            wr.status = 'Under Review'
            wr.reviewed_by, wr.reviewed_at = request.user, timezone.now()
            wr.save()
            notif_service.notify_wr_status(wr, request.user)
            messages.success(request, 'Marked as under review. The operator was notified.')
        elif act == 'reject':
            reason = (request.POST.get('reason') or '').strip()
            if len(reason) < 3:
                messages.error(request, 'Write the reason for rejecting.')
            else:
                wr.status, wr.review_notes = 'Rejected', reason
                wr.reviewed_by, wr.reviewed_at = request.user, timezone.now()
                wr.save()
                notif_service.notify_wr_rejected(wr, rejected_by=request.user)
                messages.success(request, 'Request rejected. The operator was notified.')
        return redirect('m_inbox_detail', pk=pk)
    return render(request, 'maintenance/m_inbox_detail.html', _ctx(request, wr=wr, wo=wr.converted_to_wo))


@require_access('can_convert_wr')
def m_convert(request, pk):
    if not _is_staff_user(request.user):
        raise Http404
    wr = get_object_or_404(WorkRequest, pk=pk)
    if wr.status in ('Converted', 'Rejected'):
        messages.error(request, 'This request is already closed.')
        return redirect('m_inbox_detail', pk=pk)
    initial = {'priority': wr.priority if wr.priority in ('Critical', 'Medium', 'Low') else 'Medium',
               'wo_type': 'Emergency' if wr.priority == 'Critical' else 'Corrective',
               'estimated_hours': wr.downtime_hours or 2,
               'due_date': timezone.localdate() + _dt.timedelta(days=1 if wr.priority == 'Critical' else 3)}
    form = WRConvertForm(request.POST or None, initial=initial)
    if request.method == 'POST' and form.is_valid():
        wo = wr_service.convert_wr(wr, request.user, form.cleaned_data)
        messages.success(request, f'Work order {wo.wo_number} created and assigned to {wo.assigned_to}.')
        return redirect('m_inbox_detail', pk=pk)
    people = [u.get_full_name() or u.username for u in User.objects.filter(is_active=True, profile__is_active=True)
              .exclude(profile__role__in=['operator', 'viewer']).order_by('first_name', 'username')]
    return render(request, 'maintenance/m_form.html', _ctx(
        request, form=form, title='Convert to work order', back=f'/m/inbox/{pk}/', people=people,
        sub=f'{wr.wr_number} · {wr.asset.name if wr.asset else wr.title}', submit='Create work order'))


@require_access('can_access_pm')
def m_pm(request):
    if not _is_staff_user(request.user):
        raise Http404
    today = timezone.localdate()
    days = PMPlanDay.objects.select_related('item', 'item__asset')
    late = days.filter(date__lt=today, status='Planned', date__gte=today - _dt.timedelta(days=62))
    todays = days.filter(date=today)
    soon = days.filter(date__gt=today, date__lte=today + _dt.timedelta(days=7), status='Planned')
    sched_late = PMSchedule.objects.select_related('asset').filter(status='Active', next_due__lt=today)
    sched_soon = PMSchedule.objects.select_related('asset').filter(status='Active', next_due__gte=today,
                                                                    next_due__lte=today + _dt.timedelta(days=14))
    return render(request, 'maintenance/m_pm.html', _ctx(
        request, late=late, todays=todays, soon=soon, sched_late=sched_late, sched_soon=sched_soon, today=today))


@require_access('can_access_safety')
def m_permits(request):
    if not _is_staff_user(request.user):
        raise Http404
    qs = SafetyPermit.objects.select_related('work_order', 'work_order__asset')
    show = request.GET.get('show', 'live')
    qs = qs.filter(status__in=['Pending', 'Approved', 'Active', 'Suspended']) if show == 'live' else qs
    return render(request, 'maintenance/m_permits.html', _ctx(request, items=qs[:50], show=show))


@require_access('can_access_safety')
def m_permit_new(request):
    if not _is_staff_user(request.user):
        raise Http404
    if not _can_write(request.user):
        from django.http import HttpResponseForbidden
        return HttpResponseForbidden('Read-only users cannot create permits.')
    wo = WorkOrder.objects.filter(pk=request.GET.get('wo') or 0).first()
    initial = {}
    if wo:
        initial = {'work_order': wo, 'work_description': wo.description[:500] or wo.title,
                   'location': wo.asset.location if wo.asset else '',
                   'requested_by': wo.assigned_to or request.user.get_full_name() or request.user.username}
    else:
        initial = {'requested_by': request.user.get_full_name() or request.user.username}
    form = SafetyPermitForm(request.POST or None, initial=initial)
    form.fields['work_order'].queryset = WorkOrder.objects.exclude(status__in=['Completed', 'Cancelled']).order_by('-id')
    if request.method == 'POST' and form.is_valid():
        permit = form.save(commit=False)
        permit.created_by = request.user
        permit.save()
        notif_service.notify_safety_permit_created(permit, created_by=request.user)
        messages.success(request, f'Permit {permit.permit_number} created and sent for approval.')
        return redirect('m_permit_detail', pk=permit.pk)
    return render(request, 'maintenance/m_form.html', _ctx(
        request, form=form, title='New safety permit', back='/m/permits/', submit='Send for approval',
        sub=f'{wo.wo_number} · {wo.title}' if wo else 'Permit to work'))


@require_access('can_access_safety')
def m_permit_detail(request, pk):
    if not _is_staff_user(request.user):
        raise Http404
    permit = get_object_or_404(SafetyPermit.objects.select_related('work_order', 'work_order__asset'), pk=pk)
    return render(request, 'maintenance/m_permit_detail.html', _ctx(request, p=permit))
