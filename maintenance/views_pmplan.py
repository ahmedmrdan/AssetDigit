"""
Monthly Preventive Maintenance Plan module (form EG-FR-36).

Access rules
    view / record work / export  -> can_access_pm
    upload / template / sign-off -> can_manage_pm
    delete a whole month         -> administrators only
"""
from datetime import date

from django.contrib import messages
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .decorators import admin_only, require_access
from .forms import (PMDayForm, PMPlanSettingsForm, PMSparePartFormSet, PMUploadForm)
from .models import PMMonthlyPlan, PMPlanDay
from . import pmplan_service as svc

XLSX_MIME = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def _full_name(user):
    return user.get_full_name() or user.username


# ── List of all months (history) ───────────────────────────────────────────
@require_access('can_access_pm')
def monthplan_list(request):
    today = timezone.localdate()
    plans = PMMonthlyPlan.objects.all()
    years = sorted({p.year for p in plans}, reverse=True)
    selected_year = request.GET.get('year', '')
    if selected_year.isdigit():
        plans = plans.filter(year=int(selected_year))

    rows = [{'plan': p, 'stats': p.stats(),
             'is_current': (p.year, p.month) == (today.year, today.month)} for p in plans]
    has_current = PMMonthlyPlan.objects.filter(year=today.year, month=today.month).exists()
    return render(request, 'maintenance/monthplan_list.html', {
        'rows': rows, 'years': years, 'selected_year': selected_year,
        'has_current': has_current, 'today': today,
    })


# ── One month: grid like the paper form ────────────────────────────────────
@require_access('can_access_pm')
def monthplan_detail(request, pk):
    plan = get_object_or_404(PMMonthlyPlan, pk=pk)
    today = timezone.localdate()

    header = []
    for d in range(1, plan.days_in_month + 1):
        dt = date(plan.year, plan.month, d)
        header.append({'day': d, 'wd': dt.strftime('%a')[:2],
                       'weekend': dt.weekday() in (4, 5), 'today': dt == today})

    rows = []
    for item in plan.items.select_related('asset').prefetch_related('days'):
        by_day = {x.date.day: x for x in item.days.all()}
        cells = []
        for h in header:
            obj = by_day.get(h['day'])
            if obj is None:
                state = ''
            elif obj.status == 'Completed':
                state = 'done'
            elif obj.status == 'Not Done':
                state = 'notdone'
            elif obj.date < today:
                state = 'overdue'
            elif obj.date == today:
                state = 'today'
            else:
                state = 'planned'
            cells.append({'obj': obj, 'state': state, 'weekend': h['weekend'], 'today': h['today']})
        rows.append({
            'item': item, 'cells': cells, 'planned': len(by_day),
            'done': sum(1 for x in by_day.values() if x.status == 'Completed'),
        })

    return render(request, 'maintenance/monthplan_detail.html', {
        'plan': plan, 'header': header, 'rows': rows, 'stats': plan.stats(), 'today': today,
        'can_manage': request.user.is_staff or getattr(
            getattr(request.user, 'profile', None), 'can_manage_pm', False),
    })


# ── Upload ─────────────────────────────────────────────────────────────────
@require_access('can_manage_pm')
def monthplan_upload(request):
    today = timezone.localdate()
    problems, warnings = [], []
    form = PMUploadForm(request.POST or None, request.FILES or None,
                        initial={'year': today.year, 'month': today.month})
    if request.method == 'POST' and form.is_valid():
        year, month, f = form.cleaned_data['year'], form.cleaned_data['month'], form.cleaned_data['file']
        try:
            rows, warnings = svc.parse_plan_workbook(f, year, month)
        except svc.PlanParseError as e:
            problems = e.problems
        else:
            plan, s = svc.import_plan(year, month, rows, request.user, filename=f.name)
            msg = (f'{plan} — {"created" if s["plan_created"] else "updated"}: '
                   f'{s["items_created"]} new machine(s), {s["items_updated"]} updated, '
                   f'{s["days_added"]} day(s) added, {s["days_removed"]} removed.')
            if s['days_kept_locked']:
                msg += f' {s["days_kept_locked"]} already-recorded day(s) were kept.'
            if s['linked_assets']:
                msg += f' {s["linked_assets"]} machine(s) linked to registered Assets.'
            messages.success(request, msg)
            for w in warnings:
                messages.warning(request, w)
            return redirect('monthplan_detail', pk=plan.pk)
    return render(request, 'maintenance/monthplan_upload.html', {
        'form': form, 'problems': problems, 'today': today,
        'machine_count': len(svc.MACHINE_LIST),
    })


@require_access('can_manage_pm')
def monthplan_template(request):
    today = timezone.localdate()
    try:
        year = int(request.GET.get('year', today.year))
        month = int(request.GET.get('month', today.month))
        if not (2020 <= year <= 2100 and 1 <= month <= 12):
            raise ValueError
    except ValueError:
        year, month = today.year, today.month
    blank = request.GET.get('blank') == '1'
    data = svc.build_template(year, month, with_machines=not blank)
    resp = HttpResponse(data, content_type=XLSX_MIME)
    resp['Content-Disposition'] = f'attachment; filename="PM_Plan_Template_{year}_{month:02d}.xlsx"'
    return resp


# ── Record the work done for one machine on one day ────────────────────────
@require_access('can_access_pm')
def monthplan_day(request, pk):
    day = get_object_or_404(PMPlanDay.objects.select_related('item', 'item__plan', 'recorded_by'), pk=pk)
    plan, item = day.item.plan, day.item

    if request.method == 'POST':
        form = PMDayForm(request.POST, instance=day)
        formset = PMSparePartFormSet(request.POST, instance=day)
        if form.is_valid() and formset.is_valid():
            with transaction.atomic():
                d = form.save(commit=False)
                if d.status == 'Completed':
                    if not d.completed_at:
                        d.completed_at = timezone.now()
                else:
                    d.completed_at = None
                if d.status == 'Planned':
                    d.recorded_by = None
                elif d.recorded_by_id is None:
                    d.recorded_by = request.user
                d.save()
                formset.save()
            messages.success(request, f'{item.machine_code} — {day.date:%d %b %Y}: saved ({d.status}).')
            return redirect('monthplan_detail', pk=plan.pk)
    else:
        initial = {}
        if day.status == 'Planned':
            initial['status'] = 'Completed'
        if not day.performed_by:
            initial['performed_by'] = _full_name(request.user)
        form = PMDayForm(instance=day, initial=initial)
        formset = PMSparePartFormSet(instance=day)

    return render(request, 'maintenance/monthplan_day.html', {
        'day': day, 'item': item, 'plan': plan, 'form': form, 'formset': formset,
        'is_future': day.date > timezone.localdate(),
    })


# ── Sign-off / document control ────────────────────────────────────────────
@require_access('can_manage_pm')
def monthplan_edit(request, pk):
    plan = get_object_or_404(PMMonthlyPlan, pk=pk)
    form = PMPlanSettingsForm(request.POST or None, instance=plan)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Plan details updated.')
        return redirect('monthplan_detail', pk=plan.pk)
    return render(request, 'maintenance/monthplan_edit.html', {'plan': plan, 'form': form})


# ── Export one month (audit evidence) ──────────────────────────────────────
@require_access('can_access_pm')
def monthplan_export(request, pk):
    plan = get_object_or_404(PMMonthlyPlan, pk=pk)
    resp = HttpResponse(svc.build_export(plan), content_type=XLSX_MIME)
    resp['Content-Disposition'] = f'attachment; filename="PM_Log_{plan.year}_{plan.month:02d}.xlsx"'
    return resp


# ── Delete a whole month (admin only) ──────────────────────────────────────
@admin_only
def monthplan_delete(request, pk):
    plan = get_object_or_404(PMMonthlyPlan, pk=pk)
    if request.method == 'POST':
        label = str(plan)
        plan.delete()
        messages.success(request, f'Plan {label} deleted.')
        return redirect('monthplan_list')
    s = plan.stats()
    return render(request, 'maintenance/monthplan_delete.html', {
        'plan': plan, 'stats': s,
        'recorded': s['completed'] + s['not_done'],
    })
