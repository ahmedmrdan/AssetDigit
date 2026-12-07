from django import template
register = template.Library()

@register.filter
def getitem(form, field_name):
    """Return form field by name: {{ form|getitem:'field_name' }}"""
    try:
        return form[field_name]
    except Exception:
        return ''

@register.filter
def split(value, sep=' '):
    return value.split(sep)


@register.simple_tag(takes_context=True)
def lname(context, obj, field='name'):
    """Arabic name when the UI language is Arabic and one exists, else English."""
    ar = getattr(obj, field + '_ar', '') if field else ''
    lang = context.get('CURRENT_LANG') or context.get('LANGUAGE_CODE') or ''
    return ar if (str(lang).startswith('ar') and ar) else getattr(obj, field, '')


STATUS_AR = {'New': 'جديد', 'Under Review': 'قيد المراجعة', 'Approved': 'تمت الموافقة', 'Rejected': 'مرفوض',
             'Converted': 'تم تحويله لأمر شغل', 'Open': 'مفتوح', 'In Progress': 'قيد التنفيذ', 'Completed': 'مكتمل',
             'On Hold': 'متوقف مؤقتاً', 'Cancelled': 'ملغي'}
ALARM_AR = {'Electrical Fault': 'عطل كهربائي', 'Mechanical Failure': 'عطل ميكانيكي', 'PLC/Automation Fault': 'عطل تحكم / PLC',
            'Overheat': 'ارتفاع حرارة', 'Vibration': 'اهتزاز', 'Noise/Sound': 'صوت غير طبيعي', 'Leakage': 'تسريب',
            'Safety Hazard': 'خطر على السلامة', 'Power Failure': 'انقطاع كهرباء', 'Sensor Fault': 'عطل حساس', 'Other': 'أخرى',
            'Production Stop': 'توقف إنتاج', 'Full Breakdown': 'توقف كامل', 'Partial Breakdown': 'توقف جزئي',
            'Performance Loss': 'انخفاض أداء', 'Critical': 'حرج', 'High': 'عالية', 'Medium': 'متوسطة', 'Low': 'منخفضة'}


@register.filter
def ar(value, lang):
    """{{ wr.status|ar:CURRENT_LANG }} -> Arabic label when the page is Arabic."""
    if lang != 'ar':
        return value
    return STATUS_AR.get(value) or ALARM_AR.get(value) or value
