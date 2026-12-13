"""Work-request -> work-order conversion, shared by the website and the mobile app."""
from django.utils import timezone

from . import notifications as notif_service
from .models import WorkOrder


def convert_wr(wr, user, data):
    """Create the work order for a request, link them, mark the asset and tell everyone concerned."""
    description = f"""
CONVERTED FROM WORK REQUEST: {wr.wr_number}
{'=' * 50}
ALARM TYPE    : {wr.alarm_type}
ALARM CODE    : {wr.alarm_code or 'N/A'}
BREAKDOWN TYPE: {wr.breakdown_type}
BREAKDOWN TIME: {wr.breakdown_time.strftime('%d/%m/%Y %H:%M')}
DOWNTIME      : {wr.downtime_hours or 'N/A'} hours
LOCATION      : {wr.location or (wr.asset.location if wr.asset else 'N/A')}
REPORTED BY   : {wr.reported_by} ({wr.reporter_department or 'N/A'}) — {wr.reporter_phone or ''}
{'=' * 50}
PROBLEM DESCRIPTION:
{wr.description}

SYMPTOMS OBSERVED:
{wr.symptoms or 'N/A'}

PRODUCTION IMPACT:
{wr.production_impact or 'N/A'}
    """.strip()

    wo = WorkOrder.objects.create(
        title=f"[{wr.alarm_type}] {wr.title}",
        asset=wr.asset,
        wo_type=data['wo_type'],
        priority=data['priority'],
        status='Open',
        assigned_to=data['assigned_to'],
        due_date=data['due_date'],
        estimated_hours=data['estimated_hours'],
        labor_cost=data.get('labor_cost') or 0,
        description=description,
        notes=data.get('review_notes', ''),
        created_by=user,
    )
    wr.converted_to_wo = wo
    wr.status = 'Converted'
    wr.reviewed_by = user
    wr.reviewed_at = timezone.now()
    wr.review_notes = data.get('review_notes', '')
    wr.save()
    if wr.asset:
        wr.asset.status = 'Under Maintenance'
        wr.asset.save()
    notif_service.notify_wr_converted(wr, wo, converted_by=user)
    return wo
