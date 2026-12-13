"""Helpers for Breakdown Analysis: summaries, fishbone geometry, list analytics."""
from collections import OrderedDict

from django.db.models import Count, Sum

from .models import BreakdownAnalysis, BDAFishboneCause, BDAFmeaRow

CATEGORY_ORDER = ['Man', 'Machine', 'Method', 'Material', 'Measurement', 'Environment']


def _trunc(t, n):
    t = (t or '').strip()
    return t if len(t) <= n else t[:n - 1].rstrip() + '…'


def fishbone_geometry(analysis, W=1000, H=440):
    """Server-side layout of an Ishikawa diagram as plain numbers for an inline SVG."""
    grouped = OrderedDict((c, []) for c in CATEGORY_ORDER)
    for c in analysis.fishbone_causes.all():
        grouped.setdefault(c.category, []).append(c)
    spine_y, x_start, x_head = H // 2, 30, W - 190
    labels = dict(BDAFishboneCause.CATEGORY_CHOICES)
    bones = []
    slots_x = [x_start + 250, x_start + 500, x_start + 750]      # where each bone meets the spine
    for idx, cat in enumerate(CATEGORY_ORDER):
        top = idx < 3
        xs = slots_x[idx % 3]
        y_end = 34 if top else H - 34
        x_end = xs - 95
        items, extra = [], 0
        causes = grouped[cat]
        for j, c in enumerate(causes[:6]):
            t = (j + 1) / (min(len(causes), 6) + 1)
            # point along the bone (from outer end to spine)
            px = x_end + (xs - x_end) * (0.12 + 0.78 * t)
            py = y_end + (spine_y - y_end) * (0.12 + 0.78 * t)
            items.append({'x1': round(px - 18, 1), 'x2': round(px, 1), 'y': round(py, 1),
                          'tx': round(px - 22, 1), 'text': _trunc(c.cause, 27), 'root': c.is_root})
        extra = max(0, len(causes) - 6)
        bones.append({'cat': cat, 'label': labels.get(cat, cat).split(' (')[0], 'top': top,
                      'x1': x_end, 'y1': y_end, 'x2': xs, 'y2': spine_y,
                      'lx': x_end, 'ly': y_end - 12 if top else y_end + 20,
                      'items': items, 'extra': extra, 'count': len(causes)})
    return {'W': W, 'H': H, 'spine_y': spine_y, 'x_start': x_start, 'x_head': x_head,
            'bones': bones, 'effect': _trunc(analysis.title, 60)}


def fmea_summary(analysis):
    rows = list(analysis.fmea_rows.all())
    if not rows:
        return None
    before = [r.rpn for r in rows]
    after_rows = [r for r in rows if r.new_rpn is not None]
    red = None
    if after_rows:
        b = sum(r.rpn for r in after_rows)
        a = sum(r.new_rpn for r in after_rows)
        red = round((b - a) / b * 100) if b else None
    return {
        'rows': sorted(rows, key=lambda r: r.rpn, reverse=True),
        'count': len(rows), 'max': max(before), 'avg': round(sum(before) / len(before)),
        'critical': sum(1 for r in rows if r.priority == 'Critical'),
        'high': sum(1 for r in rows if r.priority == 'High'),
        'sev9': sum(1 for r in rows if r.severity_flag),
        'revised': len(after_rows), 'reduction': red,
        'open_actions': sum(1 for r in rows if r.action and r.new_rpn is None),
    }


def detail_context(analysis):
    ctx = {'analysis': analysis}
    m = analysis.analysis_method
    if m == 'Fishbone':
        ctx['fish'] = fishbone_geometry(analysis)
        ctx['fish_groups'] = [(dict(BDAFishboneCause.CATEGORY_CHOICES)[c],
                               [x for x in analysis.fishbone_causes.all() if x.category == c])
                              for c in CATEGORY_ORDER
                              if analysis.fishbone_causes.filter(category=c).exists()]
        ctx['fish_roots'] = [x for x in analysis.fishbone_causes.all() if x.is_root]
    elif m == 'FMEA':
        ctx['fmea'] = fmea_summary(analysis)
    elif m == '5-Why':
        ctx['whys'] = [(i, getattr(analysis, f'why_{i}')) for i in range(1, 6) if getattr(analysis, f'why_{i}')]
    elif m == 'RCA':
        ctx['timeline'] = list(analysis.timeline.all())
    ctx['downtime_cost_note'] = analysis.total_cost
    return ctx


def validate_method(analysis_method, fish_fs, fmea_fs, tl_fs):
    """Extra cross-form rules per method. Returns a list of error strings."""
    def live(fs):
        return [f for f in fs.forms if f.cleaned_data and not f.cleaned_data.get('DELETE')]
    errs = []
    if analysis_method == 'Fishbone':
        rows = live(fish_fs)
        if len(rows) < 2:
            errs.append('Fishbone: add at least two causes under the 6M categories.')
        elif not any(f.cleaned_data.get('is_root') for f in rows):
            errs.append('Fishbone: tick "Root cause" on at least one cause.')
    elif analysis_method == 'FMEA':
        if not live(fmea_fs):
            errs.append('FMEA: add at least one failure mode with its Severity, Occurrence and Detection scores.')
    return errs


def list_analytics(qs):
    qs = list(qs)
    total_dt = sum(float(a.total_downtime or 0) for a in qs)
    total_cost = sum(float(a.total_cost or 0) for a in qs)
    by_cat = {}
    for a in qs:
        d = by_cat.setdefault(a.get_cause_category_display(), {'n': 0, 'hrs': 0.0})
        d['n'] += 1
        d['hrs'] += float(a.total_downtime or 0)
    pareto = sorted(by_cat.items(), key=lambda kv: kv[1]['hrs'] or kv[1]['n'], reverse=True)
    top = max((v['hrs'] or v['n'] for _, v in pareto), default=1) or 1
    cum, running = [], 0
    tot_metric = sum((v['hrs'] or v['n']) for _, v in pareto) or 1
    for k, v in pareto:
        m = v['hrs'] or v['n']
        running += m
        cum.append({'name': k, 'n': v['n'], 'hrs': round(v['hrs'], 1), 'pct_bar': round(m / top * 100),
                    'cum': round(running / tot_metric * 100)})
    by_asset = {}
    for a in qs:
        by_asset[a.asset.name] = by_asset.get(a.asset.name, 0) + float(a.total_downtime or 0)
    top_assets = sorted(by_asset.items(), key=lambda kv: kv[1], reverse=True)[:5]
    methods = {}
    for a in qs:
        methods[a.get_analysis_method_display()] = methods.get(a.get_analysis_method_display(), 0) + 1
    return {
        'count': len(qs), 'downtime': round(total_dt, 1), 'cost': round(total_cost),
        'high_risk': sum(1 for a in qs if a.recurrence_risk == 'High' and a.status != 'Closed'),
        'open': sum(1 for a in qs if a.status != 'Closed'),
        'unverified': sum(1 for a in qs if a.status in ('Approved', 'Closed') and a.verified_effective == 'Pending'),
        'pareto': cum, 'top_assets': [(n, round(h, 1)) for n, h in top_assets], 'methods': methods,
    }
