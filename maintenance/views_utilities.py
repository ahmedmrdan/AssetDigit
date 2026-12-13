"""
Utilities module (stations, components, daily technician rounds).

Access
    dashboard / station / rounds / trends  -> can_access_facilities  (technicians record rounds)
    stations, components, catalogue, review -> can_manage_assets (Section Head / Admin)
"""
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.db import transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .decorators import require_access
from .forms import (ComponentSpecFormSet, ComponentTypeForm, ReadingParameterFormSet,
                    UtilityComponentForm)
from .models import (ComponentLimit, ComponentSpec, ComponentType, Facility, FacilityServiceRequest,
                     ReadingParameter, UtilityComponent, UtilityReading, UtilityRound)
from . import utilities_service as svc


def _name(u):
    return u.get_full_name() or u.username


def can_manage(user):
    if user.is_staff:
        return True
    p = getattr(user, 'profile', None)
    return bool(p and p.is_active and p.can_manage_assets)


def _denied(request):
    return render(request, 'maintenance/access_denied.html', {
        'reason': 'permission',
        'message_en': 'Setting up stations, components and the catalogue needs the "Manage Assets" permission.',
        'message_ar': 'إعداد المحطات والمكونات يتطلب صلاحية إدارة الأصول.'}, status=403)


def _station(pk):
    return get_object_or_404(Facility, pk=pk)


# ── Dashboard ──────────────────────────────────────────────────────────────
@require_access('can_access_facilities')
def util_dashboard(request):
    svc.seed_catalogue()
    day = timezone.localdate()
    data = svc.dashboard_data(day)
    others = Facility.objects.exclude(facility_type__in=Facility.STATION_TYPES).count()
    sr_open = FacilityServiceRequest.objects.filter(status='Open').count()
    recent_abn = (UtilityRound.objects.filter(abnormal_count__gt=0).exclude(status='Draft')
                  .select_related('facility').order_by('-round_date', '-id')[:6])
    return render(request, 'maintenance/util_dashboard.html', {
        **data, 'day': day, 'others': others, 'sr_open': sr_open, 'recent_abn': recent_abn,
        'can_manage': can_manage(request.user)})


# ── Station ────────────────────────────────────────────────────────────────
@require_access('can_access_facilities')
def util_station(request, pk):
    f = _station(pk)
    comps = list(f.components.select_related('component_type', 'asset').prefetch_related('specs'))
    last = f.rounds.exclude(status='Draft').order_by('-round_date', '-id').first()
    latest = {}
    if last:
        for r in last.readings.select_related('parameter'):
            latest.setdefault(r.component_id, []).append(r)
    for c in comps:
        c.latest = latest.get(c.pk, [])
        c.latest_abn = [r for r in c.latest if r.is_abnormal]
    today = timezone.localdate()
    since = today - timedelta(days=29)
    expected = len(f.shift_list) * 30
    done = f.rounds.filter(round_date__gte=since, round_date__lte=today).exclude(status='Draft').count()
    compliance = round(min(done, expected) / expected * 100) if expected else None
    return render(request, 'maintenance/util_station.html', {
        'f': f, 'comps': comps, 'last': last, 'today_status': svc.station_status(f, today),
        'rounds': f.rounds.select_related('performed_by')[:8], 'compliance': compliance,
        'done30': done, 'expected30': expected,
        'srs': FacilityServiceRequest.objects.filter(facility=f).exclude(status__in=['Completed', 'Rejected'])[:5],
        'can_manage': can_manage(request.user), 'today': today})


# ── Components ─────────────────────────────────────────────────────────────
def _limit_rows(component):
    """Numeric parameters of the component's type with any override, for the edit page."""
    over = {l.parameter_id: l for l in component.limits.all()}
    rows = []
    for p in component.component_type.parameters.filter(kind='number', is_active=True):
        o = over.get(p.pk)
        rows.append({'p': p, 'min': o.min_normal if o else None, 'max': o.max_normal if o else None})
    return rows


def _save_limits(component, post):
    for p in component.component_type.parameters.filter(kind='number'):
        vals = []
        for k in ('lmin_%d' % p.pk, 'lmax_%d' % p.pk):
            raw = (post.get(k) or '').strip().replace(',', '.')
            try:
                vals.append(Decimal(raw) if raw else None)
            except InvalidOperation:
                vals.append(None)
        lo, hi = vals
        if lo is None and hi is None:
            ComponentLimit.objects.filter(component=component, parameter=p).delete()
        else:
            ComponentLimit.objects.update_or_create(component=component, parameter=p,
                                                    defaults=dict(min_normal=lo, max_normal=hi))


def _type_specs_json():
    import json
    return json.dumps({str(t.pk): [list(x) for x in t.spec_suggestions] for t in ComponentType.objects.all()})


@require_access('can_manage_assets')
def util_component_add(request, pk):
    f = _station(pk)
    svc.seed_catalogue()
    comp = UtilityComponent(facility=f)
    form = UtilityComponentForm(request.POST or None, instance=comp, facility=f)
    specs = ComponentSpecFormSet(request.POST or None, instance=comp)
    if request.method == 'POST' and form.is_valid() and specs.is_valid():
        with transaction.atomic():
            comp = form.save(commit=False)
            comp.facility = f
            comp.save()
            specs.instance = comp
            specs.save()
        messages.success(request, f'{comp.tag} added to {f.name}.')
        return redirect('util_component_edit', pk=comp.pk) if request.POST.get('then') == 'limits' \
            else redirect('util_station', pk=f.pk)
    return render(request, 'maintenance/util_component_form.html', {
        'f': f, 'form': form, 'specs': specs, 'title': f'Add component — {f.name}', 'obj': None,
        'type_specs': _type_specs_json(), 'limit_rows': []})


@require_access('can_manage_assets')
def util_component_edit(request, pk):
    comp = get_object_or_404(UtilityComponent.objects.select_related('facility', 'component_type'), pk=pk)
    form = UtilityComponentForm(request.POST or None, instance=comp, facility=comp.facility)
    specs = ComponentSpecFormSet(request.POST or None, instance=comp)
    if request.method == 'POST' and form.is_valid() and specs.is_valid():
        with transaction.atomic():
            comp = form.save()
            specs.save()
            _save_limits(comp, request.POST)
        messages.success(request, f'{comp.tag} updated.')
        return redirect('util_station', pk=comp.facility_id)
    return render(request, 'maintenance/util_component_form.html', {
        'f': comp.facility, 'form': form, 'specs': specs, 'title': f'Edit {comp.tag}', 'obj': comp,
        'type_specs': _type_specs_json(), 'limit_rows': _limit_rows(comp)})


@require_access('can_manage_assets')
def util_component_delete(request, pk):
    comp = get_object_or_404(UtilityComponent, pk=pk)
    n = comp.readings.count()
    if request.method == 'POST':
        sid = comp.facility_id
        comp.delete()
        messages.success(request, 'Component deleted.')
        return redirect('util_station', pk=sid)
    return render(request, 'maintenance/confirm_delete.html', {
        'obj': comp, 'type': f'Component (this also deletes {n} recorded reading(s) — consider setting it Out of Service instead)'})


@require_access('can_manage_assets')
def util_bulk_add(request, pk):
    f = _station(pk)
    svc.seed_catalogue()
    types = ComponentType.objects.filter(is_active=True)
    errors, vals = [], request.POST
    if request.method == 'POST':
        ct = ComponentType.objects.filter(pk=vals.get('component_type')).first()
        prefix = (vals.get('prefix') or '').strip()
        try:
            qty, start = int(vals.get('qty') or 0), int(vals.get('start') or 1)
        except ValueError:
            qty = start = 0
        if not ct:
            errors.append('Choose a component type.')
        if not prefix:
            errors.append('Enter a tag prefix, e.g. P- or TR-.')
        if not 1 <= qty <= 30:
            errors.append('Quantity must be between 1 and 30.')
        if start < 0:
            errors.append('Start number cannot be negative.')
        tags = [f"{prefix}{n:02d}" for n in range(start, start + max(qty, 0))]
        clash = list(f.components.filter(tag__in=tags).values_list('tag', flat=True))
        if clash:
            errors.append('These tags already exist: ' + ', '.join(clash))
        specs = []
        for i in range(8):
            n_, v_, u_ = (vals.get(f'sn_{i}') or '').strip(), (vals.get(f'sv_{i}') or '').strip(), (vals.get(f'su_{i}') or '').strip()
            if n_ and v_:
                specs.append((n_[:80], v_[:60], u_[:20]))
        if not errors:
            name_prefix = (vals.get('name_prefix') or '').strip() or ct.name
            with transaction.atomic():
                base = f.components.count()
                for i, tag in enumerate(tags):
                    c = UtilityComponent.objects.create(
                        facility=f, component_type=ct, tag=tag, name=f"{name_prefix} {start + i:02d}",
                        sort_order=base + i + 1)
                    ComponentSpec.objects.bulk_create([ComponentSpec(component=c, name=n, value=v, unit=u) for n, v, u in specs])
            messages.success(request, f'{qty} × {ct.name} added to {f.name}. Open each one to adjust individual ratings or alarm limits.')
            return redirect('util_station', pk=f.pk)
    return render(request, 'maintenance/util_bulk_add.html', {
        'f': f, 'types': types, 'errors': errors, 'v': vals if request.method == 'POST' else {},
        'type_specs': _type_specs_json()})


# ── Rounds ─────────────────────────────────────────────────────────────────
@require_access('can_access_facilities')
def util_round_entry(request, pk):
    f = _station(pk)
    today = timezone.localdate()
    try:
        day = date.fromisoformat(request.GET.get('date') or request.POST.get('round_date') or '') if (
            request.GET.get('date') or request.POST.get('round_date')) else today
    except ValueError:
        day = today
    shift = request.GET.get('shift') or request.POST.get('shift') or (f.shift_list[0] if f.shift_list else 'Morning')
    if shift not in svc.SHIFTS:
        shift = 'Morning'
    if day > today:
        messages.error(request, 'A round cannot be recorded for a future date.')
        return redirect('util_station', pk=f.pk)
    if not f.components.exclude(status='Out of Service').exists():
        messages.error(request, 'This station has no components in service. Add components first.')
        return redirect('util_station', pk=f.pk)
    rnd = UtilityRound.objects.filter(facility=f, round_date=day, shift=shift).first()
    if rnd and rnd.status != 'Draft':
        messages.info(request, 'This round was already submitted.')
        return redirect('util_round_detail', pk=rnd.pk)
    errors = []
    if request.method == 'POST':
        submit = request.POST.get('action') == 'submit'
        probe = rnd or UtilityRound(facility=f, round_date=day, shift=shift)
        rows, errors = svc.parse_round(f, probe, request.POST, submit)
        if not errors:
            with transaction.atomic():
                if not rnd:
                    rnd = UtilityRound.objects.create(facility=f, round_date=day, shift=shift,
                                                      performed_by=request.user, performer_name=_name(request.user))
                svc.save_round(rnd, rows, submit, request.user, (request.POST.get('remarks') or '')[:1000])
            if submit:
                from .notifications import notify_utility_abnormal
                notify_utility_abnormal(rnd, request.user)
                messages.success(request, f'Round {rnd.number} submitted'
                                 + (f' — {rnd.abnormal_count} abnormal reading(s) flagged.' if rnd.abnormal_count else '.'))
                return redirect('util_round_detail', pk=rnd.pk)
            messages.success(request, 'Draft saved. You can continue later.')
            return redirect(f"{reverse('util_round_entry', args=[f.pk])}?date={day.isoformat()}&shift={shift}")
    probe = rnd or UtilityRound(facility=f, round_date=day, shift=shift)
    structure, prev_round = svc.round_structure(f, probe, request.POST if request.method == 'POST' else None)
    total = sum(1 for b in structure for r in b['rows'])
    return render(request, 'maintenance/util_round_entry.html', {
        'f': f, 'day': day, 'shift': shift, 'shifts': svc.SHIFTS, 'structure': structure, 'errors': errors,
        'rnd': rnd, 'prev_round': prev_round, 'total': total,
        'remarks': request.POST.get('remarks', rnd.remarks if rnd else ''), 'today': today})


@require_access('can_access_facilities')
def util_rounds(request):
    qs = UtilityRound.objects.select_related('facility', 'performed_by')
    fid, st, ab = request.GET.get('station', ''), request.GET.get('status', ''), request.GET.get('abnormal', '')
    d1, d2 = request.GET.get('from', ''), request.GET.get('to', '')
    if fid.isdigit():
        qs = qs.filter(facility_id=int(fid))
    if st in ('Draft', 'Submitted', 'Reviewed'):
        qs = qs.filter(status=st)
    if ab:
        qs = qs.filter(abnormal_count__gt=0)
    for val, lk in ((d1, 'round_date__gte'), (d2, 'round_date__lte')):
        try:
            if val:
                qs = qs.filter(**{lk: date.fromisoformat(val)})
        except ValueError:
            pass
    return render(request, 'maintenance/util_rounds.html', {
        'rounds': qs[:200], 'stations': Facility.objects.filter(facility_type__in=Facility.STATION_TYPES),
        'f': {'station': fid, 'status': st, 'abnormal': ab, 'from': d1, 'to': d2}})


def _round_ctx(rnd):
    blocks, cur = [], None
    for r in rnd.readings.select_related('component', 'component__component_type', 'parameter'):
        if cur is None or cur['c'].pk != r.component_id:
            cur = {'c': r.component, 'rows': []}
            blocks.append(cur)
        lo, hi = svc.limits_for(r.component, r.parameter)
        cur['rows'].append({'r': r, 'range': svc.range_text(lo, hi)})
    abn = [(b['c'], x['r']) for b in blocks for x in b['rows'] if x['r'].is_abnormal]
    return {'rnd': rnd, 'blocks': blocks, 'abn': abn, 'n_readings': sum(len(b['rows']) for b in blocks)}


@require_access('can_access_facilities')
def util_round_detail(request, pk):
    rnd = get_object_or_404(UtilityRound.objects.select_related('facility'), pk=pk)
    return render(request, 'maintenance/util_round_detail.html',
                  {**_round_ctx(rnd), 'can_manage': can_manage(request.user)})


@require_access('can_access_facilities')
def util_round_print(request, pk):
    rnd = get_object_or_404(UtilityRound.objects.select_related('facility'), pk=pk)
    return render(request, 'maintenance/util_round_print.html', {
        **_round_ctx(rnd), 'blank': False, 'printed_by': _name(request.user), 'printed_at': timezone.localtime()})


@require_access('can_access_facilities')
def util_sheet_blank(request, pk):
    """Empty paper round sheet (backup when the phone is not available)."""
    f = _station(pk)
    structure, _ = svc.round_structure(f)
    return render(request, 'maintenance/util_round_print.html', {
        'rnd': UtilityRound(facility=f, round_date=timezone.localdate()), 'structure': structure, 'blank': True,
        'printed_by': _name(request.user), 'printed_at': timezone.localtime()})


@require_POST
@require_access('can_manage_assets')
def util_round_review(request, pk):
    rnd = get_object_or_404(UtilityRound, pk=pk)
    if rnd.status == 'Draft':
        messages.error(request, 'A draft cannot be reviewed.')
    else:
        rnd.status, rnd.reviewed_by, rnd.reviewed_at = 'Reviewed', _name(request.user), timezone.now()
        rnd.review_note = (request.POST.get('note') or '')[:250]
        rnd.save()
        messages.success(request, f'{rnd.number} marked as reviewed.')
    return redirect('util_round_detail', pk=pk)


@require_POST
@require_access('can_manage_assets')
def util_round_reopen(request, pk):
    rnd = get_object_or_404(UtilityRound, pk=pk)
    rnd.status, rnd.reviewed_by, rnd.reviewed_at, rnd.review_note = 'Draft', '', None, ''
    rnd.save()
    messages.success(request, f'{rnd.number} re-opened as a draft for correction.')
    return redirect(f"{reverse('util_round_entry', args=[rnd.facility_id])}?date={rnd.round_date.isoformat()}&shift={rnd.shift}")


# ── Trends ─────────────────────────────────────────────────────────────────
@require_access('can_access_facilities')
def util_trend(request):
    stations = Facility.objects.filter(facility_type__in=Facility.STATION_TYPES)
    f = stations.filter(pk=request.GET.get('station')).first() if request.GET.get('station', '').isdigit() else None
    comps = list(f.components.select_related('component_type')) if f else []
    comp = next((c for c in comps if str(c.pk) == request.GET.get('component')), None)
    params = list(comp.component_type.parameters.filter(kind='number', is_active=True)) if comp else []
    param = next((p for p in params if str(p.pk) == request.GET.get('parameter')), None)
    chart = svc.trend_chart(comp, param) if comp and param else None
    return render(request, 'maintenance/util_trend.html', {
        'stations': stations, 'f': f, 'comps': comps, 'comp': comp, 'params': params, 'param': param, 'chart': chart})


# ── Catalogue (component types and reading parameters) ────────────────────
@require_access('can_manage_assets')
def util_catalogue(request):
    if not can_manage(request.user):
        return _denied(request)
    svc.seed_catalogue()
    types = ComponentType.objects.annotate(n_params=Count('parameters', distinct=True),
                                           n_comp=Count('components', distinct=True))
    return render(request, 'maintenance/util_catalogue.html', {'types': types})


@require_access('can_manage_assets')
def util_catalogue_edit(request, pk=None):
    ct = get_object_or_404(ComponentType, pk=pk) if pk else ComponentType()
    form = ComponentTypeForm(request.POST or None, instance=ct)
    fs = ReadingParameterFormSet(request.POST or None, instance=ct)
    if request.method == 'POST' and form.is_valid():
        ct = form.save()
        fs = ReadingParameterFormSet(request.POST, instance=ct)
        if fs.is_valid():
            fs.save()
            messages.success(request, f'{ct.name} saved.')
            return redirect('util_catalogue')
    return render(request, 'maintenance/util_catalogue_edit.html', {'form': form, 'fs': fs, 'ct': ct})


@require_POST
@require_access('can_manage_assets')
def util_catalogue_reset(request):
    n = svc.seed_catalogue(reset=True)
    messages.success(request, f'Default catalogue restored: {n} missing type(s) added. Nothing you edited was changed.')
    return redirect('util_catalogue')
