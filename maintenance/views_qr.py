import json
from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.safestring import mark_safe
from django.views.decorators.cache import never_cache

from .decorators import require_access
from .models import Asset
from . import qr_service as qr


@never_cache
def qr_public(request, token):
    """What a phone opens after scanning a sticker.  No login needed."""
    asset = get_object_or_404(Asset, qr_token=token)
    u = request.user
    p = getattr(u, 'profile', None) if u.is_authenticated else None
    if u.is_authenticated and (u.is_staff or (p and p.can_create_wr)):
        return redirect(f'/m/new/?asset={asset.asset_id}')           # a signed-in user gets the full app form
    ctx = {'asset': asset, 'alarms': qr.PUBLIC_ALARMS, 'done': None, 'errors': {}, 'p': {}}
    if request.method == 'POST':
        wr, errors = qr.create_public_request(asset, request.POST, qr.client_ip(request))
        if wr:
            ctx['done'] = wr
        else:
            ctx.update(errors=errors, p=request.POST)
    return render(request, 'maintenance/qr_report.html', ctx)


def _assets_for(request):
    ids = [int(x) for x in request.GET.get('ids', '').split(',') if x.strip().isdigit()]
    qs = Asset.objects.all().order_by('location', 'name')
    if ids:
        qs = qs.filter(pk__in=ids)
    return qs


@require_access('can_access_assets')
def qr_select(request):
    q = (request.GET.get('q') or '').strip()
    qs = Asset.objects.all().order_by('location', 'name')
    if q:
        from django.db.models import Q
        qs = qs.filter(Q(name__icontains=q) | Q(asset_id__icontains=q) | Q(location__icontains=q))
    return render(request, 'maintenance/asset_qr_select.html', {'assets': qs, 'q': q})


@require_access('can_access_assets')
def qr_print(request):
    assets = list(_assets_for(request)[:300])
    if not assets:
        return redirect('qr_select')
    labels = [{'a': a, 'svg': mark_safe(qr.qr_svg(qr.asset_url(request, a))), 'url': qr.asset_url(request, a)} for a in assets]
    return render(request, 'maintenance/asset_qr_print.html', {'labels': labels, 'single': len(labels) == 1})
