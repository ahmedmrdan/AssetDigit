"""
KPI engine for the Engineering department scorecard.

Formulas follow the department workbook (KPIs_EESA / Objective) and SMRP practice:
  * Ratios for a period are computed from SUMMED raw inputs (never an average of
    monthly percentages), so a year-to-date figure is always statistically sound.
  * Lower-is-better score = target / actual x 100;  higher-is-better = actual / target x 100.
  * Status: >= 100 Met, >= 80 Near, else Missed (same bands as the workbook dashboard).
"""
from datetime import date
from decimal import Decimal

from django.db.models import Sum, Count, Avg, F

from .models import KPIMonth, KPIMachineMonth, KPIObjective, KPITarget

MONTH_NAMES = KPIMonth.MONTHS
SCORE_CAP = 120          # a single KPI can contribute at most 120 % (stops one big win hiding misses)

RAW_FIELDS = ['available_hours', 'operation_hours', 'mech_bd_hours', 'elec_bd_hours',
              'mech_failures', 'elec_failures', 'other_failures',
              'spare_parts_cost', 'consumable_cost', 'production_tons',
              'pm_planned', 'pm_actual']


def _f(x):
    return float(x or 0)


def _div(a, b, k=1.0):
    return (a / b * k) if b else None


# ── metric catalogue: key -> (function(agg), decimals) ─────────────────────
def _bd(a):  return a['mech_bd_hours'] + a['elec_bd_hours']
def _fl(a):  return a['mech_failures'] + a['elec_failures'] + a['other_failures']

METRICS = {
    'bd_pct_mech':   (lambda a: _div(a['mech_bd_hours'], a['available_hours'], 100), 2),
    'bd_pct_elec':   (lambda a: _div(a['elec_bd_hours'], a['available_hours'], 100), 2),
    'bd_pct_total':  (lambda a: _div(_bd(a), a['available_hours'], 100), 2),
    'bd_pct_op':     (lambda a: _div(_bd(a), a['operation_hours'], 100), 2),
    'bd_hrs_mech':   (lambda a: _div(a['mech_bd_hours'], a['_months']), 2),
    'bd_hrs_elec':   (lambda a: _div(a['elec_bd_hours'], a['_months']), 2),
    'bd_hrs_total':  (lambda a: _div(_bd(a), a['_months']), 2),
    'mttr_mech':     (lambda a: _div(a['_split']['mech_bd_hours'], a['_split']['mech_failures']), 2),
    'mttr_elec':     (lambda a: _div(a['_split']['elec_bd_hours'], a['_split']['elec_failures']), 2),
    'mttr_total':    (lambda a: _div(_bd(a), _fl(a)), 2),
    'mtbf_mech':     (lambda a: _div(a['_split']['available_hours'] - a['_split']['mech_bd_hours'], a['_split']['mech_failures']), 1),
    'mtbf_elec':     (lambda a: _div(a['_split']['available_hours'] - a['_split']['elec_bd_hours'], a['_split']['elec_failures']), 1),
    'mtbf_total':    (lambda a: _div(a['available_hours'] - _bd(a), _fl(a)), 1),
    'cost_parts_ton':(lambda a: _div(a['spare_parts_cost'], a['production_tons']), 2),
    'cost_cons_ton': (lambda a: _div(a['consumable_cost'], a['production_tons']), 2),
    'pm_compliance': (lambda a: _div(a['pm_actual'], a['pm_planned'], 100), 1),
    # supplementary (not in the 2026 objective sheet, standard SMRP indicators)
    'availability':  (lambda a: (100 - _div(_bd(a), a['available_hours'], 100)) if a['available_hours'] else None, 2),
    'utilisation':   (lambda a: _div(a['operation_hours'], a['available_hours'], 100), 1),
    'failures':      (lambda a: _fl(a), 0),
}

# ── default objectives = the 15 lines of the department "Objective" sheet ──
# (no, objective, name, metric, unit, direction, weight, target2026, std ref)
DEFAULTS = [
 (1, 'Reduce machine unplanned downtime due to machine failures (available time)',
     'Down time % (Mech. stop hr / available time)', 'bd_pct_mech', '%', 'lower', 5, 0.5, 'SMRP 1.5 / ISO 55001 9.1'),
 (1, None, 'Down time % (Elec. stop hr / available time)', 'bd_pct_elec', '%', 'lower', 5, 0.4, 'SMRP 1.5'),
 (1, None, 'Down time % (Elec. + Mech. stop hr / available time)', 'bd_pct_total', '%', 'lower', 5, 0.9, 'SMRP 1.5'),
 (2, 'Reduce machine unplanned downtime due to machine failures',
     'Down time (Mech. stop hr)', 'bd_hrs_mech', 'hr', 'lower', 5, 80, 'ISO 9001 6.2'),
 (2, None, 'Down time (Elec. stop hr)', 'bd_hrs_elec', 'hr', 'lower', 5, 55, 'ISO 9001 6.2'),
 (2, None, 'Down time (Elec. + Mech. stop hr)', 'bd_hrs_total', 'hr', 'lower', 5, 135, 'ISO 9001 6.2'),
 (3, 'Reduce Mean Time To Repair (MTTR)',
     'MTTR (Mech. stop / no. of failures)', 'mttr_mech', 'hr', 'lower', 5, 1.4, 'SMRP 5.4.1'),
 (3, None, 'MTTR (Elec. stop / no. of failures)', 'mttr_elec', 'hr', 'lower', 5, 1.1, 'SMRP 5.4.1'),
 (3, None, 'MTTR (Mech. + Elec. stop / no. of failures)', 'mttr_total', 'hr', 'lower', 5, 1.25, 'SMRP 5.4.1'),
 (4, 'Increase Mean Time Between Failures (MTBF) to available time',
     'MTBF (available - Mech. stop / Mech. failures)', 'mtbf_mech', 'hr', 'higher', 5, 160, 'SMRP 5.4.2'),
 (4, None, 'MTBF (available - Elec. stop / Elec. failures)', 'mtbf_elec', 'hr', 'higher', 5, 200, 'SMRP 5.4.2'),
 (4, None, 'MTBF (available - total stop / total failures)', 'mtbf_total', 'hr', 'higher', 5, 180, 'SMRP 5.4.2'),
 (5, 'Optimise maintenance cost: decrease spare-parts cost per ton produced',
     'Spare-parts cost per production ton', 'cost_parts_ton', '$/t', 'lower', 5, 8, 'SMRP 3.5 / ISO 55001 6.2'),
 (5, None, 'Consumable parts cost per production ton', 'cost_cons_ton', '$/t', 'lower', 5, 1.5, 'SMRP 3.5'),
 (6, 'Completion of planned preventive maintenance',
     'PM implemented (actual / planned)', 'pm_compliance', '%', 'higher', 30, 100, 'SMRP 5.4.17 (PM compliance)'),
]

PM_BANDS = [(90, 'Excellent'), (85, 'Very Good'), (80, 'Good')]


def pm_rating(v):
    if v is None:
        return ''
    for limit, label in PM_BANDS:
        if v >= limit:
            return label
    return 'Not good'


def seed_defaults(year):
    """Create the default objective catalogue (once) and the targets for `year`."""
    if not KPIObjective.objects.exists():
        for i, (no, obj, name, metric, unit, dr, w, t, ref) in enumerate(DEFAULTS, 1):
            KPIObjective.objects.create(
                objective_no=no, objective=obj or KPIObjective.objects.filter(objective_no=no).first().objective,
                name=name, metric=metric, unit=unit, direction=dr, weight=w,
                standard_ref=ref, sort_order=i)
    # copy targets for the year from the most recent year that has them, else the defaults
    have = set(KPITarget.objects.filter(year=year).values_list('objective_id', flat=True))
    prev = {}
    last = KPITarget.objects.filter(year__lt=year).order_by('-year').first()
    if last:
        prev = {t.objective_id: t.target for t in KPITarget.objects.filter(year=last.year)}
    defaults_by_metric = {d[3]: d[7] for d in DEFAULTS}
    for o in KPIObjective.objects.all():
        if o.pk in have:
            continue
        KPITarget.objects.create(objective=o, year=year,
                                 target=prev.get(o.pk, defaults_by_metric.get(o.metric, 0)))


# ── aggregation ────────────────────────────────────────────────────────────
def aggregate(months):
    agg = {k: 0.0 for k in RAW_FIELDS}
    n = 0
    for m in months:
        n += 1
        for k in RAW_FIELDS:
            agg[k] += _f(getattr(m, k))
    agg['_months'] = n
    # mech/elec failure-based metrics only use months that actually carry the split
    split = {k: 0.0 for k in RAW_FIELDS}
    for m in months:
        if (m.mech_failures + m.elec_failures) > 0 and m.other_failures == 0:
            for k in RAW_FIELDS:
                split[k] += _f(getattr(m, k))
    agg['_split'] = split
    return agg


def metric_value(key, agg):
    fn, dec = METRICS[key]
    v = fn(agg)
    return None if v is None else round(v, dec)


def score(direction, target, actual):
    if actual is None or target in (None, 0):
        return None
    target = float(target)
    if direction == 'lower':
        return SCORE_CAP if actual == 0 else target / actual * 100
    return actual / target * 100


def status_of(sc):
    if sc is None:
        return 'nodata'
    return 'met' if sc >= 100 else 'near' if sc >= 80 else 'missed'


def scorecard(year, month=None):
    """month=None -> year to date over every entered month. Returns dict."""
    qs = KPIMonth.objects.filter(year=year)
    if month:
        qs = qs.filter(month=month)
    else:
        qs = qs.exclude(available_hours=0)
    months = list(qs)
    agg = aggregate(months)
    targets = {t.objective_id: float(t.target) for t in KPITarget.objects.filter(year=year)}
    rows, wsum, wscore, wcap, wused = [], 0.0, 0.0, 0.0, 0.0
    for o in KPIObjective.objects.filter(is_active=True):
        actual = metric_value(o.metric, agg) if months else None
        tgt = targets.get(o.pk)
        sc = score(o.direction, tgt, actual) if tgt is not None else None
        w = float(o.weight)
        wsum += w
        if sc is not None:
            wused += w
            wscore += w * sc / 100
            wcap += w * min(sc, SCORE_CAP) / 100
        rows.append({'obj': o, 'target': tgt, 'actual': actual,
                     'score': None if sc is None else round(sc, 1),
                     'weighted': None if sc is None else round(w * sc / 100, 2),
                     'status': status_of(sc)})
    total = round(wscore / wused * 100, 1) if wused else None        # normalised to weights that had data
    capped = round(wcap / wused * 100, 1) if wused else None
    counts = {s: sum(1 for r in rows if r['status'] == s) for s in ('met', 'near', 'missed', 'nodata')}
    return {'rows': rows, 'agg': agg, 'months': months, 'weight_sum': round(wsum, 2),
            'total': total, 'total_capped': capped, 'counts': counts}


def trend(year, metric):
    """12 values (None where no data) for a metric, for charts / the monthly table."""
    by = {m.month: m for m in KPIMonth.objects.filter(year=year)}
    out = []
    for mth in range(1, 13):
        m = by.get(mth)
        out.append(metric_value(metric, aggregate([m])) if m and m.available_hours else None)
    return out


def open_actions_needed(year):
    """KPIs missed in each of the last 3 entered months (ISO 9.1.3 / 10.3 trigger)."""
    months = list(KPIMonth.objects.filter(year=year).exclude(available_hours=0).order_by('-month')[:3])
    if len(months) < 3:
        return []
    targets = {t.objective_id: float(t.target) for t in KPITarget.objects.filter(year=year)}
    flagged = []
    for o in KPIObjective.objects.filter(is_active=True):
        ok = []
        for m in months:
            v = metric_value(o.metric, aggregate([m]))
            sc = score(o.direction, targets.get(o.pk), v)
            ok.append(sc is not None and sc < 80)
        if all(ok):
            flagged.append(o)
    return flagged


# ── suggestions from the CMMS (shown to the user, applied only on request) ─
ELEC_ALARMS = {'Electrical Fault', 'PLC/Automation Fault', 'Power Failure', 'Sensor Fault'}
MECH_ALARMS = {'Mechanical Failure', 'Overheat', 'Vibration', 'Noise/Sound', 'Leakage'}


def suggest_from_cmms(year, month):
    from .models import WorkRequest, WorkOrder, PMMonthlyPlan
    out = {}
    wrs = WorkRequest.objects.filter(breakdown_time__year=year, breakdown_time__month=month,
                                     breakdown_type__in=['Full Breakdown', 'Partial Breakdown'])
    mech = elec = 0.0
    mf = ef = 0
    for w in wrs:
        h = _f(w.downtime_hours)
        if w.alarm_type in ELEC_ALARMS:
            elec += h; ef += 1
        elif w.alarm_type in MECH_ALARMS:
            mech += h; mf += 1
    out.update(mech_bd_hours=round(mech, 2), elec_bd_hours=round(elec, 2),
               mech_failures=mf, elec_failures=ef)
    parts = WorkOrder.objects.filter(completed_at__year=year, completed_at__month=month) \
                             .aggregate(s=Sum('parts_cost'))['s'] or 0
    out['spare_parts_cost'] = round(_f(parts), 2)
    plan = PMMonthlyPlan.objects.filter(year=year, month=month).first()
    if plan:
        st = plan.stats()
        out['pm_planned'] = st['total']
        out['pm_actual'] = st['completed']
    out['info_work_requests'] = wrs.count()
    out['info_pm_plan'] = bool(plan)
    return out


def supplementary(year, month):
    """CMRP-style indicators computed live from CMMS records for one month."""
    from .models import WorkOrder, Instrument, NonConformance, SafetyPermit
    today = date.today()
    wos = WorkOrder.objects.filter(created_at__year=year, created_at__month=month)
    total = wos.count()
    planned = wos.filter(wo_type__in=['Preventive', 'Inspection']).count()
    reactive = wos.filter(wo_type__in=['Corrective', 'Emergency']).count()
    done = wos.filter(status='Completed').count()
    cyc = [w.cycle_time_hours() for w in wos if w.cycle_time_hours() is not None]
    instruments = Instrument.objects.filter(status='Active')
    inst_total = instruments.count()
    inst_ok = sum(1 for i in instruments if not i.is_overdue())
    ncr_open = NonConformance.objects.exclude(status__in=['Verified', 'Rejected']).count()
    ncr_closed = NonConformance.objects.filter(verified_date__year=year, verified_date__month=month).count()
    permits = [p.response_time_hours() for p in SafetyPermit.objects.filter(created_at__year=year, created_at__month=month)
               if p.response_time_hours() is not None]
    pct = lambda a, b: round(a / b * 100, 1) if b else None
    return [
        ('Planned work share (PM + inspection WOs)', pct(planned, total), '%', 'SMRP 5.1 (planned vs reactive work)'),
        ('Reactive work share (corrective + emergency)', pct(reactive, total), '%', 'SMRP 5.1'),
        ('Work-order completion rate', pct(done, total), '%', 'SMRP 5.5 (schedule/WO completion)'),
        ('Average WO cycle time (created to completed)', round(sum(cyc) / len(cyc), 1) if cyc else None, 'hr', 'SMRP 5.4 / ISO 55001 9.1'),
        ('Calibration compliance (instruments in date)', pct(inst_ok, inst_total), '%', 'ISO 9001 7.1.5'),
        ('Open non-conformances (all)', ncr_open, '', 'ISO 9001 10.2'),
        ('NCRs verified & closed this month', ncr_closed, '', 'ISO 9001 10.2'),
        ('Average safety-permit response time', round(sum(permits) / len(permits), 1) if permits else None, 'hr', 'ISO 45001 8.1 (permit control)'),
    ]


# ── import the department's own KPI workbook ───────────────────────────────
class KPIImportError(Exception):
    def __init__(self, problems):
        self.problems = problems
        super().__init__('; '.join(problems))


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def import_workbook(fileobj, year, user=None, overwrite_approved=False):
    """Reads: 'KPIs EESA' (hours, failures, available/operation), 'PM' (plan/actual),
    'Objective' (targets + weights, matched by KPI name order) and 'KPI by machine'
    (latest month per machine). Returns a summary dict."""
    import openpyxl
    from django.db import transaction
    try:
        wb = openpyxl.load_workbook(fileobj, data_only=True, read_only=False)
    except Exception:
        raise KPIImportError(['The file could not be opened - upload a valid .xlsx workbook.'])
    names = {s.lower(): s for s in wb.sheetnames}
    if 'kpis eesa' not in names:
        raise KPIImportError(["Sheet 'KPIs EESA' was not found. Is this the department KPI workbook?"])
    ws = wb[names['kpis eesa']]

    rows = {}
    for r in range(1, ws.max_row + 1):
        lab = ws.cell(r, 1).value
        if isinstance(lab, str):
            rows.setdefault(' '.join(lab.split()).lower(), r)

    def find(*labels):
        for l in labels:
            if l in rows:
                return rows[l]
        return None

    r_bd, r_op, r_av = find('b/d (hrs)'), find('operation time (hrs)'), find('available time (hrs)')
    r_fl, r_mech, r_elec = find('no of failure (no)'), find('mechanical bd'), find('electrical bd ( hr )')
    miss = [n for n, r in (('B/D (hrs)', r_bd), ('Operation time', r_op), ('Available time', r_av),
                           ('No of failure', r_fl)) if r is None]
    if miss:
        raise KPIImportError(['Row(s) not found in KPIs EESA: ' + ', '.join(miss)])

    pm_plan, pm_act = {}, {}
    if 'pm' in names:
        p = wb[names['pm']]
        for r in range(1, p.max_row + 1):
            lab = str(p.cell(r, 1).value or '').strip().lower()
            if lab in ('plan', 'actual'):
                for c in range(2, 14):
                    v = _num(p.cell(r, c).value)
                    if v is not None:
                        (pm_plan if lab == 'plan' else pm_act)[c - 1] = int(v)

    summary = {'months': 0, 'skipped_locked': 0, 'machines': 0, 'targets': 0, 'warnings': []}
    with transaction.atomic():
        seed_defaults(year)
        for mth in range(1, 13):
            col = mth + 1
            av = _num(ws.cell(r_av, col).value)
            if not av:
                continue
            km, created = KPIMonth.objects.get_or_create(year=year, month=mth)
            if km.is_locked and not overwrite_approved:
                summary['skipped_locked'] += 1
                continue
            bd = _num(ws.cell(r_bd, col).value) or 0
            mech = _num(ws.cell(r_mech, col).value) if r_mech else None
            elec = _num(ws.cell(r_elec, col).value) if r_elec else None
            if mech is None or elec is None:
                mech, elec = bd, 0           # unsplit: keep the total correct
                summary['warnings'].append(f'{MONTH_NAMES[mth-1]}: mech/elec split missing - total kept in mechanical')
            elif abs((mech + elec) - bd) > 0.5:
                summary['warnings'].append(
                    f'{MONTH_NAMES[mth-1]}: mech + elec ({mech + elec:.2f}) differs from total B/D ({bd:.2f}); total B/D used for the total, split kept')
            km.available_hours = av
            km.operation_hours = _num(ws.cell(r_op, col).value) or 0
            km.mech_bd_hours, km.elec_bd_hours = mech, elec
            km.mech_failures = km.elec_failures = 0
            km.other_failures = int(_num(ws.cell(r_fl, col).value) or 0)
            km.pm_planned = pm_plan.get(mth, km.pm_planned)
            km.pm_actual = pm_act.get(mth, km.pm_actual)
            if user and not km.entered_by:
                km.entered_by = user
            km.save()
            summary['months'] += 1

        # latest month by machine -> machine rows + exact failure split
        if 'kpi by machine' in names:
            m = wb[names['kpi by machine']]
            last = KPIMonth.objects.filter(year=year).exclude(available_hours=0).order_by('-month').first()
            if last and not last.is_locked:
                division, n = '', 0
                tot = {'ef': 0, 'mf': 0}
                for r in range(4, m.max_row + 1):
                    a, code, name = m.cell(r, 1).value, m.cell(r, 2).value, m.cell(r, 3).value
                    if isinstance(a, str) and a.strip().lower() == 'total':
                        break
                    if a and str(a).strip():
                        division = str(a).strip()
                    if not code or not name:
                        continue
                    vals = [_num(m.cell(r, c).value) for c in (4, 5, 6, 8, 9, 14)]
                    if any(v is None for v in vals):
                        continue
                    av, e, me, ef, mf, op = vals
                    KPIMachineMonth.objects.update_or_create(
                        kpi_month=last, machine_code=str(code).strip(),
                        defaults=dict(division=division, machine_name=str(name).strip(),
                                      available_hours=av, operation_hours=op, elec_hours=e,
                                      mech_hours=me, elec_failures=int(ef), mech_failures=int(mf)))
                    tot['ef'] += int(ef); tot['mf'] += int(mf); n += 1
                if n and tot['ef'] + tot['mf'] == last.other_failures:
                    last.elec_failures, last.mech_failures, last.other_failures = tot['ef'], tot['mf'], 0
                    last.save()
                elif n:
                    summary['warnings'].append(
                        f"Machine sheet failures ({tot['ef'] + tot['mf']}) differ from KPIs EESA ({last.other_failures}); split not applied")
                summary['machines'] = n
                summary['machine_month'] = f'{MONTH_NAMES[last.month-1]} {year}'

        # targets / weights from 'Objective' (rows 5-19, same order as the default catalogue)
        if 'objective' in names:
            o = wb[names['objective']]
            objs = list(KPIObjective.objects.order_by('sort_order', 'id'))
            lines = []
            for r in range(5, 20):
                w, t = _num(o.cell(r, 5).value), _num(o.cell(r, 6).value)
                if w is not None and t is not None:
                    lines.append((w, t))
            if len(lines) == len(objs):
                for ob, (w, t) in zip(objs, lines):
                    if ob.metric == 'pm_compliance' and t <= 1:
                        t = t * 100          # workbook stores 100 % as 1
                    KPITarget.objects.update_or_create(objective=ob, year=year, defaults={'target': t})
                    ob.weight = round(w * 100, 2) if w <= 1 else w
                    ob.save(update_fields=['weight'])
                    summary['targets'] += 1
            else:
                summary['warnings'].append('Objective sheet layout differs from the catalogue; targets left unchanged')
    return summary


# ── Excel exports ──────────────────────────────────────────────────────────
def build_scorecard_xlsx(year, month=None):
    import io
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    sc = scorecard(year, month)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Scorecard'
    F = lambda **k: Font(name='Arial', **k)
    thin = Side(style='thin', color='CBD5E1')
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    period = f'{MONTH_NAMES[month-1]} {year}' if month else f'Year to date {year}'
    ws['A1'] = 'Engineering Department KPI Scorecard'; ws['A1'].font = F(size=14, bold=True)
    ws['A2'] = f'Period: {period}'; ws['A2'].font = F(size=10, color='64748B')
    hdr = ['#', 'Measure / KPI', 'Unit', 'Better', 'Weight %', 'Target', 'Achieved',
           'Score %', 'Weighted pts', 'Status', 'Reference']
    for i, h in enumerate(hdr, 1):
        c = ws.cell(4, i, h); c.font = F(bold=True, color='FFFFFF')
        c.fill = PatternFill('solid', fgColor='1E3A5F'); c.alignment = Alignment(horizontal='center', wrap_text=True)
        c.border = box
    fills = {'met': 'DCFCE7', 'near': 'FEF3C7', 'missed': 'FEE2E2', 'nodata': 'F1F5F9'}
    label = {'met': 'Met', 'near': 'Near', 'missed': 'Missed', 'nodata': 'No data'}
    r = 5
    for row in sc['rows']:
        o = row['obj']
        vals = [o.objective_no, o.name, o.unit, 'Lower' if o.direction == 'lower' else 'Higher',
                float(o.weight), row['target'], row['actual'], row['score'], row['weighted'],
                label[row['status']], o.standard_ref]
        for i, v in enumerate(vals, 1):
            c = ws.cell(r, i, v); c.font = F(size=10); c.border = box
            if i == 10:
                c.fill = PatternFill('solid', fgColor=fills[row['status']])
        r += 1
    ws.cell(r + 1, 2, 'Overall performance index (weighted, as workbook)').font = F(bold=True)
    ws.cell(r + 1, 8, sc['total']).font = F(bold=True)
    ws.cell(r + 2, 2, f'Overall index with each KPI capped at {SCORE_CAP}%').font = F(bold=True)
    ws.cell(r + 2, 8, sc['total_capped']).font = F(bold=True)
    ws.cell(r + 4, 2, 'Prepared by: ____________      Reviewed: ____________      Approved (Engineering Manager): ____________').font = F(size=10)
    ws.cell(r + 5, 2, 'Controlled record - QA-FR-135 Rev 2 - ISO 9001:2015 9.1.1 / ISO 55001:2014 9.1').font = F(size=9, color='64748B')
    for col, w in zip('ABCDEFGHIJK', (5, 52, 7, 9, 10, 10, 10, 10, 12, 10, 30)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = 'C5'

    # monthly trend sheet
    t = wb.create_sheet('Monthly trend')
    t['A1'] = f'Monthly trend {year}'; t['A1'].font = F(size=12, bold=True)
    for i, h in enumerate(['KPI'] + [m[:3] for m in MONTH_NAMES], 1):
        c = t.cell(3, i, h); c.font = F(bold=True, color='FFFFFF'); c.fill = PatternFill('solid', fgColor='1E3A5F')
    rr = 4
    for o in KPIObjective.objects.filter(is_active=True):
        t.cell(rr, 1, o.name).font = F(size=10)
        for i, v in enumerate(trend(year, o.metric), 2):
            t.cell(rr, i, v).font = F(size=10)
        rr += 1
    t.column_dimensions['A'].width = 55
    buf = io.BytesIO(); wb.save(buf)
    return buf.getvalue()
