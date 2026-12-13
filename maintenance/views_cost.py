import io
from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.safestring import mark_safe

from . import cost_service as cs
from .decorators import require_access
from .models import Asset, ConsumptionEntry, CostProfile, PoolEntry, UtilityPrice

D0 = Decimal('0')
MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October',
          'November', 'December']


def can_write(user):
    p = getattr(user, 'profile', None)
    return bool(user.is_staff or (p and p.can_access_costs and p.role != 'viewer'))


def _dec(v, default=None):
    v = (v or '').strip().replace(',', '')
    if v == '':
        return default
    try:
        x = Decimal(v)
    except InvalidOperation:
        return default
    return x if x >= 0 else default


def _ym(request):
    t = timezone.localdate()
    try:
        y, m = int(request.GET.get('y', t.year)), int(request.GET.get('m', t.month))
        if not (2000 <= y <= 2100 and 1 <= m <= 12):
            raise ValueError
    except ValueError:
        y, m = t.year, t.month
    return y, m


def _period(request):
    """mode month | ytd | last12 -> (start, end, label, y, m, mode)"""
    y, m = _ym(request)
    mode = request.GET.get('mode', 'month')
    end = cs.first(y, m)
    if mode == 'ytd':
        start, label = cs.first(y, 1), f'January - {MONTHS[m - 1]} {y}'
    elif mode == 'last12':
        start, label = cs.add_months(end, -11), f'{MONTHS[cs.add_months(end, -11).month - 1]} {cs.add_months(end, -11).year} - {MONTHS[m - 1]} {y}'
    else:
        mode, start, label = 'month', end, f'{MONTHS[m - 1]} {y}'
    return start, end, label, y, m, mode


def _ctx(request, tab, **extra):
    extra.update(tab=tab, can_write=can_write(request.user))
    return extra


def _nav(y, m):
    prev, nxt = cs.add_months(cs.first(y, m), -1), cs.add_months(cs.first(y, m), 1)
    return {'prev': prev, 'next': nxt, 'years': range(date.today().year - 4, date.today().year + 2), 'months': list(enumerate(MONTHS, 1))}


@require_access('can_access_costs')
def cost_report(request):
    start, end, label, y, m, mode = _period(request)
    data = cs.compute_range(start, end)
    single = cs.compute_month(end) if mode == 'month' else None
    t = data['totals']
    for r in data['rows']:
        r['share'] = (r['total'] / t['total'] * 100) if t['total'] else D0
    return render(request, 'maintenance/cost_report.html', _ctx(
        request, 'report', d=data, t=t, label=label, y=y, m=m, mode=mode, single=single, nav=_nav(y, m),
        per_hour=(t['total'] / t['hours']) if t['hours'] else None, no_profiles=not data['rows'],
        qs=f'y={y}&m={m}&mode={mode}'))


@require_access('can_access_costs')
def cost_print(request):
    start, end, label, y, m, mode = _period(request)
    data = cs.compute_range(start, end)
    t = data['totals']
    for r in data['rows']:
        r['share'] = (r['total'] / t['total'] * 100) if t['total'] else D0
    single = cs.compute_month(end) if mode == 'month' else None
    prices = [cs.price_for(x) for x in data['months']]
    return render(request, 'maintenance/cost_print.html', {
        'd': data, 't': t, 'label': label, 'single': single, 'now': timezone.localtime(),
        'user_name': request.user.get_full_name() or request.user.username,
        'per_hour': (t['total'] / t['hours']) if t['hours'] else None,
        'prices': [{'month': x, 'p': cs.price_for(x)[0]} for x in data['months']][:12]})


@require_access('can_access_costs')
def cost_entry(request):
    y, m = _ym(request)
    month = cs.first(y, m)
    if request.method == 'POST' and can_write(request.user):
        P = request.POST
        e, w, g = _dec(P.get('elec')), _dec(P.get('water')), _dec(P.get('gas'))
        if e is not None or w is not None or g is not None:
            UtilityPrice.objects.update_or_create(month=month, defaults={
                'elec_per_kwh': e or D0, 'water_per_m3': w or D0, 'gas_per_m3': g or D0, 'note': (P.get('pnote') or '')[:200]})
        def pool(kind, group, val):
            if val is None:
                PoolEntry.objects.filter(month=month, kind=kind, group=group).delete()
            else:
                PoolEntry.objects.update_or_create(month=month, kind=kind, group=group, defaults={'total': val})
        pool('air_kwh', '', _dec(P.get('air_kwh')))
        pool('elec_bill', '', _dec(P.get('elec_bill')))
        for gi, gname in enumerate(sorted({c.gas_group for c in CostProfile.objects.filter(is_active=True) if c.gas_group})):
            pool('gas', gname, _dec(P.get(f'gas_pool_{gi}')))
        for cp in CostProfile.objects.filter(is_active=True):
            f = {k: _dec(P.get(f'{k}_{cp.asset_id}')) for k in ('kwh_meter', 'water_m3', 'gas_m3', 'run_hours', 'production_qty')}
            if all(v is None for v in f.values()):
                ConsumptionEntry.objects.filter(asset=cp.asset, month=month).delete()
            else:
                ConsumptionEntry.objects.update_or_create(asset=cp.asset, month=month, defaults=f)
        messages.success(request, f'Saved {MONTHS[m - 1]} {y}.')
        return redirect(f'/costs/entry/?y={y}&m={m}')
    price, exact = cs.price_for(month)
    pools = {(p.kind, p.group): p.total for p in PoolEntry.objects.filter(month=month)}
    ents = {e.asset_id: e for e in ConsumptionEntry.objects.filter(month=month)}
    profiles = list(CostProfile.objects.filter(is_active=True).select_related('asset'))
    calc = {r['asset'].pk: r for r in cs.compute_month(month)['rows']}
    rows = []
    for cp in profiles:
        rows.append({'cp': cp, 'e': ents.get(cp.asset_id), 'hours': calc[cp.asset_id]['hours'],
                     'est': calc[cp.asset_id]['kwh'] if calc[cp.asset_id]['kwh_src'] == 'E' else None})
    groups = sorted({c.gas_group for c in profiles if c.gas_group})
    return render(request, 'maintenance/cost_entry.html', _ctx(
        request, 'entry', y=y, m=m, month=month, nav=_nav(y, m), price=price, exact=exact, rows=rows,
        air=pools.get(('air_kwh', '')), bill=pools.get(('elec_bill', '')),
        gases=[{'i': i, 'name': g, 'total': pools.get(('gas', g))} for i, g in enumerate(groups)],
        no_profiles=not profiles, pnote=getattr(UtilityPrice.objects.filter(month=month).first(), 'note', '')))


@require_access('can_access_costs')
def cost_setup(request):
    if request.method == 'POST' and can_write(request.user):
        P = request.POST
        for a in Asset.objects.all():
            if not P.get(f'seen_{a.pk}'):
                continue                                   # not on screen (filtered out): leave untouched
            inc = P.get(f'inc_{a.pk}')
            f = {'rated_kw': _dec(P.get(f'kw_{a.pk}'), D0), 'air_share': _dec(P.get(f'air_{a.pk}'), D0),
                 'gas_group': (P.get(f'gas_{a.pk}') or '').strip()[:60], 'output_unit': (P.get(f'unit_{a.pk}') or '').strip()[:20]}
            lf = _dec(P.get(f'lf_{a.pk}'), Decimal('0.70'))
            f['load_factor'] = min(max(lf, Decimal('0.10')), Decimal('1.00'))
            if inc:
                CostProfile.objects.update_or_create(asset=a, defaults={**f, 'is_active': True})
            else:
                CostProfile.objects.filter(asset=a).update(is_active=False)
        messages.success(request, 'Machine settings saved.')
        return redirect('cost_setup')
    q = (request.GET.get('q') or '').strip().lower()
    profs = {c.asset_id: c for c in CostProfile.objects.all()}
    rows = []
    for a in Asset.objects.all().order_by('location', 'name'):
        if q and q not in (a.name + a.asset_id + a.location).lower():
            continue
        c = profs.get(a.pk)
        rows.append({'a': a, 'c': c, 'on': bool(c and c.is_active)})
    return render(request, 'maintenance/cost_setup.html', _ctx(request, 'setup', rows=rows, q=q,
                                                               n_on=sum(1 for r in rows if r['on'])))


def _bars(trend):
    """Small inline SVG: utilities and maintenance per month."""
    vals = [(t['month'], (t['row']['utilities'] if t['row'] else D0), (t['row']['maintenance'] if t['row'] else D0)) for t in trend]
    mx = max([float(u + mt) for _, u, mt in vals] + [1.0])
    W, H, pad, bw = 640, 200, 28, 30
    step = (W - pad * 2) / max(len(vals), 1)
    out = [f'<svg viewBox="0 0 {W} {H + 34}" width="100%" role="img" aria-label="Monthly cost">']
    for i, (mth, u, mt) in enumerate(vals):
        x = pad + i * step + (step - bw) / 2
        hu, hm = float(u) / mx * H, float(mt) / mx * H
        out.append(f'<rect x="{x:.1f}" y="{H - hu - hm:.1f}" width="{bw}" height="{hm:.1f}" fill="#d97706"/>')
        out.append(f'<rect x="{x:.1f}" y="{H - hu:.1f}" width="{bw}" height="{hu:.1f}" fill="#1e3a5f"/>')
        out.append(f'<text x="{x + bw / 2:.1f}" y="{H + 14}" font-size="10" text-anchor="middle" fill="#64748b">{mth:%b}</text>')
        out.append(f'<text x="{x + bw / 2:.1f}" y="{H + 26}" font-size="9" text-anchor="middle" fill="#94a3b8">{str(mth.year)[2:]}</text>')
    out.append(f'<line x1="{pad}" y1="{H}" x2="{W - pad}" y2="{H}" stroke="#cbd5e1"/></svg>')
    return mark_safe(''.join(out))


@require_access('can_access_costs')
def cost_machine(request, pk):
    a = get_object_or_404(Asset, pk=pk)
    y, m = _ym(request)
    trend = cs.machine_trend(a, cs.first(y, m), 12)
    tot = {k: sum((t['row'][k] for t in trend if t['row']), D0) for k in ('kwh', 'utilities', 'maintenance', 'total', 'hours')}
    ctx = {'a': a, 'trend': trend, 'tot': tot, 'y': y, 'm': m, 'chart': _bars(trend), 'nav': _nav(y, m),
           'has_profile': hasattr(a, 'cost_profile'), 'now': timezone.localtime(),
           'user_name': request.user.get_full_name() or request.user.username,
           'per_hour': (tot['total'] / tot['hours']) if tot['hours'] else None}
    if request.GET.get('print'):
        return render(request, 'maintenance/cost_machine_print.html', ctx)
    return render(request, 'maintenance/cost_machine.html', _ctx(request, 'report', **ctx))


@require_access('can_access_costs')
def cost_export(request):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    start, end, label, *_ = _period(request)
    d = cs.compute_range(start, end)
    wb = Workbook()
    ws = wb.active
    ws.title = 'Running cost'
    ws.append([f'Machine running cost - {label}'])
    ws['A1'].font = Font(bold=True, size=13)
    hdr = ['Code', 'Machine', 'Area', 'Run hours', 'kWh (machine)', 'kWh (air)', 'Energy EGP', 'Water EGP', 'Air EGP', 'Gas EGP',
           'Utilities EGP', 'Maintenance EGP', 'Total EGP', 'EGP / hour', 'Production', 'Unit', 'EGP / unit']
    ws.append(hdr)
    for c in ws[2]:
        c.font = Font(bold=True, color='FFFFFF')
        c.fill = PatternFill('solid', fgColor='1E3A5F')
        c.alignment = Alignment(wrap_text=True, vertical='center')
    for r in d['rows']:
        ws.append([r['asset'].asset_id, r['asset'].name, r['asset'].location, float(r['hours']), float(r['kwh']), float(r['air_kwh']),
                   float(r['kwh_cost']), float(r['water_cost']), float(r['air_cost']), float(r['gas_cost']), float(r['utilities']),
                   float(r['maintenance']), float(r['total']), float(r['per_hour']) if r['per_hour'] else None,
                   float(r['production']) if r['production'] is not None else None, r['cp'].output_unit,
                   float(r['per_unit']) if r['per_unit'] else None])
    n = len(d['rows']) + 2
    ws.append(['', 'TOTAL', ''] + [f'=SUM({c}3:{c}{n})' for c in 'DEFGHIJKLM'])
    for c in ws[n + 1]:
        c.font = Font(bold=True)
    for col, w in zip('ABCDEFGHIJKLMNOPQ', (12, 28, 16, 10, 12, 12, 13, 12, 12, 12, 13, 15, 13, 11, 12, 8, 11)):
        ws.column_dimensions[col].width = w
    for row in ws.iter_rows(min_row=3, max_row=n + 1, min_col=4, max_col=17):
        for c in row:
            c.number_format = '#,##0.00' if c.column in (14, 17) else '#,##0'
    ws.freeze_panes = 'C3'
    buf = io.BytesIO()
    wb.save(buf)
    resp = HttpResponse(buf.getvalue(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    resp['Content-Disposition'] = f'attachment; filename="Running cost {label}.xlsx"'.replace(' - ', ' to ')
    return resp


def _cmp_params(g, base):
    d = lambda k, dv: _dec(g.get(k), dv)
    return {'old_energy': d('old_energy', base['old_energy']), 'old_other': d('old_other', base['old_other']),
            'old_maint': d('old_maint', base['old_maint']), 'growth_pct': d('growth_pct', D0), 'life': d('life', Decimal(10)) or Decimal(10),
            'discount_pct': d('discount_pct', D0), 'new_price': d('new_price', D0), 'salvage': d('salvage', D0),
            'new_kw': d('new_kw', D0), 'load': d('load', Decimal('0.7')), 'hours': d('hours', base['hours']),
            'elec_price': d('elec_price', base['elec_price']), 'new_other': d('new_other', base['old_other']),
            'new_maint': d('new_maint', D0)}


@require_access('can_access_costs')
def cost_compare(request):
    g = request.GET
    asset = Asset.objects.filter(pk=g.get('asset') or 0).first()
    y, m = _ym(request)
    end = cs.first(y, m)
    base = {'old_energy': D0, 'old_other': D0, 'old_maint': D0, 'hours': Decimal(4000), 'elec_price': cs.price_for(end)[0]['elec']}
    fig = cs.annual_figures(asset, end) if asset else None
    if fig:
        base.update(old_energy=cs.q2(fig['energy']), old_other=cs.q2(fig['water_gas']), old_maint=cs.q2(fig['maintenance']),
                    hours=cs.q2(fig['hours']) or Decimal(4000))
    p = _cmp_params(g, base)
    res = None
    if g.get('go'):
        if g.get('new_maint', '') == '' and p['new_price']:
            p['new_maint'] = cs.q2(p['new_price'] * Decimal('0.03'))
        res = cs.compare(p)
    ctx = {'asset': asset, 'assets': Asset.objects.all().order_by('location', 'name'), 'p': p, 'res': res, 'fig': fig,
           'g': g, 'y': y, 'm': m, 'now': timezone.localtime(), 'user_name': request.user.get_full_name() or request.user.username,
           'qs': request.META.get('QUERY_STRING', '')}
    if g.get('print') and res:
        return render(request, 'maintenance/cost_compare_print.html', ctx)
    return render(request, 'maintenance/cost_compare.html', _ctx(request, 'compare', **ctx))
