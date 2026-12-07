"""
Inventory (spare parts) — mechanical & electrical stores, FIFO costing, reorder alerts, purchase requests.

  can_access_inventory  : see stock, issue parts to work orders, return parts, raise purchase requests
  can_manage_inventory  : add/edit items, receive, count-adjust, import Excel, approve & receive purchase requests
Viewer-role users can look but never change stock.
"""
import io
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import F, Q
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from . import inventory_import as imp
from . import inventory_service as inv
from . import notifications as notif
from .decorators import require_access
from .forms import StockItemForm
from .models import (Asset, PurchaseRequest, PurchaseRequestLine, StockBatch, StockItem, StockMovement, WorkOrder)


def _profile(user):
    return getattr(user, 'profile', None)


def can_manage(user):
    p = _profile(user)
    return bool(user.is_staff or (p and p.can_manage_inventory))


def can_write(user):
    p = _profile(user)
    return bool(user.is_staff or (p and p.role not in ('viewer', 'operator')))


def _deny(request, en, ar=''):
    return render(request, 'maintenance/access_denied.html', {
        'reason': 'no_permission', 'message_en': en, 'message_ar': ar or en,
        'page_en': 'Inventory', 'page_ar': 'المخزن'}, status=403)


def _need_manage(request):
    return None if can_manage(request.user) else _deny(
        request, 'This action needs the "Inventory management" permission.', 'هذا الإجراء يتطلب صلاحية إدارة المخزن.')


def _need_write(request):
    return None if can_write(request.user) else _deny(
        request, 'Your role is read-only for inventory.', 'صلاحيتك للقراءة فقط في المخزن.')


def _dec(v, default=None):
    try:
        v = str(v or '').strip().replace(',', '')
        return Decimal(v) if v != '' else default
    except InvalidOperation:
        return default


def _ctx(request, **kw):
    kw.update(can_manage=can_manage(request.user), can_write=can_write(request.user),
              low_count=inv.low_items().count())
    return kw


# ── dashboard ──────────────────────────────────────────────────────────────

@require_access('can_access_inventory')
def inv_dashboard(request):
    return render(request, 'maintenance/inv_dashboard.html', _ctx(request, d=inv.dashboard_data()))


# ── items ──────────────────────────────────────────────────────────────────

def _filtered_items(request):
    qs = StockItem.objects.all()
    g = request.GET
    q = (g.get('q') or '').strip()
    if q:
        qs = qs.filter(Q(code__icontains=q) | Q(name__icontains=q) | Q(name_ar__icontains=q) | Q(part_number__icontains=q)
                       | Q(group__icontains=q) | Q(location__icontains=q))
    if g.get('store') in ('Mechanical', 'Electrical'):
        qs = qs.filter(category=g['store'])
    if g.get('group'):
        qs = qs.filter(group=g['group'])
    st = g.get('status', 'active')
    qs = {'low': qs.filter(is_active=True, min_stock__gt=0, on_hand__lte=F('min_stock')),
          'out': qs.filter(is_active=True, on_hand__lte=0),
          'critical': qs.filter(is_active=True, is_critical=True),
          'inactive': qs.filter(is_active=False), 'all': qs}.get(st, qs.filter(is_active=True))
    return qs


@require_access('can_access_inventory')
def inv_items(request):
    qs = _filtered_items(request).annotate(value=inv.value_expr())
    page = Paginator(qs, 50).get_page(request.GET.get('page'))
    groups = StockItem.objects.exclude(group='').values_list('group', flat=True).distinct().order_by('group')
    qd = request.GET.copy()
    qd.pop('page', None)
    return render(request, 'maintenance/inv_items.html', _ctx(
        request, page=page, groups=groups, q=request.GET, qs=qd.urlencode(), total=qs.count()))


@require_access('can_access_inventory')
def inv_item_detail(request, pk):
    it = get_object_or_404(StockItem, pk=pk)
    batches = it.batches.filter(qty_left__gt=0)
    moves = it.movements.select_related('work_order', 'asset', 'created_by')[:60]
    value = sum((b.qty_left * b.unit_cost for b in batches), Decimal('0'))
    since = timezone.now() - timezone.timedelta(days=365)
    used12 = sum((m.qty for m in it.movements.filter(kind='Issue', date__gte=since)), Decimal('0'))
    openreq = PurchaseRequestLine.objects.filter(item=it, request__status__in=['Draft', 'Submitted', 'Approved', 'Ordered', 'Partial']).select_related('request')
    return render(request, 'maintenance/inv_item_detail.html', _ctx(
        request, it=it, batches=batches, moves=moves, value=value, used12=used12, openreq=openreq,
        avg=inv.avg_cost(it), last=inv.last_cost(it)))


def _save_item(request, instance=None):
    form = StockItemForm(request.POST or None, instance=instance)
    if request.method == 'POST' and form.is_valid():
        it = form.save()
        oq = form.cleaned_data.get('opening_qty')
        if not instance and oq and oq > 0:
            inv.receive(it, oq, form.cleaned_data.get('opening_cost') or 0, user=request.user,
                        reference='OPENING', note='Opening balance', kind='Opening')
        messages.success(request, f'{"Saved" if instance else "Added"} {it.code}.')
        return redirect('inv_item_detail', pk=it.pk), form
    return None, form


@require_access('can_access_inventory')
def inv_item_add(request):
    deny = _need_manage(request)
    if deny:
        return deny
    resp, form = _save_item(request)
    return resp or render(request, 'maintenance/inv_item_form.html', _ctx(request, form=form, title='New item', new=True))


@require_access('can_access_inventory')
def inv_item_edit(request, pk):
    deny = _need_manage(request)
    if deny:
        return deny
    it = get_object_or_404(StockItem, pk=pk)
    resp, form = _save_item(request, it)
    if not resp:
        form.fields.pop('opening_qty'); form.fields.pop('opening_cost')
    return resp or render(request, 'maintenance/inv_item_form.html', _ctx(request, form=form, title=f'Edit {it.code}', it=it))


@require_POST
@require_access('can_access_inventory')
def inv_item_toggle(request, pk):
    deny = _need_manage(request)
    if deny:
        return deny
    it = get_object_or_404(StockItem, pk=pk)
    it.is_active = not it.is_active
    it.save(update_fields=['is_active'])
    messages.success(request, f'{it.code} is now {"active" if it.is_active else "inactive"}.')
    return redirect('inv_item_detail', pk=pk)


@require_POST
@require_access('can_access_inventory')
def inv_item_delete(request, pk):
    deny = _need_manage(request)
    if deny:
        return deny
    it = get_object_or_404(StockItem, pk=pk)
    if it.movements.exists() or it.request_lines.exists():
        messages.error(request, 'This item has stock history, so it cannot be deleted. Make it inactive instead.')
        return redirect('inv_item_detail', pk=pk)
    code = it.code
    it.delete()
    messages.success(request, f'Deleted {code}.')
    return redirect('inv_items')


@require_access('can_access_inventory')
def inv_api_items(request):
    q = (request.GET.get('q') or '').strip()
    qs = StockItem.objects.filter(is_active=True)
    if q:
        qs = qs.filter(Q(code__icontains=q) | Q(name__icontains=q) | Q(name_ar__icontains=q) | Q(part_number__icontains=q))
    out = [{'id': i.pk, 'code': i.code, 'name': i.name, 'unit': i.unit, 'on_hand': str(i.on_hand.normalize()),
            'store': i.category, 'location': i.location, 'cost': str(inv.last_cost(i))} for i in qs.order_by('code')[:15]]
    return JsonResponse({'items': out})


# ── stock transactions ─────────────────────────────────────────────────────

def _open_wos():
    return WorkOrder.objects.exclude(status__in=['Completed', 'Cancelled']).select_related('asset').order_by('-id')[:200]


@require_access('can_access_inventory')
def inv_issue(request):
    deny = _need_write(request)
    if deny:
        return deny
    pre = StockItem.objects.filter(pk=request.GET.get('item') or 0).first()
    sel_wo = request.GET.get('wo', '')
    if request.method == 'POST':
        it = StockItem.objects.filter(pk=request.POST.get('item') or 0).first()
        qty = _dec(request.POST.get('qty'))
        wo = WorkOrder.objects.filter(pk=request.POST.get('work_order') or 0).first()
        asset = Asset.objects.filter(pk=request.POST.get('asset') or 0).first()
        note = request.POST.get('note', '').strip()[:300]
        err = None
        if not it:
            err = 'Choose the part.'
        elif not qty or qty <= 0:
            err = 'Enter the quantity.'
        elif not wo and not asset and not note:
            err = 'Choose the work order or the machine the part is for (or write a note).'
        if not err:
            try:
                mv = inv.issue(it, qty, user=request.user, work_order=wo, asset=asset, note=note)
                messages.success(request, f'Issued {mv.qty.normalize()} {it.unit} of {it.code}'
                                          f'{" to " + wo.wo_number if wo else ""} — cost {mv.total_cost:,.2f} EGP (FIFO). {it.on_hand.normalize()} left.')
                return redirect(f'/inventory/issue/?item={it.pk}' + (f'&wo={wo.pk}' if wo else '') if request.POST.get('again') else '/inventory/items/%d/' % it.pk)
            except inv.InventoryError as e:
                err = str(e)
        messages.error(request, err)
        pre, sel_wo = it or pre, request.POST.get('work_order', '')
    return render(request, 'maintenance/inv_issue.html', _ctx(
        request, pre=pre, wos=_open_wos(), assets=Asset.objects.order_by('name'), sel_wo=str(sel_wo), p=request.POST))


@require_access('can_access_inventory')
def inv_receive(request):
    deny = _need_manage(request)
    if deny:
        return deny
    pre = StockItem.objects.filter(pk=request.GET.get('item') or 0).first()
    if request.method == 'POST':
        it = StockItem.objects.filter(pk=request.POST.get('item') or 0).first()
        qty, cost = _dec(request.POST.get('qty')), _dec(request.POST.get('unit_cost'), Decimal('0'))
        try:
            if not it:
                raise inv.InventoryError('Choose the part.')
            date = timezone.datetime.strptime(request.POST.get('date') or str(timezone.localdate()), '%Y-%m-%d').date()
            mv = inv.receive(it, qty or 0, cost, user=request.user, date=date, reference=request.POST.get('reference', '')[:100],
                             supplier=request.POST.get('supplier', '')[:150])
            messages.success(request, f'Received {mv.qty.normalize()} {it.unit} of {it.code} at {cost:,.2f} EGP. Stock is now {it.on_hand.normalize()}.')
            return redirect('/inventory/receive/' if request.POST.get('again') else f'/inventory/items/{it.pk}/')
        except (inv.InventoryError, ValueError) as e:
            messages.error(request, str(e) if isinstance(e, inv.InventoryError) else 'Check the date.')
            pre = it or pre
    return render(request, 'maintenance/inv_receive.html', _ctx(request, pre=pre, today=timezone.localdate(), p=request.POST))


@require_POST
@require_access('can_access_inventory')
def inv_adjust(request, pk):
    deny = _need_manage(request)
    if deny:
        return deny
    it = get_object_or_404(StockItem, pk=pk)
    try:
        mv = inv.adjust(it, _dec(request.POST.get('counted'), Decimal('-1')), user=request.user, reason=request.POST.get('reason', ''))
        messages.success(request, f'Stock count saved: {it.code} adjusted by {mv.signed_qty:+,.2f} {it.unit}.')
    except inv.InventoryError as e:
        messages.error(request, str(e))
    return redirect('inv_item_detail', pk=pk)


@require_POST
@require_access('can_access_inventory')
def inv_return(request, pk):
    deny = _need_write(request)
    if deny:
        return deny
    mv = get_object_or_404(StockMovement, pk=pk)
    try:
        inv.restore(mv, _dec(request.POST.get('qty'), Decimal('0')), user=request.user, note=request.POST.get('note', '')[:300])
        messages.success(request, f'Returned to store: {mv.item.code}.')
    except inv.InventoryError as e:
        messages.error(request, str(e))
    return redirect('inv_item_detail', pk=mv.item_id)


# ── movements / low stock / exports ────────────────────────────────────────

def _movements(request):
    qs = StockMovement.objects.select_related('item', 'work_order', 'asset', 'created_by')
    g = request.GET
    if g.get('kind'):
        qs = qs.filter(kind=g['kind'])
    if g.get('store') in ('Mechanical', 'Electrical'):
        qs = qs.filter(item__category=g['store'])
    if g.get('q'):
        qs = qs.filter(Q(item__code__icontains=g['q']) | Q(item__name__icontains=g['q']) | Q(reference__icontains=g['q'])
                       | Q(work_order__wo_number__icontains=g['q']))
    for key, lookup in (('from', 'date__date__gte'), ('to', 'date__date__lte')):
        if g.get(key):
            try:
                qs = qs.filter(**{lookup: timezone.datetime.strptime(g[key], '%Y-%m-%d').date()})
            except ValueError:
                pass
    return qs


@require_access('can_access_inventory')
def inv_movements(request):
    qs = _movements(request)
    page = Paginator(qs, 60).get_page(request.GET.get('page'))
    qd = request.GET.copy()
    qd.pop('page', None)
    return render(request, 'maintenance/inv_movements.html', _ctx(
        request, page=page, q=request.GET, qs=qd.urlencode(), kinds=StockMovement.KIND_CHOICES))


def _xlsx(headers, rows, title):
    wb = Workbook()
    ws = wb.active
    ws.title = title[:30]
    ws.append(headers)
    for c in ws[1]:
        c.font = Font(bold=True, color='FFFFFF')
        c.fill = PatternFill('solid', fgColor='1E3A5F')
    for r in rows:
        ws.append(r)
    for i in range(1, len(headers) + 1):
        ws.column_dimensions[get_column_letter(i)].width = 16
    ws.freeze_panes = 'A2'
    buf = io.BytesIO()
    wb.save(buf)
    resp = HttpResponse(buf.getvalue(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    resp['Content-Disposition'] = f'attachment; filename="{title.replace(" ", "_")}_{timezone.localdate()}.xlsx"'
    return resp


@require_access('can_access_inventory')
def inv_export_movements(request):
    rows = [[timezone.localtime(m.date).strftime('%Y-%m-%d %H:%M'), m.item.code, m.item.name, m.item.category, m.get_kind_display(),
             float(m.signed_qty), float(m.total_cost), float(m.balance_after), m.work_order.wo_number if m.work_order else '',
             m.asset.name if m.asset else '', m.reference, m.note, m.created_by.get_full_name() or m.created_by.username if m.created_by else '']
            for m in _movements(request)[:20000]]
    return _xlsx(['Date', 'Code', 'Description', 'Store', 'Type', 'Qty (+/-)', 'Cost EGP', 'Balance after', 'Work order', 'Machine',
                  'Reference', 'Note', 'By'], rows, 'Stock movements')


@require_access('can_access_inventory')
def inv_export_items(request):
    rows = []
    for i in _filtered_items(request).annotate(value=inv.value_expr()):
        rows.append([i.code, i.name, i.category, i.group, i.unit, float(i.on_hand), float(i.min_stock), float(i.reorder_qty),
                     float(i.value or 0), i.location, i.supplier, i.manufacturer, i.part_number, 'Y' if i.is_critical else '',
                     {'ok': 'OK', 'low': 'LOW', 'out': 'OUT'}[i.status]])
    return _xlsx(['Code', 'Description', 'Store', 'Group', 'Unit', 'On hand', 'Minimum', 'Reorder qty', 'Value EGP', 'Location',
                  'Supplier', 'Manufacturer', 'Part number', 'Critical', 'Status'], rows, 'Stock list')


@require_access('can_access_inventory')
def inv_valuation_print(request):
    items = list(StockItem.objects.filter(is_active=True, on_hand__gt=0).annotate(value=inv.value_expr()).order_by('category', 'group', 'code'))
    stores = []
    for store, label in StockItem.CATEGORY_CHOICES:
        rows = [i for i in items if i.category == store]
        stores.append({'name': label, 'rows': rows, 'value': sum((i.value or 0 for i in rows), Decimal('0'))})
    return render(request, 'maintenance/inv_valuation_print.html', {
        'stores': stores, 'total': sum((s['value'] for s in stores), Decimal('0')), 'now': timezone.localtime(),
        'user_name': request.user.get_full_name() or request.user.username})


@require_access('can_access_inventory')
def inv_low(request):
    items = inv.low_items().order_by('category', 'on_hand')
    return render(request, 'maintenance/inv_low.html', _ctx(
        request, items=[(i, inv.suggested_qty(i)) for i in items], open_lines={l.item_id: l.request.number for l in PurchaseRequestLine.objects.filter(
            request__status__in=['Draft', 'Submitted', 'Approved', 'Ordered', 'Partial'], item__in=items).select_related('request')}))


# ── purchase requests ──────────────────────────────────────────────────────

@require_access('can_access_inventory')
def inv_requests(request):
    qs = PurchaseRequest.objects.select_related('requested_by').prefetch_related('lines')
    st = request.GET.get('status', 'open')
    qs = qs.filter(status__in=['Draft', 'Submitted', 'Approved', 'Ordered', 'Partial']) if st == 'open' else (qs if st == 'all' else qs.filter(status=st))
    return render(request, 'maintenance/inv_requests.html', _ctx(request, items=qs[:100], st=st, tabs=[("open","Open"),("all","All"),("Draft","Draft"),("Submitted","Waiting approval"),("Approved","Approved"),("Received","Received"),("Rejected","Rejected")]))


@require_access('can_access_inventory')
def inv_request_new(request):
    deny = _need_write(request)
    if deny:
        return deny
    low = [(i, inv.suggested_qty(i), inv.last_cost(i)) for i in inv.low_items().order_by('category', 'code')]
    if request.method == 'POST':
        lines = []
        for key in request.POST:
            if key.startswith('qty_'):
                pk = key[4:]
                q = _dec(request.POST[key])
                if q and q > 0 and (request.POST.get('use_' + pk) or pk.startswith('x')):
                    it = StockItem.objects.filter(pk=request.POST.get('item_' + pk) if pk.startswith('x') else pk).first()
                    if it:
                        lines.append((it, q))
        if not lines:
            messages.error(request, 'Select at least one item with a quantity.')
        else:
            pr = PurchaseRequest.objects.create(requested_by=request.user, reason=request.POST.get('reason', '')[:1000],
                                                priority=request.POST.get('priority') if request.POST.get('priority') in ('Normal', 'Urgent', 'Critical') else 'Normal')
            merged = {}
            for it, q in lines:
                merged[it] = merged.get(it, Decimal('0')) + q
            for it, q in merged.items():
                PurchaseRequestLine.objects.create(request=pr, item=it, qty=q, est_unit_cost=inv.last_cost(it))
            messages.success(request, f'{pr.number} created as a draft. Check the lines, then submit it for approval.')
            return redirect('inv_request_detail', pk=pr.pk)
    return render(request, 'maintenance/inv_request_new.html', _ctx(request, low=low, extra=range(1, 4)))


@require_access('can_access_inventory')
def inv_request_detail(request, pk):
    pr = get_object_or_404(PurchaseRequest.objects.select_related('requested_by', 'decided_by'), pk=pk)
    lines = list(pr.lines.select_related('item'))
    return render(request, 'maintenance/inv_request_detail.html', _ctx(
        request, pr=pr, lines=lines, total=sum((l.qty * l.est_unit_cost for l in lines), Decimal('0')),
        mine=pr.requested_by_id == request.user.id))


@require_POST
@require_access('can_access_inventory')
def inv_request_action(request, pk, action):
    pr = get_object_or_404(PurchaseRequest, pk=pk)
    user, note = request.user, request.POST.get('note', '').strip()[:300]
    mine = pr.requested_by_id == user.id
    ok = False
    if action == 'submit' and pr.status == 'Draft' and (mine or can_manage(user)):
        pr.status, pr.submitted_at, ok = 'Submitted', timezone.now(), True
        for lid, q in ((k[2:], _dec(v)) for k, v in request.POST.items() if k.startswith('q_')):
            PurchaseRequestLine.objects.filter(pk=lid, request=pr).update(**({'qty': q} if q and q > 0 else {}))
    elif action == 'cancel' and pr.status in ('Draft', 'Submitted') and (mine or can_manage(user)):
        pr.status, ok = 'Cancelled', True
    elif action in ('approve', 'reject') and pr.status == 'Submitted' and can_manage(user):
        if action == 'reject' and not note:
            messages.error(request, 'Write the reason for rejecting.')
            return redirect('inv_request_detail', pk=pk)
        pr.status = 'Approved' if action == 'approve' else 'Rejected'
        pr.decided_by, pr.decided_at, pr.decision_note, ok = user, timezone.now(), note, True
    elif action == 'ordered' and pr.status == 'Approved' and can_manage(user):
        pr.status, pr.order_ref, ok = 'Ordered', request.POST.get('order_ref', '')[:100], True
    if not ok:
        messages.error(request, 'That action is not available for this request.')
        return redirect('inv_request_detail', pk=pk)
    pr.save()
    if action == 'submit':
        notif.notify_pr_submitted(pr)
    elif action in ('approve', 'reject'):
        notif.notify_pr_decision(pr)
    messages.success(request, f'{pr.number}: {pr.get_status_display()}.')
    return redirect('inv_request_detail', pk=pk)


@require_access('can_access_inventory')
def inv_request_receive(request, pk):
    deny = _need_manage(request)
    if deny:
        return deny
    pr = get_object_or_404(PurchaseRequest, pk=pk)
    if pr.status not in ('Approved', 'Ordered', 'Partial'):
        messages.error(request, 'Only approved / ordered requests can be received.')
        return redirect('inv_request_detail', pk=pk)
    lines = list(pr.lines.select_related('item'))
    if request.method == 'POST':
        qs = {l.pk: _dec(request.POST.get(f'rq_{l.pk}'), Decimal('0')) for l in lines}
        cs = {l.pk: _dec(request.POST.get(f'rc_{l.pk}'), l.est_unit_cost) for l in lines}
        try:
            inv.receive_request(pr, qs, cs, request.user, reference=request.POST.get('reference', '')[:100])
            messages.success(request, f'Goods received on {pr.number}. Stock and FIFO cost layers updated.')
            return redirect('inv_request_detail', pk=pk)
        except inv.InventoryError as e:
            messages.error(request, str(e))
    return render(request, 'maintenance/inv_request_receive.html', _ctx(request, pr=pr, lines=lines))


@require_access('can_access_inventory')
def inv_request_print(request, pk):
    pr = get_object_or_404(PurchaseRequest.objects.select_related('requested_by', 'decided_by'), pk=pk)
    lines = list(pr.lines.select_related('item'))
    return render(request, 'maintenance/inv_request_print.html', {
        'pr': pr, 'lines': lines, 'total': sum((l.qty * l.est_unit_cost for l in lines), Decimal('0')), 'now': timezone.localtime()})


# ── Excel import ───────────────────────────────────────────────────────────

@require_access('can_access_inventory')
def inv_import(request):
    deny = _need_manage(request)
    if deny:
        return deny
    if request.method == 'POST' and request.FILES.get('file'):
        f = request.FILES['file']
        if not f.name.lower().endswith(('.xlsx', '.xlsm')):
            messages.error(request, 'Upload an Excel .xlsx file (open the old .xls in Excel and Save As .xlsx).')
        elif f.size > 8 * 1024 * 1024:
            messages.error(request, 'The file is larger than 8 MB.')
        else:
            sheets, problems = imp.read_workbook(f, request.POST.get('store') if request.POST.get('store') in ('Mechanical', 'Electrical') else 'Mechanical')
            rows = imp.validate(sheets)
            for p in problems:
                messages.warning(request, p)
            if not rows:
                messages.error(request, 'No part rows were found. Download the template to see the expected columns.')
            else:
                request.session['inv_import'] = rows
                return render(request, 'maintenance/inv_import_preview.html', _ctx(
                    request, rows=rows[:200], more=max(len(rows) - 200, 0), sm=imp.summarize(rows), sheets=sheets,
                    errors=[r for r in rows if r['action'] == 'error'][:50]))
    return render(request, 'maintenance/inv_import.html', _ctx(request))


@require_POST
@require_access('can_access_inventory')
def inv_import_confirm(request):
    deny = _need_manage(request)
    if deny:
        return deny
    rows = request.session.pop('inv_import', None)
    if not rows:
        messages.error(request, 'The preview expired. Upload the file again.')
        return redirect('inv_import')
    res = imp.commit(rows, request.user, qty_mode='set' if request.POST.get('qty_mode') == 'set' else 'ignore')
    messages.success(request, f'Import finished: {res["created"]} new items, {res["updated"]} updated'
                              f'{", " + str(res["adjusted"]) + " stock quantities adjusted" if res["adjusted"] else ""}.')
    return redirect('inv_items')


@require_access('can_access_inventory')
def inv_import_template(request):
    resp = HttpResponse(imp.template_workbook(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    resp['Content-Disposition'] = 'attachment; filename="Spare_parts_import_template.xlsx"'
    return resp
