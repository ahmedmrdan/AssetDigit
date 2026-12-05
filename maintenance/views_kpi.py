"""
Engineering KPI scorecard.

Access
    view / export               -> can_access_reports
    enter data, targets, import -> can_manage_pm (or administrator)
    approve a month (lock)      -> can_manage_pm (or administrator)
    re-open an approved month   -> administrators only
"""
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .decorators import admin_only, require_access
from .forms import KPIActionForm, KPIImportForm, KPIMachineFormSet, KPIMonthForm
from .models import KPIAction, KPIMachineMonth, KPIMonth, KPIObjective, KPITarget
from . import kpi_service as svc

XLSX_MIME = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def _name(user):
    return user.get_full_name() or user.username


def can_edit(user):
    if user.is_staff:
        return True
    p = getattr(user, 'profile', None)
    return bool(p and p.is_active and p.can_manage_pm)


def _denied(request):
    return render(request, 'maintenance/access_denied.html', {
        'reason': 'permission',
        'message_en': 'Entering or changing KPI data needs the "Manage PM" permission.',
        'message_ar': 'إدخال أو تعديل بيانات مؤشرات الأداء يتطلب صلاحية إدارة الصيانة.',
    }, status=403)


def _valid_month(m):
    return 1 <= m <= 12


# ── charts: tiny server-side SVG so it works offline and prints cleanly ────
def _chart(values, target, title, unit, higher_better, w=360, h=150):
    pad_l, pad_r, pad_t, pad_b = 38, 10, 12, 22
    nums = [v for v in values if v is not None]
    if target is not None:
        nums.append(target)
    if not [v for v in values if v is not None]:
        return {'title': title, 'empty': True}
    lo, hi = 0, max(nums) * 1.15 or 1
    pw, ph = w - pad_l - pad_r, h - pad_t - pad_b
    X = lambda i: pad_l + pw * i / 11
    Y = lambda v: pad_t + ph - ph * (v - lo) / (hi - lo)
    pts, dots, seg = [], [], []
    for i, v in enumerate(values):
        if v is None:
            if seg:
                pts.append(' '.join(seg)); seg = []
            continue
        seg.append(f'{X(i):.1f},{Y(v):.1f}')
        ok = (v >= target) if higher_better else (v <= target) if target is not None else True
        dots.append({'x': round(X(i), 1), 'y': round(Y(v), 1), 'ok': ok, 'v': v,
                     'm': svc.MONTH_NAMES[i][:3]})
    if seg:
        pts.append(' '.join(seg))
    ticks = [{'y': round(Y(hi * k / 4), 1), 'label': f'{hi * k / 4:.3g}'} for k in range(5)]
    return {'title': title, 'unit': unit, 'w': w, 'h': h, 'lines': pts, 'dots': dots, 'ticks': ticks,
            'target_y': None if target is None else round(Y(target), 1), 'target': target,
            'x0': pad_l, 'x1': w - pad_r, 'higher': higher_better,
            'labels': [{'x': round(X(i), 1), 't': svc.MONTH_NAMES[i][0]} for i in range(12)],
            'base': h - 6}


def _target_for(year, metric):
    o = KPIObjective.objects.filter(metric=metric, is_active=True).first()
    if not o:
        return None
    t = KPITarget.objects.filter(objective=o, year=year).first()
    return float(t.target) if t else None


# ── Dashboard / scorecard ──────────────────────────────────────────────────
@require_access('can_access_reports')
def kpi_dashboard(request):
    today = timezone.localdate()
    years = sorted(set(KPIMonth.objects.values_list('year', flat=True)) | {today.year}, reverse=True)
    try:
        year = int(request.GET.get('year') or 0) or None
    except ValueError:
        year = None
    if year is None:
        latest = KPIMonth.objects.exclude(available_hours=0).order_by('-year', '-month').first()
        year = latest.year if latest else today.year
    mraw = request.GET.get('month', 'ytd')
    month = int(mraw) if mraw.isdigit() and _valid_month(int(mraw)) else None

    svc.seed_defaults(year)
    sc = svc.scorecard(year, month)
    agg = sc['agg']

    charts = []
    for metric, title, unit, hb in (
            ('bd_pct_total', 'Breakdown % of available time', '%', False),
            ('mtbf_total', 'MTBF (hours)', 'hr', True),
            ('mttr_total', 'MTTR (hours)', 'hr', False),
            ('pm_compliance', 'PM completion %', '%', True)):
        charts.append(_chart(svc.trend(year, metric), _target_for(year, metric), title, unit, hb))

    def tile(metric, label, unit, hb):
        v = svc.metric_value(metric, agg) if sc['months'] else None
        t = _target_for(year, metric)
        ok = None if v is None or t is None else (v >= t if hb else v <= t)
        return {'label': label, 'value': v, 'unit': unit, 'target': t, 'ok': ok}
    tiles = [
        tile('bd_pct_total', 'Breakdown % of available time', '%', False),
        tile('mtbf_total', 'MTBF', 'hr', True),
        tile('mttr_total', 'MTTR', 'hr', False),
        tile('pm_compliance', 'PM completion', '%', True),
    ]
    pm_val = svc.metric_value('pm_compliance', agg) if sc['months'] else None
    entered = {m.month: m for m in KPIMonth.objects.filter(year=year)}
    actions = KPIAction.objects.filter(year=year).select_related('objective')
    return render(request, 'maintenance/kpi_dashboard.html', {
        'year': year, 'years': years, 'month': month,
        'month_name': svc.MONTH_NAMES[month - 1] if month else None,
        'months_list': [(i + 1, n, i + 1 in entered) for i, n in enumerate(svc.MONTH_NAMES)],
        'sc': sc, 'tiles': tiles, 'charts': charts, 'pm_rating': svc.pm_rating(pm_val),
        'period_months': len(sc['months']),
        'weights_ok': abs(sc['weight_sum'] - 100) < 0.01,
        'flagged': svc.open_actions_needed(year),
        'actions': actions[:8], 'open_actions': actions.exclude(status='Done').count(),
        'supp': svc.supplementary(year, month) if month else None,
        'can_edit': can_edit(request.user), 'cap': svc.SCORE_CAP,
        'month_status': entered[month].status if month in entered else None,
    })


# ── History of monthly entries ─────────────────────────────────────────────
@require_access('can_access_reports')
def kpi_entries(request):
    today = timezone.localdate()
    try:
        year = int(request.GET.get('year') or today.year)
    except ValueError:
        year = today.year
    by = {m.month: m for m in KPIMonth.objects.filter(year=year)}
    rows = []
    for i in range(1, 13):
        m = by.get(i)
        agg = svc.aggregate([m]) if m else None
        rows.append({'n': i, 'name': svc.MONTH_NAMES[i - 1], 'm': m,
                     'bd': svc.metric_value('bd_hrs_total', agg) if m and m.available_hours else None,
                     'mtbf': svc.metric_value('mtbf_total', agg) if m and m.available_hours else None,
                     'pm': svc.metric_value('pm_compliance', agg) if m and m.available_hours else None,
                     'future': (year, i) > (today.year, today.month)})
    years = sorted(set(KPIMonth.objects.values_list('year', flat=True)) | {today.year, today.year - 1}, reverse=True)
    return render(request, 'maintenance/kpi_entries.html', {
        'rows': rows, 'year': year, 'years': years, 'can_edit': can_edit(request.user)})


# ── Enter / edit a month ───────────────────────────────────────────────────
@require_access('can_access_reports')
def kpi_month_edit(request, year, month):
    if not _valid_month(month):
        return redirect('kpi_entries')
    if not can_edit(request.user):
        return _denied(request)
    km = KPIMonth.objects.filter(year=year, month=month).first() or KPIMonth(year=year, month=month)
    locked = km.pk and km.is_locked
    suggestion = None
    initial = None
    if request.GET.get('suggest') and not locked:
        suggestion = svc.suggest_from_cmms(year, month)
        initial = {k: v for k, v in suggestion.items() if not k.startswith('info_')}
    if request.method == 'POST':
        if locked:
            messages.error(request, 'This month is approved and locked. An administrator must re-open it first.')
            return redirect('kpi_month_edit', year=year, month=month)
        form = KPIMonthForm(request.POST, instance=km)
        if form.is_valid():
            obj = form.save(commit=False)
            if not obj.entered_by:
                obj.entered_by = request.user
            obj.save()
            messages.success(request, f'{obj.month_name} {obj.year} saved.')
            return redirect('kpi_dashboard' if request.POST.get('then') == 'view' else 'kpi_entries')
    else:
        form = KPIMonthForm(instance=km, initial=initial)
        if initial:
            # initial= is ignored for bound-to-instance fields that already hold values; apply explicitly
            for k, v in initial.items():
                form.fields[k].initial = v
                form.initial[k] = v
    if locked:
        for f in form.fields.values():
            f.disabled = True
    agg = svc.aggregate([km]) if km.pk else None
    return render(request, 'maintenance/kpi_month_edit.html', {
        'form': form, 'km': km, 'locked': locked, 'suggestion': suggestion,
        'machine_count': km.machines.count() if km.pk else 0,
        'month_name': svc.MONTH_NAMES[month - 1], 'year': year,
    })


@require_POST
@require_access('can_access_reports')
def kpi_month_approve(request, year, month):
    if not can_edit(request.user):
        return _denied(request)
    km = get_object_or_404(KPIMonth, year=year, month=month)
    if not km.available_hours:
        messages.error(request, 'Enter the available hours before approving the month.')
    else:
        km.status = 'Approved'
        km.approved_by = _name(request.user)
        km.approved_at = timezone.now()
        km.save()
        messages.success(request, f'{km.month_name} {km.year} approved and locked.')
    return redirect('kpi_entries')


@require_POST
@admin_only
def kpi_month_reopen(request, year, month):
    km = get_object_or_404(KPIMonth, year=year, month=month)
    km.status, km.approved_by, km.approved_at = 'Draft', '', None
    km.save()
    messages.success(request, f'{km.month_name} {km.year} re-opened for editing.')
    return redirect('kpi_entries')


# ── Per-machine rows ───────────────────────────────────────────────────────
@require_access('can_access_reports')
def kpi_machines(request, year, month):
    if not can_edit(request.user):
        return _denied(request)
    km = get_object_or_404(KPIMonth, year=year, month=month)
    if km.is_locked:
        messages.error(request, 'This month is approved and locked.')
        return redirect('kpi_entries')
    if request.method == 'POST':
        fs = KPIMachineFormSet(request.POST, instance=km)
        if fs.is_valid():
            with transaction.atomic():
                fs.save()
                if request.POST.get('rollup'):
                    rows = km.machines.all()
                    km.available_hours = sum(r.available_hours for r in rows)
                    km.operation_hours = sum(r.operation_hours for r in rows)
                    km.elec_bd_hours = sum(r.elec_hours for r in rows)
                    km.mech_bd_hours = sum(r.mech_hours for r in rows)
                    km.elec_failures = sum(r.elec_failures for r in rows)
                    km.mech_failures = sum(r.mech_failures for r in rows)
                    km.other_failures = 0
                    km.save()
                    messages.success(request, 'Machine rows saved and rolled up into the department totals.')
                else:
                    messages.success(request, 'Machine rows saved.')
            return redirect('kpi_machines', year=year, month=month)
    else:
        fs = KPIMachineFormSet(instance=km)
    rows = list(km.machines.all())
    tot = {k: sum(getattr(r, k) for r in rows) for k in
           ('available_hours', 'operation_hours', 'elec_hours', 'mech_hours', 'elec_failures', 'mech_failures')}
    return render(request, 'maintenance/kpi_machines.html', {
        'fs': fs, 'km': km, 'tot': tot, 'month_name': svc.MONTH_NAMES[month - 1], 'year': year,
        'top': sorted(rows, key=lambda r: r.stop_hours, reverse=True)[:5]})


# ── Targets & weights (ISO 9001 6.2 quality-objective planning) ───────────
@require_access('can_access_reports')
def kpi_targets(request):
    if not can_edit(request.user):
        return _denied(request)
    try:
        year = int(request.GET.get('year') or timezone.localdate().year)
    except ValueError:
        year = timezone.localdate().year
    svc.seed_defaults(year)
    objs = list(KPIObjective.objects.all())
    if request.method == 'POST':
        errors, updates = [], []
        for o in objs:
            try:
                t = Decimal(request.POST.get(f't_{o.pk}', '').strip())
                w = Decimal(request.POST.get(f'w_{o.pk}', '').strip())
                if t < 0 or w < 0 or w > 100:
                    raise InvalidOperation
            except InvalidOperation:
                errors.append(f'"{o.name}": enter a valid target and a weight between 0 and 100.')
                continue
            updates.append((o, t, w, request.POST.get(f'a_{o.pk}') == 'on', request.POST.get(f'o_{o.pk}', '').strip()))
        total = sum(w for _, _, w, a, _ in updates if a)
        if not errors and abs(total - 100) > Decimal('0.01'):
            errors.append(f'Active weights add up to {total}%. They must add up to exactly 100%.')
        if errors:
            for e in errors:
                messages.error(request, e)
        else:
            with transaction.atomic():
                for o, t, w, a, owner in updates:
                    KPITarget.objects.update_or_create(objective=o, year=year, defaults={'target': t})
                    o.weight, o.is_active = w, a
                    if owner:
                        o.owner = owner[:100]
                    o.save()
            messages.success(request, f'Targets and weights for {year} saved.')
            return redirect(f"{request.path}?year={year}")
    targets = {t.objective_id: t.target for t in KPITarget.objects.filter(year=year)}
    return render(request, 'maintenance/kpi_targets.html', {
        'rows': [{'o': o, 't': targets.get(o.pk, 0)} for o in objs], 'year': year,
        'years': [year - 1, year, year + 1]})


# ── Import the department workbook ─────────────────────────────────────────
@require_access('can_access_reports')
def kpi_import(request):
    if not can_edit(request.user):
        return _denied(request)
    summary = problems = None
    if request.method == 'POST':
        form = KPIImportForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                summary = svc.import_workbook(form.cleaned_data['file'], form.cleaned_data['year'], request.user)
                messages.success(request, f"Imported {summary['months']} month(s).")
            except svc.KPIImportError as e:
                problems = e.problems
    else:
        form = KPIImportForm(initial={'year': timezone.localdate().year})
    return render(request, 'maintenance/kpi_import.html',
                  {'form': form, 'summary': summary, 'problems': problems})


@require_access('can_access_reports')
def kpi_export(request):
    try:
        year = int(request.GET.get('year') or timezone.localdate().year)
    except ValueError:
        year = timezone.localdate().year
    mraw = request.GET.get('month', '')
    month = int(mraw) if mraw.isdigit() and _valid_month(int(mraw)) else None
    data = svc.build_scorecard_xlsx(year, month)
    resp = HttpResponse(data, content_type=XLSX_MIME)
    tag = f'{year}-{month:02d}' if month else f'{year}-YTD'
    resp['Content-Disposition'] = f'attachment; filename="KPI_Scorecard_{tag}.xlsx"'
    return resp


# ── Improvement actions ────────────────────────────────────────────────────
@require_access('can_access_reports')
def kpi_action_add(request, objective_id, year, month):
    if not can_edit(request.user):
        return _denied(request)
    obj = get_object_or_404(KPIObjective, pk=objective_id)
    if request.method == 'POST':
        form = KPIActionForm(request.POST)
        if form.is_valid():
            a = form.save(commit=False)
            a.objective, a.year, a.month, a.created_by = obj, year, month, request.user
            a.save()
            messages.success(request, 'Improvement action recorded.')
            return redirect(reverse("kpi_dashboard") + f"?year={year}")
    else:
        form = KPIActionForm(initial={'owner': obj.owner})
    return render(request, 'maintenance/kpi_action_form.html',
                  {'form': form, 'obj': obj, 'year': year, 'month': month})


@require_POST
@require_access('can_access_reports')
def kpi_action_status(request, pk):
    if not can_edit(request.user):
        return _denied(request)
    a = get_object_or_404(KPIAction, pk=pk)
    st = request.POST.get('status')
    if st in dict(KPIAction.STATUS_CHOICES):
        a.status = st
        a.save(update_fields=['status'])
    return redirect(reverse("kpi_dashboard") + f"?year={a.year}")


# ═══ Automatic mode: machine hours, tracked machines, printable report ═════
from . import kpi_auto as auto
from .models import Asset


def _dec(v):
    v = (v or '').strip().replace(',', '.')
    if v == '':
        return Decimal('0')
    d = Decimal(v)
    if d < 0:
        raise InvalidOperation
    return d


@require_access('can_access_reports')
def kpi_hours(request, year, month):
    if not _valid_month(month):
        return redirect('kpi_entries')
    editor = can_edit(request.user)
    if editor:
        km, missing = auto.sync_month(year, month, request.user)
    else:
        km = KPIMonth.objects.filter(year=year, month=month).first()
        missing = []
    errors, posted = [], {}
    if request.method == 'POST' and editor and km and not km.is_locked:
        rows = {r.pk: r for r in km.machines.filter(asset__kpi_tracked=True)}
        act = request.POST.get('action', 'save')
        if act == 'fill':
            try:
                hpd = Decimal(request.POST.get('hours_per_day', '').strip() or '0')
                if hpd <= 0 or hpd > 24:
                    raise InvalidOperation
            except InvalidOperation:
                errors.append('Hours per day must be between 0 and 24.')
            else:
                every = request.POST.get('overwrite') == 'on'
                n = 0
                for r in rows.values():
                    if every or r.available_hours == 0:
                        r.available_hours = auto.default_hours(year, month, hpd); r.save(); n += 1
                auto.rollup(km); km.save()
                messages.success(request, f'Available hours set for {n} machine(s): {hpd} h x {auto.calendar.monthrange(year, month)[1]} days.')
                return redirect('kpi_hours', year=year, month=month)
        elif act == 'fill_op':
            n = 0
            for r in rows.values():
                if r.operation_hours == 0 and r.available_hours > 0:
                    r.operation_hours = max(Decimal('0'), r.available_hours - r.stop_hours); r.save(); n += 1
            auto.rollup(km); km.save()
            messages.success(request, f'Operating hours set to available minus stop hours for {n} machine(s). Adjust any machine that was idle.')
            return redirect('kpi_hours', year=year, month=month)
        else:
            clean = {}
            for pk, r in rows.items():
                a, o = request.POST.get(f'a_{pk}', ''), request.POST.get(f'o_{pk}', '')
                posted[pk] = (a, o)
                try:
                    av, op = _dec(a), _dec(o)
                except InvalidOperation:
                    errors.append(f'{r.machine_code}: enter hours as a positive number.'); continue
                if av > 744:
                    errors.append(f'{r.machine_code}: available hours cannot exceed 744 (31 days x 24 h).')
                elif op + r.stop_hours > av:
                    errors.append(f'{r.machine_code}: operating {op} h + stop {r.stop_hours} h is more than available {av} h.')
                else:
                    clean[pk] = (av, op)
            if not errors:
                with transaction.atomic():
                    for pk, (av, op) in clean.items():
                        r = rows[pk]; r.available_hours, r.operation_hours = av, op; r.save()
                    auto.rollup(km); km.save()
                messages.success(request, 'Hours saved. All KPIs for this month are recalculated.')
                return redirect('kpi_hours', year=year, month=month)
    rows, tot = [], None
    if km:
        for r in km.machines.filter(asset__kpi_tracked=True).order_by('division', 'machine_code'):
            v = auto.row_view(r)
            if r.pk in posted:
                v['a_val'], v['o_val'] = posted[r.pk]
            else:
                v['a_val'], v['o_val'] = r.available_hours.normalize() if r.available_hours else '', r.operation_hours.normalize() if r.operation_hours else ''
            rows.append(v)
        _, tot = auto.machine_table(year, month)
    return render(request, 'maintenance/kpi_hours.html', {
        'km': km, 'year': year, 'month': month, 'month_name': svc.MONTH_NAMES[month - 1],
        'rows': rows, 'tot': tot, 'errors': errors, 'missing': missing, 'can_edit': editor,
        'tracked': Asset.objects.filter(kpi_tracked=True).count(),
        'locked': bool(km and km.is_locked), 'days': auto.calendar.monthrange(year, month)[1],
        'untracked_stops': km is not None and km.machines.exclude(asset__kpi_tracked=True).exists()})


@require_access('can_access_reports')
def kpi_machine_setup(request):
    if not can_edit(request.user):
        return _denied(request)
    assets = list(Asset.objects.order_by('location', 'asset_id'))
    if request.method == 'POST':
        n = 0
        for a in assets:
            t = request.POST.get(f't_{a.pk}') == 'on'
            d = request.POST.get(f'd_{a.pk}', '').strip()[:60]
            if t != a.kpi_tracked or (t and d != a.kpi_division):
                a.kpi_tracked, a.kpi_division = t, d if t else a.kpi_division
                a.save(update_fields=['kpi_tracked', 'kpi_division']); n += 1
        messages.success(request, f'Saved. {Asset.objects.filter(kpi_tracked=True).count()} machine(s) are now tracked automatically.')
        return redirect('kpi_machine_setup')
    divisions = sorted({a.kpi_division for a in assets if a.kpi_division}) 
    return render(request, 'maintenance/kpi_setup.html', {'assets': assets, 'divisions': divisions})


@require_access('can_access_reports')
def kpi_print(request):
    today = timezone.localdate()
    try:
        year = int(request.GET.get('year') or today.year)
    except ValueError:
        year = today.year
    mraw = request.GET.get('month', '')
    month = int(mraw) if mraw.isdigit() and _valid_month(int(mraw)) else None
    svc.seed_defaults(year)
    sc = svc.scorecard(year, month)
    mrows, mtot = auto.machine_table(year, month)
    km = KPIMonth.objects.filter(year=year, month=month).first() if month else None
    charts = [_chart(svc.trend(year, m), _target_for(year, m), t, u, hb, w=420, h=110) for m, t, u, hb in (
        ('bd_pct_total', 'Breakdown % of available time', '%', False), ('mtbf_total', 'MTBF (hours)', 'hr', True),
        ('mttr_total', 'MTTR (hours)', 'hr', False), ('pm_compliance', 'PM completion %', '%', True))]
    pm_val = svc.metric_value('pm_compliance', sc['agg']) if sc['months'] else None
    return render(request, 'maintenance/kpi_print.html', {
        'year': year, 'month': month, 'month_name': svc.MONTH_NAMES[month - 1] if month else None,
        'sc': sc, 'mrows': mrows, 'mtot': mtot, 'km': km, 'charts': charts,
        'worst': sorted([r for r in mrows if r['mech'] + r['elec'] > 0], key=lambda r: -(r['mech'] + r['elec']))[:5],
        'supp': svc.supplementary(year, month) if month else None, 'pm_rating': svc.pm_rating(pm_val),
        'avail': svc.metric_value('availability', sc['agg']) if sc['months'] else None,
        'now': timezone.localtime(), 'user_name': _name(request.user), 'cap': svc.SCORE_CAP,
        'periods': len(sc['months'])})
