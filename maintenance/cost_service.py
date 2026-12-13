"""Running cost of machines: energy + water + compressed air (as kWh) + gas + maintenance.

Rules (kept simple and printed on every report):
  Electricity  metered kWh if typed in, otherwise rated kW x running hours x load factor (estimate).
  Water        m3 typed in per machine.
  Air          compressors' monthly kWh split by each machine's air share, priced at the electricity price.
  Gas          machine's own m3 if typed in, otherwise what is left of its gas meter split by running hours.
  Maintenance  parts + labour of work orders completed in the month (from the CMMS).
"""
import calendar
from collections import OrderedDict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Sum

from .models import (ConsumptionEntry, CostProfile, KPIMachineMonth, PoolEntry, UtilityPrice, WorkOrder)

D0 = Decimal('0')
D2 = Decimal('0.01')


def q2(x):
    return Decimal(x).quantize(D2, rounding=ROUND_HALF_UP)


def first(y, m):
    return date(int(y), int(m), 1)


def add_months(d, n):
    i = d.year * 12 + d.month - 1 + n
    return date(i // 12, i % 12 + 1, 1)


def months_between(start, end):
    out, d = [], start
    while d <= end:
        out.append(d)
        d = add_months(d, 1)
    return out


def price_for(month):
    """(UtilityPrice-like dict, is_exact).  Falls back to the latest earlier month."""
    p = UtilityPrice.objects.filter(month__lte=month).order_by('-month').first()
    if not p:
        return {'elec': D0, 'water': D0, 'gas': D0, 'month': None}, False
    return ({'elec': p.elec_per_kwh, 'water': p.water_per_m3, 'gas': p.gas_per_m3, 'month': p.month},
            p.month == month)


def _hours(asset_id, month, override):
    if override is not None:
        return override
    r = KPIMachineMonth.objects.filter(asset_id=asset_id, kpi_month__year=month.year,
                                       kpi_month__month=month.month).aggregate(h=Sum('operation_hours'))['h']
    return r or D0


def _maintenance(asset_id, month):
    last = date(month.year, month.month, calendar.monthrange(month.year, month.month)[1])
    agg = WorkOrder.objects.filter(asset_id=asset_id, status='Completed', completed_date__gte=month,
                                   completed_date__lte=last).aggregate(p=Sum('parts_cost'), l=Sum('labor_cost'))
    return agg['p'] or D0, agg['l'] or D0


def compute_month(month):
    """One row per active machine plus reconciliation, for one month."""
    price, exact = price_for(month)
    profiles = list(CostProfile.objects.filter(is_active=True).select_related('asset'))
    entries = {e.asset_id: e for e in ConsumptionEntry.objects.filter(month=month)}
    pools = {(p.kind, p.group): p.total for p in PoolEntry.objects.filter(month=month)}
    rows = OrderedDict()
    for cp in profiles:
        e = entries.get(cp.asset_id)
        hours = _hours(cp.asset_id, month, e.run_hours if e else None)
        r = {'asset': cp.asset, 'cp': cp, 'hours': hours, 'warn': []}
        # electricity
        if e and e.kwh_meter is not None:
            r['kwh'], r['kwh_src'] = e.kwh_meter, 'M'
        else:
            r['kwh'], r['kwh_src'] = (cp.rated_kw * hours * cp.load_factor), 'E'
            if hours and not cp.rated_kw:
                r['warn'].append('no rated kW')
        r['water'] = (e.water_m3 if e and e.water_m3 is not None else D0)
        r['gas_direct'] = e.gas_m3 if e and e.gas_m3 is not None else None
        r['production'] = e.production_qty if e and e.production_qty is not None else None
        r['air_kwh'] = D0
        r['gas'] = D0
        r['gas_src'] = ''
        rows[cp.asset_id] = r
    recon = {'air_pool': D0, 'air_alloc': D0, 'gas': [], 'elec_bill': pools.get(('elec_bill', ''))}
    # compressed air
    air_pool = pools.get(('air_kwh', ''), D0)
    weights = {i: r['cp'].air_share for i, r in rows.items() if r['cp'].air_share and r['cp'].air_share > 0}
    wsum = sum(weights.values(), D0)
    recon['air_pool'] = air_pool
    if air_pool and wsum:
        for i, w in weights.items():
            rows[i]['air_kwh'] = air_pool * w / wsum
            recon['air_alloc'] += rows[i]['air_kwh']
    # gas
    groups = sorted({r['cp'].gas_group for r in rows.values() if r['cp'].gas_group})
    for g in groups:
        members = [r for r in rows.values() if r['cp'].gas_group == g]
        pool = pools.get(('gas', g), D0)
        direct = sum((r['gas_direct'] for r in members if r['gas_direct'] is not None), D0)
        left = max(pool - direct, D0)
        rest = [r for r in members if r['gas_direct'] is None]
        hsum = sum((r['hours'] for r in rest), D0)
        alloc = D0
        for r in members:
            if r['gas_direct'] is not None:
                r['gas'], r['gas_src'] = r['gas_direct'], 'M'
                alloc += r['gas']
        for r in rest:
            if hsum:
                r['gas'], r['gas_src'] = left * r['hours'] / hsum, 'A'
                alloc += r['gas']
        recon['gas'].append({'group': g, 'pool': pool, 'allocated': alloc, 'over': (direct > pool and pool > 0)})
    for r in rows.values():                                   # gas typed in for a machine without a group
        if not r['cp'].gas_group and r['gas_direct'] is not None:
            r['gas'], r['gas_src'] = r['gas_direct'], 'M'
    # money
    tot = {k: D0 for k in ('kwh', 'kwh_cost', 'water', 'water_cost', 'air_kwh', 'air_cost', 'gas', 'gas_cost',
                           'utilities', 'parts', 'labour', 'maintenance', 'total', 'hours')}
    tot['production'] = D0
    for i, r in rows.items():
        r['kwh_cost'] = r['kwh'] * price['elec']
        r['water_cost'] = r['water'] * price['water']
        r['air_cost'] = r['air_kwh'] * price['elec']
        r['gas_cost'] = r['gas'] * price['gas']
        r['utilities'] = r['kwh_cost'] + r['water_cost'] + r['air_cost'] + r['gas_cost']
        r['parts'], r['labour'] = _maintenance(i, month)
        r['maintenance'] = r['parts'] + r['labour']
        r['total'] = r['utilities'] + r['maintenance']
        for k in tot:
            if k in r and k != 'production':
                tot[k] += r[k] or D0
        if r['production']:
            tot['production'] += r['production']
    for r in rows.values():
        _ratios(r)
    recon['elec_allocated'] = tot['kwh'] + tot['air_kwh']
    return {'month': month, 'rows': list(rows.values()), 'totals': tot, 'price': price, 'price_exact': exact,
            'recon': recon}


def _ratios(r):
    r['per_hour'] = (r['total'] / r['hours']) if r['hours'] else None
    r['per_unit'] = (r['total'] / r['production']) if r['production'] else None


def compute_range(start, end):
    """Sum of the months start..end (each month at its own prices), one row per machine."""
    agg = OrderedDict()
    tot = None
    months = months_between(start, end)
    recs = []
    for m in months:
        c = compute_month(m)
        recs.append(c)
        for r in c['rows']:
            a = agg.get(r['asset'].pk)
            if not a:
                a = agg[r['asset'].pk] = {'asset': r['asset'], 'cp': r['cp'], 'production': D0, 'has_prod': False,
                                          'warn': [], 'kwh_src': set(), 'gas_src': set()}
                for k in ('hours', 'kwh', 'kwh_cost', 'water', 'water_cost', 'air_kwh', 'air_cost', 'gas', 'gas_cost',
                          'utilities', 'parts', 'labour', 'maintenance', 'total'):
                    a[k] = D0
            for k in ('hours', 'kwh', 'kwh_cost', 'water', 'water_cost', 'air_kwh', 'air_cost', 'gas', 'gas_cost',
                      'utilities', 'parts', 'labour', 'maintenance', 'total'):
                a[k] += r[k]
            if r['production'] is not None:
                a['production'] += r['production']
                a['has_prod'] = True
            a['kwh_src'].add(r['kwh_src'])
            if r['gas_src']:
                a['gas_src'].add(r['gas_src'])
    rows = list(agg.values())
    tot = {k: sum((r[k] for r in rows), D0) for k in ('hours', 'kwh', 'kwh_cost', 'water', 'water_cost', 'air_kwh',
                                                        'air_cost', 'gas', 'gas_cost', 'utilities', 'parts', 'labour',
                                                        'maintenance', 'total', 'production')}
    for r in rows:
        r['production'] = r['production'] if r['has_prod'] else None
        _ratios(r)
        r['kwh_src'] = ''.join(sorted(r['kwh_src']))
        r['gas_src'] = ''.join(sorted(r['gas_src']))
    rows.sort(key=lambda r: r['total'], reverse=True)
    return {'start': start, 'end': end, 'months': months, 'rows': rows, 'totals': tot, 'monthly': recs,
            'missing_prices': [m for m in months if price_for(m)[0]['month'] is None]}


def machine_trend(asset, end, n=12):
    start = add_months(end, -(n - 1))
    out = []
    for m in months_between(start, end):
        c = compute_month(m)
        row = next((r for r in c['rows'] if r['asset'].pk == asset.pk), None)
        out.append({'month': m, 'row': row})
    return out


def annual_figures(asset, end, n=12):
    """Average annual cost of a machine over the last n months that have data (for replace-or-keep)."""
    trend = [t for t in machine_trend(asset, end, n) if t['row'] and (t['row']['total'] or t['row']['hours'])]
    if not trend:
        return None
    k = Decimal(12) / Decimal(len(trend))
    pick = lambda key: sum((t['row'][key] for t in trend), D0) * k
    return {'months': len(trend), 'hours': pick('hours'), 'energy': pick('kwh_cost') + pick('air_cost'),
            'water_gas': pick('water_cost') + pick('gas_cost'), 'maintenance': pick('maintenance'),
            'kwh': pick('kwh') + pick('air_kwh'), 'total': pick('total')}


def compare(p):
    """Replace-or-keep.  p holds Decimals: old_energy, old_other, old_maint, growth_pct, life, discount_pct,
    new_price, salvage, new_kw, load, hours, elec_price, new_other, new_maint."""
    life = int(p['life'])
    r = p['discount_pct'] / Decimal(100)
    g = p['growth_pct'] / Decimal(100)
    new_energy = p['new_kw'] * p['load'] * p['hours'] * p['elec_price']
    old_year = p['old_energy'] + p['old_other'] + p['old_maint']
    new_year = new_energy + p['new_other'] + p['new_maint']
    invest = p['new_price'] - p['salvage']
    keep_tco = replace_tco = D0
    rows = []
    cum_keep, cum_repl = D0, invest
    for t in range(1, life + 1):
        f = (Decimal(1) + r) ** t
        old_t = (p['old_energy'] + p['old_other'] + p['old_maint'] * (Decimal(1) + g) ** (t - 1))
        k, n = old_t / f, new_year / f
        keep_tco += k
        replace_tco += n
        cum_keep += old_t
        cum_repl += new_year
        rows.append({'year': t, 'keep': old_t, 'replace': new_year, 'cum_keep': cum_keep, 'cum_replace': cum_repl})
    replace_tco += invest
    saving = old_year - new_year
    payback = (invest / saving) if saving > 0 and invest > 0 else (D0 if saving > 0 else None)
    return {'old_year': old_year, 'new_year': new_year, 'new_energy': new_energy, 'saving_year': saving, 'payback_beyond_life': bool(payback is not None and payback > life),
            'invest': invest, 'payback': payback, 'keep_tco': keep_tco, 'replace_tco': replace_tco,
            'gain': keep_tco - replace_tco, 'gain_abs': abs(keep_tco - replace_tco), 'rows': rows, 'life': life}
