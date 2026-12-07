"""
Utilities module engine: catalogue defaults, reading evaluation, round parsing, dashboard data, trends.

Alarm limits in the default catalogue are TYPICAL starting values only.
Each plant must confirm them against the manufacturer / protection settings
(per-component overrides are supported).
"""
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone

from .models import (ComponentType, ReadingParameter, UtilityComponent, UtilityRound, UtilityReading,
                     ComponentLimit, ComponentSpec, Facility, FacilityServiceRequest)

SHIFTS = ['Morning', 'Afternoon', 'Night']
OK, NOT_OK = 'OK', 'Not OK'


# ── default catalogue ──────────────────────────────────────────────────────
def N(name, ar, unit='', lo=None, hi=None, req=True, cum=False):
    return dict(name=name, name_ar=ar, unit=unit, kind='number', min=lo, max=hi, req=req, cum=cum)


def K(name, ar, req=True):
    return dict(name=name, name_ar=ar, kind='ok', req=req)


def C(name, ar, choices, abnormal='', req=True):
    return dict(name=name, name_ar=ar, kind='choice', choices=choices, abnormal=abnormal, req=req)


RUN = C('Operating status', 'حالة التشغيل', 'Running,Standby,Stopped,Fault', 'Fault')

CATALOGUE = [
 dict(name='MV Switchgear Cell', ar='خلية جهد متوسط', icon='🔌', st='MV Station',
      specs='Rated voltage|kV\nRated current|A\nShort-circuit rating|kA\nBreaker type|',
      params=[N('Voltage', 'الجهد', 'kV'), N('Current', 'التيار', 'A'),
              C('Breaker position', 'وضع القاطع', 'Closed,Open,Racked out'),
              K('Protection relay healthy', 'سلامة ريليه الحماية'),
              K('No abnormal sound / smell / heating', 'لا صوت أو رائحة أو حرارة غير طبيعية'),
              K('Insulation (SF6/vacuum) indicator normal', 'مؤشر العزل طبيعي', req=False)]),
 dict(name='Power Transformer', ar='محول قدرة', icon='⚡', st='MV Station,LV Station',
      specs='Rated power|kVA\nPrimary voltage|kV\nSecondary voltage|V\nCooling type|\nVector group|\nImpedance|%',
      params=[N('Winding temperature', 'درجة حرارة الملفات', '°C', None, 95),
              N('Oil temperature', 'درجة حرارة الزيت', '°C', None, 85, req=False),
              N('Load current', 'تيار الحمل', 'A'),
              N('Load', 'نسبة التحميل', '%', None, 100),
              N('Secondary voltage', 'جهد الثانوي', 'V', 360, 440),
              K('Oil level normal', 'مستوى الزيت طبيعي', req=False),
              K('No oil leakage', 'لا يوجد تسريب زيت', req=False),
              K('Silica gel colour normal', 'لون السيليكا جل طبيعي', req=False),
              K('No abnormal noise / vibration', 'لا ضوضاء أو اهتزاز غير طبيعي')]),
 dict(name='LV Distribution Panel', ar='لوحة توزيع جهد منخفض', icon='🗄️', st='LV Station',
      specs='Rated current|A\nVoltage|V\nBreaking capacity|kA',
      params=[N('Line voltage', 'جهد الخط', 'V', 360, 440), N('Total current', 'التيار الكلي', 'A'),
              N('Power factor', 'معامل القدرة', '', 0.90, 1.0),
              N('Busbar / joint temperature', 'درجة حرارة القضبان', '°C', None, 70, req=False),
              K('Indicator lamps / meters normal', 'اللمبات والعدادات سليمة'),
              K('No abnormal heating / sound', 'لا سخونة أو صوت غير طبيعي')]),
 dict(name='Capacitor Bank', ar='بنك مكثفات', icon='🔋', st='LV Station,MV Station',
      specs='Rated power|kVAR\nVoltage|V\nNumber of steps|',
      params=[N('Power factor', 'معامل القدرة', '', 0.90, 1.0), N('Steps in service', 'عدد الخطوات العاملة', ''),
              K('No blown fuses / swollen capacitors', 'لا يوجد فيوز محروق أو مكثف منتفخ'),
              K('Controller healthy', 'سلامة المتحكم')]),
 dict(name='Battery & Charger', ar='بطاريات وشاحن', icon='🔋', st='MV Station',
      specs='Rated voltage|V\nCapacity|Ah',
      params=[N('Battery voltage', 'جهد البطارية', 'V'), K('Charger healthy', 'سلامة الشاحن'),
              K('No battery leakage / corrosion', 'لا تسريب أو تآكل في البطاريات', req=False)]),
 dict(name='Pump', ar='مضخة', icon='💧', st='Water Station',
      specs='Rated power|kW\nRated flow|m³/h\nRated head|m\nRated current|A\nSpeed|rpm\nDrive (DOL / VFD)|',
      params=[RUN, N('Suction pressure', 'ضغط السحب', 'bar'), N('Discharge pressure', 'ضغط الطرد', 'bar'),
              N('Motor current', 'تيار المحرك', 'A'),
              N('Motor temperature', 'درجة حرارة المحرك', '°C', None, 90),
              N('Bearing temperature', 'درجة حرارة المحامل', '°C', None, 80, req=False),
              N('Vibration', 'الاهتزاز', 'mm/s', None, 4.5, req=False),
              K('No seal leakage', 'لا تسريب من الجلبة'), K('No abnormal noise', 'لا ضوضاء غير طبيعية'),
              N('Running hours', 'ساعات التشغيل', 'h', req=False, cum=True)]),
 dict(name='Water Tank', ar='خزان مياه', icon='🛢️', st='Water Station',
      specs='Capacity|m³\nMaterial|',
      params=[N('Level', 'المنسوب', '%', 20, 95), K('No leakage', 'لا يوجد تسريب'),
              K('Float / level sensor working', 'سلامة الطوافة / حساس المنسوب', req=False)]),
 dict(name='Water Filter / Treatment', ar='فلتر / وحدة معالجة مياه', icon='🧪', st='Water Station',
      specs='Type|\nFlow capacity|m³/h',
      params=[N('Inlet pressure', 'ضغط الدخول', 'bar'), N('Outlet pressure', 'ضغط الخروج', 'bar'),
              N('Differential pressure', 'فرق الضغط', 'bar', None, 1.0),
              K('Dosing / chemicals level OK', 'مستوى الكيماويات سليم', req=False)]),
 dict(name='Flow Meter', ar='عداد تدفق', icon='🧮', st='Water Station,Gas Station',
      specs='Size|mm\nMax flow|',
      params=[N('Flow rate', 'معدل التدفق', 'm³/h'), N('Totaliser', 'القراءة التراكمية', 'm³', cum=True)]),
 dict(name='Gas Pressure Regulator', ar='منظم ضغط غاز', icon='🔥', st='Gas Station',
      specs='Inlet pressure range|bar\nOutlet setpoint|bar\nCapacity|m³/h',
      params=[N('Inlet pressure', 'ضغط الدخول', 'bar'), N('Outlet pressure', 'ضغط الخروج', 'bar'),
              K('Regulator operating normally', 'المنظم يعمل بشكل طبيعي'),
              K('No gas leak (detector / soap test)', 'لا يوجد تسريب غاز')]),
 dict(name='Gas Meter', ar='عداد غاز', icon='🧮', st='Gas Station',
      specs='Type|\nMax flow|m³/h',
      params=[N('Flow rate', 'معدل التدفق', 'm³/h'), N('Gas temperature', 'درجة حرارة الغاز', '°C'),
              N('Totaliser', 'القراءة التراكمية', 'm³', cum=True)]),
 dict(name='Gas Detection & Safety', ar='كشف الغاز والسلامة', icon='🚨', st='Gas Station',
      specs='Detector type|\nAlarm setpoint|%LEL',
      params=[N('Gas concentration', 'تركيز الغاز', '%LEL', None, 10), K('Detector healthy', 'سلامة الكاشف'),
              C('Safety shut-off valve', 'صمام الإغلاق الآمن', 'Open,Closed,Fault', 'Fault')]),
 dict(name='Air Compressor', ar='ضاغط هواء', icon='🌀', st='Air Station',
      specs='Rated power|kW\nFree air delivery|m³/min\nMax pressure|bar\nType|',
      params=[RUN, N('Discharge pressure', 'ضغط الطرد', 'bar', None, 9),
              N('Discharge air temperature', 'درجة حرارة الهواء', '°C', None, 100),
              N('Motor current', 'تيار المحرك', 'A'), K('Oil level normal', 'مستوى الزيت طبيعي'),
              K('No oil / air leakage', 'لا تسريب زيت أو هواء'), K('No abnormal noise / vibration', 'لا ضوضاء أو اهتزاز'),
              N('Running hours', 'ساعات التشغيل', 'h', cum=True), N('Loaded hours', 'ساعات التحميل', 'h', req=False, cum=True)]),
 dict(name='Air Dryer', ar='مجفف هواء', icon='❄️', st='Air Station',
      specs='Type|\nCapacity|m³/min',
      params=[N('Dew point', 'نقطة الندى', '°C', None, 10), N('Inlet temperature', 'درجة حرارة الدخول', '°C', None, 45, req=False),
              K('Condensate drain working', 'سلامة تصريف المكثفات')]),
 dict(name='Air Receiver', ar='خزان هواء', icon='🛢️', st='Air Station',
      specs='Volume|L\nDesign pressure|bar',
      params=[N('Pressure', 'الضغط', 'bar', None, 9), K('Drain valve / condensate OK', 'صمام التصريف سليم'),
              K('Safety valve OK', 'صمام الأمان سليم', req=False)]),
]


def seed_catalogue(reset=False):
    """Create the default catalogue. reset=True re-adds missing types/parameters (never deletes or edits)."""
    if not reset and ComponentType.objects.exists():
        return 0
    created = 0
    for i, c in enumerate(CATALOGUE, 1):
        ct, new = ComponentType.objects.get_or_create(
            name=c['name'], defaults=dict(name_ar=c['ar'], icon=c['icon'], station_types=c['st'],
                                          default_specs=c['specs'], sort_order=i))
        if new:
            created += 1
        if new or reset:
            have = set(ct.parameters.values_list('name', flat=True))
            for j, p in enumerate(c['params'], 1):
                if p['name'] in have:
                    continue
                ReadingParameter.objects.create(
                    component_type=ct, name=p['name'], name_ar=p.get('name_ar', ''), unit=p.get('unit', ''),
                    kind=p['kind'], choices=p.get('choices', ''), abnormal_values=p.get('abnormal', ''),
                    min_normal=p.get('min'), max_normal=p.get('max'), is_cumulative=p.get('cum', False),
                    required=p.get('req', True), sort_order=j)
    return created


# ── limits & evaluation ────────────────────────────────────────────────────
def limits_for(component, parameter):
    """(min, max) effective for this component: override first, else the catalogue default."""
    for o in getattr(component, '_limits_cache', None) or component.limits.all():
        if o.parameter_id == parameter.pk and (o.min_normal is not None or o.max_normal is not None):
            return o.min_normal, o.max_normal
    return parameter.min_normal, parameter.max_normal


def range_text(lo, hi):
    f = lambda x: ('%f' % x).rstrip('0').rstrip('.')
    if lo is not None and hi is not None:
        return f"{f(lo)} – {f(hi)}"
    if hi is not None:
        return f"≤ {f(hi)}"
    if lo is not None:
        return f"≥ {f(lo)}"
    return ''


def is_abnormal(parameter, lo, hi, num, text):
    if parameter.kind == 'number':
        if num is None:
            return False
        return (lo is not None and num < lo) or (hi is not None and num > hi)
    if parameter.kind == 'ok':
        return text == NOT_OK
    if parameter.kind == 'choice':
        return text in parameter.abnormal_list
    return False


# ── building and parsing a round ───────────────────────────────────────────
def _previous_readings(facility, before_date, exclude_round=None):
    qs = UtilityRound.objects.filter(facility=facility, status__in=['Submitted', 'Reviewed'],
                                     round_date__lte=before_date)
    if exclude_round is not None and exclude_round.pk:
        qs = qs.exclude(pk=exclude_round.pk)
    last = qs.order_by('-round_date', '-id').first()
    if not last:
        return {}, None
    return {(r.component_id, r.parameter_id): r for r in last.readings.all()}, last


def round_structure(facility, rnd=None, post=None):
    """Components with their checklist rows. Uses POST values (re-display on error), else saved readings."""
    comps = list(facility.components.exclude(status='Out of Service')
                 .select_related('component_type').prefetch_related('limits', 'component_type__parameters', 'specs'))
    saved = {}
    if rnd is not None and rnd.pk:
        saved = {(r.component_id, r.parameter_id): r for r in rnd.readings.all()}
    prev, prev_round = _previous_readings(facility, (rnd.round_date if rnd else timezone.localdate()), rnd)
    out = []
    for c in comps:
        rows = []
        for p in c.component_type.parameters.all():
            if not p.is_active:
                continue
            lo, hi = limits_for(c, p)
            key = f"{c.pk}_{p.pk}"
            if post is not None:
                val, com = post.get('v_' + key, ''), post.get('c_' + key, '')
            else:
                r = saved.get((c.pk, p.pk))
                val, com = (r.display if r else ''), (r.comment if r else '')
            pr = prev.get((c.pk, p.pk))
            rows.append({'p': p, 'key': key, 'lo': lo, 'hi': hi, 'range': range_text(lo, hi),
                         'value': val, 'comment': com, 'prev': pr.display if pr else '',
                         'prev_abn': bool(pr and pr.is_abnormal),
                         'abnormal': is_abnormal(p, lo, hi, _to_dec(val), val) if val != '' else False})
        out.append({'c': c, 'rows': rows})
    return out, prev_round


def _to_dec(v):
    try:
        return Decimal(str(v).replace(',', '.').strip())
    except (InvalidOperation, ValueError):
        return None


def parse_round(facility, rnd, post, submit):
    """Validate the posted values. Returns (clean_rows, errors). clean_rows: list of dicts ready to save."""
    structure, _ = round_structure(facility, rnd, post)
    prev, _pr = _previous_readings(facility, rnd.round_date, rnd)
    rows, errors, missing = [], [], 0
    for blk in structure:
        c = blk['c']
        for r in blk['rows']:
            p, raw, com = r['p'], (r['value'] or '').strip(), (r['comment'] or '').strip()[:250]
            label = f"{c.tag} · {p.name}"
            if raw == '':
                if p.required:
                    missing += 1
                continue
            num, text = None, ''
            if p.kind == 'number':
                num = _to_dec(raw)
                if num is None:
                    errors.append(f"{label}: '{raw}' is not a number.")
                    continue
                if abs(num) >= Decimal('1e10'):
                    errors.append(f"{label}: value is too large.")
                    continue
                if p.is_cumulative:
                    pv = prev.get((c.pk, p.pk))
                    if pv is not None and pv.value_num is not None and num < pv.value_num and not com:
                        errors.append(f"{label}: {raw} is lower than the previous reading {pv.display}. "
                                      f"Meters cannot go down — correct it, or explain in the comment (e.g. meter replaced).")
                        continue
            elif p.kind == 'ok':
                if raw not in (OK, NOT_OK):
                    errors.append(f"{label}: choose OK or Not OK.")
                    continue
                text = raw
            elif p.kind == 'choice':
                if raw not in p.choice_list:
                    errors.append(f"{label}: '{raw}' is not one of the allowed options.")
                    continue
                text = raw
            else:
                text = raw[:120]
            abn = is_abnormal(p, r['lo'], r['hi'], num, text)
            if abn and submit and not com:
                errors.append(f"{label}: abnormal reading — add a short comment explaining it.")
            rows.append(dict(component=c, parameter=p, num=num, text=text, abnormal=abn, comment=com))
    if submit and missing:
        errors.insert(0, f"{missing} required reading(s) are still empty. Fill them or save as draft.")
    if submit and not rows:
        errors.append("No readings entered.")
    return rows, errors


@transaction.atomic
def save_round(rnd, rows, submit, user, remarks):
    rnd.remarks = remarks
    keep = set()
    for r in rows:
        obj, _ = UtilityReading.objects.update_or_create(
            round=rnd, component=r['component'], parameter=r['parameter'],
            defaults=dict(value_num=r['num'], value_text=r['text'], is_abnormal=r['abnormal'], comment=r['comment']))
        keep.add(obj.pk)
    rnd.readings.exclude(pk__in=keep).delete()
    rnd.abnormal_count = sum(1 for r in rows if r['abnormal'])
    if submit:
        rnd.status = 'Submitted'
        rnd.submitted_at = timezone.now()
    rnd.save()
    return rnd


# ── overview / dashboard ───────────────────────────────────────────────────
def station_status(facility, day):
    """Today's shifts for a station: [(shift, state, round)] state: missing / draft / done."""
    rounds = {r.shift: r for r in facility.rounds.filter(round_date=day)}
    out = []
    for sh in facility.shift_list or []:
        r = rounds.get(sh)
        out.append((sh, 'missing' if not r else 'draft' if r.status == 'Draft' else 'done', r))
    return out


def dashboard_data(day):
    stations = list(Facility.objects.filter(facility_type__in=Facility.STATION_TYPES)
                    .exclude(status='Closed').prefetch_related('components'))
    cards, tot = [], {'stations': len(stations), 'components': 0, 'expected': 0, 'done': 0,
                      'abnormal': 0, 'out': 0}
    for f in stations:
        comps = list(f.components.all())
        st = station_status(f, day)
        last = f.rounds.exclude(status='Draft').order_by('-round_date', '-id').first()
        ab_today = sum(r.abnormal_count for _s, _t, r in st if r and r.status != 'Draft')
        sr_open = FacilityServiceRequest.objects.filter(facility=f).exclude(
            status__in=['Completed', 'Rejected']).count()
        tot['components'] += len(comps)
        tot['expected'] += len(st)
        tot['done'] += sum(1 for _s, t, _r in st if t == 'done')
        tot['abnormal'] += ab_today
        tot['out'] += sum(1 for c in comps if c.status == 'Out of Service')
        cards.append({'f': f, 'n_comp': len(comps), 'n_out': sum(1 for c in comps if c.status == 'Out of Service'),
                      'shifts': st, 'last': last, 'abnormal': ab_today, 'sr_open': sr_open})
    groups = {}
    labels = dict(Facility.TYPE_CHOICES)
    for c in cards:
        groups.setdefault(c['f'].facility_type, []).append(c)
    order = {t: i for i, t in enumerate(Facility.STATION_TYPES)}
    grouped = [(labels[t], t, groups[t]) for t in sorted(groups, key=lambda x: order.get(x, 99))]
    return {'groups': grouped, 'tot': tot,
            'pending': tot['expected'] - tot['done']}


# ── trend chart (server-side SVG numbers) ──────────────────────────────────
def trend_chart(component, parameter, limit=40, w=760, h=260):
    qs = (UtilityReading.objects.filter(component=component, parameter=parameter, value_num__isnull=False,
                                        round__status__in=['Submitted', 'Reviewed'])
          .select_related('round').order_by('-round__round_date', '-round_id')[:limit])
    pts = list(reversed(list(qs)))
    lo, hi = limits_for(component, parameter)
    lo = float(lo) if lo is not None else None
    hi = float(hi) if hi is not None else None
    if not pts:
        return None
    vals = [float(p.value_num) for p in pts]
    ys = vals + [x for x in (lo, hi) if x is not None]
    vmin, vmax = min(ys), max(ys)
    span = (vmax - vmin) or max(abs(vmax), 1.0)
    vmin, vmax = vmin - span * 0.1, vmax + span * 0.1
    L, R, T, B = 52, 14, 14, 30
    pw, ph = w - L - R, h - T - B
    X = lambda i: L + (pw * i / (len(pts) - 1) if len(pts) > 1 else pw / 2)
    Y = lambda v: T + ph - ph * (v - vmin) / (vmax - vmin)
    dots = [{'x': round(X(i), 1), 'y': round(Y(v), 1), 'v': ('%.3f' % v).rstrip('0').rstrip('.'),
             'abn': p.is_abnormal, 'd': p.round.round_date.strftime('%d/%m'), 'sh': p.round.shift[:1]}
            for i, (p, v) in enumerate(zip(pts, vals))]
    ticks = [{'y': round(Y(vmin + (vmax - vmin) * k / 4), 1),
              'label': f"{vmin + (vmax - vmin) * k / 4:.3g}"} for k in range(5)]
    step = max(1, len(dots) // 8)
    return {'w': w, 'h': h, 'dots': dots, 'poly': ' '.join(f"{d['x']},{d['y']}" for d in dots),
            'ticks': ticks, 'x0': L, 'x1': w - R,
            'lo_y': None if lo is None else round(Y(lo), 1), 'hi_y': None if hi is None else round(Y(hi), 1),
            'lo': lo, 'hi': hi, 'labels': [d for i, d in enumerate(dots) if i % step == 0],
            'n': len(dots), 'min': round(min(vals), 3), 'max': round(max(vals), 3),
            'avg': round(sum(vals) / len(vals), 2), 'last': dots[-1]['v'],
            'abn_count': sum(1 for d in dots if d['abn']), 'base': h - 8}
