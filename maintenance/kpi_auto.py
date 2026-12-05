"""
Automatic KPI calculation.

The engineer enters only two numbers per machine and month: available hours and
operating (working) hours.  Everything else is taken from AssetDigit records:

  failures + stop hours (mechanical / electrical)  <- breakdown work requests of the asset
  spare-parts cost                                   <- completed work orders
  PM planned / completed                             <- PM monthly plan

Definitions (SMRP / EN 15341):
  stop hours   = downtime of Full / Partial breakdowns
  availability = (available - stop hours) / available
  MTBF         = (available - stop hours) / failures
  MTTR         = stop hours / failures
"""
import calendar
from decimal import Decimal

from django.db import transaction

from .kpi_service import ELEC_ALARMS, _f, suggest_from_cmms
from .models import Asset, KPIMachineMonth, KPIMonth, WorkRequest

D = lambda x: Decimal(str(round(float(x or 0), 2)))


def cmms_stops(year, month):
    """{asset_pk: {...}} from breakdown requests; also the requests lacking downtime hours."""
    out, missing = {}, []
    qs = WorkRequest.objects.filter(breakdown_time__year=year, breakdown_time__month=month,
                                    breakdown_type__in=['Full Breakdown', 'Partial Breakdown'],
                                    asset__isnull=False)
    for w in qs:
        d = out.setdefault(w.asset_id, {'mech_h': 0.0, 'elec_h': 0.0, 'mech_n': 0, 'elec_n': 0})
        k = 'elec' if w.alarm_type in ELEC_ALARMS else 'mech'
        d[k + '_h'] += _f(w.downtime_hours)
        d[k + '_n'] += 1
        if w.downtime_hours is None:
            missing.append(w)
    return out, missing


def rollup(km):
    rows = list(km.machines.all())
    if rows:
        km.available_hours = sum(r.available_hours for r in rows)
        km.operation_hours = sum(r.operation_hours for r in rows)
        km.elec_bd_hours = sum(r.elec_hours for r in rows)
        km.mech_bd_hours = sum(r.mech_hours for r in rows)
        km.elec_failures = sum(r.elec_failures for r in rows)
        km.mech_failures = sum(r.mech_failures for r in rows)
        km.other_failures = 0


@transaction.atomic
def sync_month(year, month, user=None):
    """Create/refresh machine rows from the CMMS and roll the totals up. Returns (km, missing)."""
    km, _ = KPIMonth.objects.get_or_create(year=year, month=month, defaults={'entered_by': user})
    if km.is_locked:
        return km, []
    stops, missing = cmms_stops(year, month)
    for a in Asset.objects.filter(kpi_tracked=True):
        r, _ = KPIMachineMonth.objects.get_or_create(
            kpi_month=km, machine_code=a.asset_id,
            defaults={'division': a.kpi_division, 'machine_name': a.name, 'asset': a})
        s = stops.get(a.pk, {})
        r.division, r.machine_name, r.asset = a.kpi_division or r.division, a.name, a
        r.mech_hours, r.elec_hours = D(s.get('mech_h')), D(s.get('elec_h'))
        r.mech_failures, r.elec_failures = s.get('mech_n', 0), s.get('elec_n', 0)
        r.save()
    rollup(km)
    sg = suggest_from_cmms(year, month)
    if sg.get('spare_parts_cost'):
        km.spare_parts_cost = D(sg['spare_parts_cost'])
    if sg.get('info_pm_plan'):
        km.pm_planned, km.pm_actual = sg['pm_planned'], sg['pm_actual']
    km.entered_by = km.entered_by or user
    km.save()
    return km, [w for w in missing if w.asset.kpi_tracked]


def machine_metrics(avail, op, stop, fails):
    avail, op, stop = _f(avail), _f(op), _f(stop)
    up = avail - stop
    return {
        'stop': round(stop, 2),
        'availability': round(up / avail * 100, 1) if avail else None,
        'utilisation': round(op / avail * 100, 1) if avail else None,
        'idle': round(avail - stop - op, 2) if avail else None,
        'mtbf': round(up / fails, 1) if fails and avail else None,
        'mttr': round(stop / fails, 2) if fails else None,
    }


def row_view(r):
    m = machine_metrics(r.available_hours, r.operation_hours, r.stop_hours, r.failures)
    m.update(row=r, failures=r.failures, over=_f(r.operation_hours) + _f(r.stop_hours) > _f(r.available_hours) + 1e-9)
    return m


def machine_table(year, month=None):
    """Per-machine figures for a month, or year-to-date summed per machine."""
    qs = KPIMachineMonth.objects.filter(kpi_month__year=year)
    if month:
        qs = qs.filter(kpi_month__month=month)
    acc = {}
    for r in qs.order_by('division', 'machine_code'):
        a = acc.setdefault(r.machine_code, {'division': r.division, 'code': r.machine_code, 'name': r.machine_name,
                                             'avail': 0.0, 'op': 0.0, 'mech': 0.0, 'elec': 0.0, 'fails': 0})
        a['avail'] += _f(r.available_hours); a['op'] += _f(r.operation_hours)
        a['mech'] += _f(r.mech_hours); a['elec'] += _f(r.elec_hours); a['fails'] += r.failures
    rows = []
    for a in acc.values():
        a.update(machine_metrics(a['avail'], a['op'], a['mech'] + a['elec'], a['fails']))
        rows.append(a)
    rows.sort(key=lambda x: (x['division'] or '~', x['code']))
    tot = {k: sum(r[k] for r in rows) for k in ('avail', 'op', 'mech', 'elec', 'fails')}
    tot.update(machine_metrics(tot['avail'], tot['op'], tot['mech'] + tot['elec'], tot['fails']))
    return rows, tot


def default_hours(year, month, per_day):
    return Decimal(str(per_day)) * calendar.monthrange(year, month)[1]
