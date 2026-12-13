"""
Inventory engine — FIFO costing.

  receive()   adds a cost layer (StockBatch)                 -> Receipt / Opening
  issue()     consumes the OLDEST layers first, cost = the layers' own prices
  restore()   puts returned parts back at the cost they left at
  adjust()    stock-count correction (+ new layer at last cost, - consumes FIFO)

Every call runs in one transaction, locks the item row, and writes a StockMovement
with the balance after it, so stock can always be explained line by line.
"""
from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.db.models import DecimalField, ExpressionWrapper, F, Q, Sum
from django.utils import timezone

from .models import (PurchaseRequest, PurchaseRequestLine, SparePartUsage, StockBatch, StockItem, StockMovement)

Q2 = Decimal('0.01')


class InventoryError(Exception):
    """A business-rule problem the user should read (not a bug)."""


def D(v, default='0'):
    try:
        return Decimal(str(v)).quantize(Q2, rounding=ROUND_HALF_UP)
    except Exception:
        return Decimal(default)


def _lock(item):
    return StockItem.objects.select_for_update().get(pk=item.pk)


def last_cost(item):
    b = item.batches.order_by('-received_at', '-id').first()
    return b.unit_cost if b else Decimal('0')


def avg_cost(item):
    """Value of what is on the shelf divided by quantity (for display only)."""
    agg = item.batches.filter(qty_left__gt=0).aggregate(
        v=Sum(ExpressionWrapper(F('qty_left') * F('unit_cost'), output_field=DecimalField())), q=Sum('qty_left'))
    return (agg['v'] / agg['q']) if agg['q'] else last_cost(item)


def _move(item, kind, qty, cost, user, **kw):
    return StockMovement.objects.create(item=item, kind=kind, qty=qty, total_cost=cost,
                                        balance_after=item.on_hand, created_by=user, **kw)


@transaction.atomic
def receive(item, qty, unit_cost, user=None, date=None, reference='', supplier='', note='', kind='Receipt'):
    qty, unit_cost = D(qty), D(unit_cost)
    if qty <= 0:
        raise InventoryError('Quantity must be more than zero.')
    if unit_cost < 0:
        raise InventoryError('Unit cost cannot be negative.')
    it = _lock(item)
    StockBatch.objects.create(item=it, received_at=date or timezone.localdate(), qty_in=qty, qty_left=qty,
                              unit_cost=unit_cost, reference=reference, supplier=supplier or it.supplier, created_by=user)
    it.on_hand += qty
    it.save(update_fields=['on_hand', 'updated_at'])
    return _move(it, kind, qty, qty * unit_cost, user, reference=reference, note=note)


def _consume(it, qty):
    """Take qty from the oldest layers. Returns the total cost."""
    cost, need = Decimal('0'), qty
    for b in it.batches.select_for_update().filter(qty_left__gt=0).order_by('received_at', 'id'):
        take = min(b.qty_left, need)
        cost += take * b.unit_cost
        b.qty_left -= take
        b.save(update_fields=['qty_left'])
        need -= take
        if need <= 0:
            break
    return cost


def _sync_wo_cost(wo):
    wo.parts_cost = sum((p.total_cost() for p in wo.parts.all()), Decimal('0'))
    wo.save(update_fields=['parts_cost'])


@transaction.atomic
def issue(item, qty, user=None, work_order=None, asset=None, reference='', note=''):
    qty = D(qty)
    if qty <= 0:
        raise InventoryError('Quantity must be more than zero.')
    it = _lock(item)
    if not it.is_active:
        raise InventoryError(f'{it.code} is inactive.')
    if qty > it.on_hand:
        raise InventoryError(f'Only {it.on_hand.normalize()} {it.unit} of {it.code} in stock — cannot issue {qty.normalize()}.')
    before = it.on_hand
    cost = _consume(it, qty)
    it.on_hand -= qty
    it.save(update_fields=['on_hand', 'updated_at'])
    if work_order and not asset:
        asset = work_order.asset
    mv = _move(it, 'Issue', qty, cost, user, work_order=work_order, asset=asset, reference=reference, note=note)
    if work_order:                                    # the work order now shows the part and its real cost
        whole = qty == qty.to_integral_value()
        SparePartUsage.objects.create(
            work_order=work_order, part_number=it.code,
            part_name=it.name if whole else f'{it.name} ({qty.normalize()} {it.unit})',
            quantity=int(qty) if whole else 1,
            unit_cost=(cost / qty).quantize(Q2) if whole else cost.quantize(Q2))
        _sync_wo_cost(work_order)
    _check_low(it, before, user)
    return mv


@transaction.atomic
def restore(movement, qty, user=None, note=''):
    """Return unused parts from an Issue back to the store, at the cost they left at."""
    qty = D(qty)
    if movement.kind != 'Issue':
        raise InventoryError('Only issued parts can be returned.')
    returned = sum((m.qty for m in StockMovement.objects.filter(item=movement.item, kind='Return',
                                                                 reference=f'RET-{movement.pk}')), Decimal('0'))
    if qty <= 0 or qty + returned > movement.qty:
        raise InventoryError(f'You can return at most {(movement.qty - returned).normalize()}.')
    unit = (movement.total_cost / movement.qty) if movement.qty else Decimal('0')
    mv = receive(movement.item, qty, unit.quantize(Q2), user=user, reference=f'RET-{movement.pk}',
                 note=note or f'Returned from issue #{movement.pk}', kind='Return')
    wo = movement.work_order
    if wo:                                            # take the returned part off the work order too
        use = wo.parts.filter(part_number=movement.item.code).order_by('-id').first()
        if use:
            if use.part_name == movement.item.name:           # whole-unit line: reduce the count
                use.quantity = max(use.quantity - int(qty), 0)
                gone = use.quantity == 0
            else:                                              # fractional line: reduce the cost
                use.unit_cost = max(use.unit_cost - (unit * qty).quantize(Q2), Decimal('0'))
                gone = use.unit_cost == 0
            use.delete() if gone else use.save()
        _sync_wo_cost(wo)
    return mv


@transaction.atomic
def adjust(item, counted, user=None, reason=''):
    """Stock count: set the shelf quantity to what was physically counted."""
    counted = D(counted)
    if counted < 0:
        raise InventoryError('Counted quantity cannot be negative.')
    if not reason.strip():
        raise InventoryError('Write the reason for the adjustment.')
    it = _lock(item)
    diff = counted - it.on_hand
    if diff == 0:
        raise InventoryError('The counted quantity equals the system quantity — nothing to adjust.')
    before = it.on_hand
    if diff > 0:
        unit = last_cost(it)
        StockBatch.objects.create(item=it, qty_in=diff, qty_left=diff, unit_cost=unit, reference='COUNT', created_by=user)
        it.on_hand += diff
        it.save(update_fields=['on_hand', 'updated_at'])
        mv = _move(it, 'Adjust+', diff, diff * unit, user, note=reason)
    else:
        cost = _consume(it, -diff)
        it.on_hand += diff
        it.save(update_fields=['on_hand', 'updated_at'])
        mv = _move(it, 'Adjust-', -diff, cost, user, note=reason)
    _check_low(it, before, user)
    return mv


def _check_low(it, before, user):
    """Alert once, when stock crosses down to the minimum."""
    if it.min_stock > 0 and before > it.min_stock and it.on_hand <= it.min_stock and it.is_active:
        try:
            from .notifications import notify_low_stock
            notify_low_stock(it, by=user)
        except Exception:
            pass


# ── queries ────────────────────────────────────────────────────────────────

def low_items(category=None):
    qs = StockItem.objects.filter(is_active=True, min_stock__gt=0, on_hand__lte=F('min_stock'))
    return qs.filter(category=category) if category else qs


def value_expr():
    return Sum(ExpressionWrapper(F('batches__qty_left') * F('batches__unit_cost'), output_field=DecimalField()))


def stock_value(category=None):
    qs = StockBatch.objects.filter(qty_left__gt=0)
    if category:
        qs = qs.filter(item__category=category)
    return qs.aggregate(v=Sum(ExpressionWrapper(F('qty_left') * F('unit_cost'), output_field=DecimalField())))['v'] or Decimal('0')


def suggested_qty(item):
    if item.reorder_qty > 0:
        return item.reorder_qty
    return max(item.min_stock * 2 - item.on_hand, item.min_stock or Decimal('1'))


def dashboard_data():
    since = timezone.now() - timezone.timedelta(days=30)
    items = StockItem.objects.filter(is_active=True)
    issued = StockMovement.objects.filter(kind='Issue', date__gte=since)
    by_item = issued.values('item__code', 'item__name').annotate(c=Sum('total_cost'), q=Sum('qty')).order_by('-c')[:6]
    by_asset = issued.exclude(asset=None).values('asset__asset_id', 'asset__name').annotate(c=Sum('total_cost')).order_by('-c')[:6]
    return {
        'n_items': items.count(),
        'n_mech': items.filter(category='Mechanical').count(), 'n_elec': items.filter(category='Electrical').count(),
        'value': stock_value(), 'value_mech': stock_value('Mechanical'), 'value_elec': stock_value('Electrical'),
        'n_low': low_items().exclude(on_hand__lte=0).count(), 'n_out': items.filter(on_hand__lte=0, min_stock__gt=0).count(),
        'low': list(low_items().order_by('on_hand')[:8]),
        'critical_short': items.filter(is_critical=True, on_hand__lte=F('min_stock')).count(),
        'spent_30d': issued.aggregate(c=Sum('total_cost'))['c'] or Decimal('0'),
        'by_item': list(by_item), 'by_asset': list(by_asset),
        'recent': list(StockMovement.objects.select_related('item', 'work_order', 'created_by')[:10]),
        'open_requests': PurchaseRequest.objects.filter(status__in=['Draft', 'Submitted', 'Approved', 'Ordered', 'Partial']).count(),
    }


# ── purchase requests ──────────────────────────────────────────────────────

@transaction.atomic
def create_request(user, items=None, reason='', priority='Normal'):
    """Draft purchase request; with no items given, it lists everything below minimum."""
    items = list(items) if items is not None else list(low_items().order_by('category', 'code'))
    if not items:
        raise InventoryError('Nothing to order — no item is below its minimum.')
    pr = PurchaseRequest.objects.create(requested_by=user, reason=reason or 'Restock items below minimum stock', priority=priority)
    for it in items:
        PurchaseRequestLine.objects.create(request=pr, item=it, qty=suggested_qty(it), est_unit_cost=last_cost(it))
    return pr


@transaction.atomic
def receive_request(pr, quantities, unit_costs, user, reference=''):
    """quantities / unit_costs: {line_id: Decimal}. Creates cost layers and moves the status on."""
    got = 0
    for ln in pr.lines.select_related('item'):
        q = D(quantities.get(ln.pk, 0))
        if q <= 0:
            continue
        if q > ln.qty_open + Decimal('0.0001') and ln.qty_open > 0 and q > ln.qty_open * Decimal('1.5'):
            raise InventoryError(f'{ln.item.code}: receiving {q} but only {ln.qty_open} is open on the request.')
        cost = D(unit_costs.get(ln.pk, ln.est_unit_cost))
        receive(ln.item, q, cost, user=user, reference=reference or pr.order_ref or pr.number,
                note=f'Received on {pr.number}')
        ln.qty_received += q
        ln.save(update_fields=['qty_received'])
        got += 1
    if not got:
        raise InventoryError('Enter at least one received quantity.')
    done = all(l.qty_received >= l.qty for l in pr.lines.all())
    pr.status = 'Received' if done else 'Partial'
    pr.save(update_fields=['status'])
    return pr
