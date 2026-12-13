from django import forms
from django.forms import inlineformset_factory
from .models import StockItem
from .models import BDAFishboneCause, BDAFmeaRow, BDATimelineEvent
from .models import (Asset, WorkOrder, PMSchedule, SparePartUsage, WorkRequest,
                     CompanySettings, PredictiveRecord, ProactiveAction,
                     BreakdownAnalysis, Facility, FacilityServiceRequest)


class CompanySettingsForm(forms.ModelForm):
    class Meta:
        model = CompanySettings
        fields = [
            'factory_name', 'factory_name_ar', 'location', 'location_ar',
            'logo_text', 'phone', 'email', 'website',
            'welcome_message', 'welcome_message_ar',
        ]
        widgets = {
            'welcome_message':    forms.TextInput(attrs={'placeholder': 'e.g. Welcome to our maintenance system'}),
            'welcome_message_ar': forms.TextInput(attrs={'placeholder': 'مثال: مرحباً بكم في نظام الصيانة', 'dir': 'rtl'}),
            'factory_name_ar':    forms.TextInput(attrs={'dir': 'rtl'}),
            'location_ar':        forms.TextInput(attrs={'dir': 'rtl'}),
        }


class AssetForm(forms.ModelForm):
    class Meta:
        model = Asset
        fields = [
            'asset_id', 'name', 'category', 'location', 'status',
            'manufacturer', 'model_number', 'serial_number',
            'purchase_date', 'last_pm_date', 'notes'
        ]
        widgets = {
            'purchase_date': forms.DateInput(attrs={'type': 'date'}),
            'last_pm_date':  forms.DateInput(attrs={'type': 'date'}),
            'notes': forms.Textarea(attrs={'rows': 3}),
        }


class WorkOrderForm(forms.ModelForm):
    class Meta:
        model = WorkOrder
        fields = [
            'title', 'asset', 'wo_type', 'priority', 'status',
            'assigned_to', 'due_date', 'estimated_hours', 'actual_hours',
            'labor_cost', 'description', 'notes'
        ]
        widgets = {
            'due_date':    forms.DateInput(attrs={'type': 'date'}),
            'description': forms.Textarea(attrs={'rows': 3}),
            'notes':       forms.Textarea(attrs={'rows': 2}),
        }


class PMScheduleForm(forms.ModelForm):
    class Meta:
        model = PMSchedule
        fields = [
            'task_name', 'asset', 'frequency', 'next_due',
            'assigned_to', 'estimated_hours', 'instructions', 'status'
        ]
        widgets = {
            'next_due':     forms.DateInput(attrs={'type': 'date'}),
            'instructions': forms.Textarea(attrs={'rows': 3}),
        }


class WorkRequestForm(forms.ModelForm):
    class Meta:
        model = WorkRequest
        fields = [
            'title', 'asset', 'location', 'alarm_type', 'alarm_code',
            'breakdown_type', 'priority', 'description', 'symptoms',
            'production_impact', 'reported_by', 'reporter_phone',
            'reporter_department', 'breakdown_time', 'downtime_hours',
        ]
        widgets = {
            'breakdown_time':    forms.DateTimeInput(attrs={'type': 'datetime-local'}),
            'description':       forms.Textarea(attrs={'rows': 3}),
            'symptoms':          forms.Textarea(attrs={'rows': 2}),
            'production_impact': forms.Textarea(attrs={'rows': 2}),
        }


class WRConvertForm(forms.Form):
    """Form shown when converting a Work Request to a Work Order."""
    assigned_to     = forms.CharField(max_length=100, label='Assigned Technician')
    due_date        = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}), label='Due Date')
    estimated_hours = forms.DecimalField(max_digits=5, decimal_places=1, label='Estimated Hours')
    wo_type         = forms.ChoiceField(choices=WorkOrder.TYPE_CHOICES, initial='Corrective', label='WO Type')
    priority        = forms.ChoiceField(choices=WorkOrder.PRIORITY_CHOICES, label='Priority')
    labor_cost      = forms.DecimalField(max_digits=10, decimal_places=2, initial=0, required=False, label='Estimated Labor Cost (EGP)')
    review_notes    = forms.CharField(widget=forms.Textarea(attrs={'rows': 2}), required=False, label='Review Notes')


class SparePartUsageForm(forms.ModelForm):
    class Meta:
        model = SparePartUsage
        fields = ['part_name', 'part_number', 'quantity', 'unit_cost']


# ── USER MANAGEMENT FORMS ─────────────────────────────────────────────────

ROLE_CHOICES = [
    ('admin',        'Administrator — Full Access'),
    ('section_head', 'Section Head — Full Access'),
    ('engineer',     'Maintenance Engineer'),
    ('technician',   'Technician'),
    ('operator',     'Operator'),
    ('viewer',       'Viewer (Read Only)'),
]

PAGE_HELP = {
    'can_access_dashboard':   'Can view the main dashboard',
    'can_access_assets':      'Can view assets list and details',
    'can_access_workrequest': 'Can view work requests',
    'can_access_workorder':   'Can view work orders',
    'can_access_pm':          'Can view PM schedule',
    'can_access_reports':     'Can view reports and analytics',
    'can_create_wr':          'Can submit new work requests',
    'can_convert_wr':         'Can convert work requests to work orders',
    'can_create_wo':          'Can create and edit work orders',
    'can_close_wo':           'Can update work order status / close WOs',
    'can_manage_assets':      'Can add, edit, and delete assets',
    'can_manage_pm':          'Can add, edit, and delete PM tasks',
}


class UserCreateForm(forms.Form):
    # Account
    username   = forms.CharField(max_length=150, label='Username')
    password   = forms.CharField(widget=forms.PasswordInput, label='Password')
    first_name = forms.CharField(max_length=100, label='First Name', required=False)
    last_name  = forms.CharField(max_length=100, label='Last Name', required=False)
    email      = forms.EmailField(required=False, label='Email')

    # Profile
    role        = forms.ChoiceField(choices=ROLE_CHOICES, label='Role')
    employee_id = forms.CharField(max_length=50, required=False, label='Employee ID')
    department  = forms.CharField(max_length=100, required=False, label='Department')
    position    = forms.CharField(max_length=100, required=False, label='Job Position / Title',
                                  help_text='e.g. Senior Maintenance Engineer, Production Supervisor')
    phone       = forms.CharField(max_length=30, required=False, label='Phone')

    # Page Access
    can_access_dashboard   = forms.BooleanField(required=False, initial=True,  label='Dashboard')
    can_access_assets      = forms.BooleanField(required=False, label='Assets')
    can_access_workrequest = forms.BooleanField(required=False, label='Work Requests')
    can_access_workorder   = forms.BooleanField(required=False, label='Work Orders')
    can_access_pm          = forms.BooleanField(required=False, label='PM Schedule')
    can_access_reports     = forms.BooleanField(required=False, label='Reports')

    # Action Permissions
    can_create_wr      = forms.BooleanField(required=False, label='Submit Work Requests')
    can_convert_wr     = forms.BooleanField(required=False, label='Convert WR → WO')
    can_create_wo      = forms.BooleanField(required=False, label='Create/Edit Work Orders')
    can_close_wo       = forms.BooleanField(required=False, label='Close / Update WO Status')
    can_manage_assets  = forms.BooleanField(required=False, label='Add/Edit Assets')
    can_manage_pm      = forms.BooleanField(required=False, label='Manage PM Tasks')
    can_access_safety  = forms.BooleanField(required=False, label='Access Safety Permits')
    can_approve_safety = forms.BooleanField(required=False, label='Approve/Reject Safety Permits')

    # ISO & Advanced Module Access
    can_access_iso           = forms.BooleanField(required=False, label='ISO Dashboard')
    can_access_calibration   = forms.BooleanField(required=False, label='Calibration Management')
    can_access_ncr           = forms.BooleanField(required=False, label='NCR & Corrective Actions')
    can_access_iso_docs      = forms.BooleanField(required=False, label='ISO Documents')
    can_access_audits        = forms.BooleanField(required=False, label='Internal Audits')
    can_access_environmental = forms.BooleanField(required=False, label='Environmental Aspects')
    can_access_predictive    = forms.BooleanField(required=False, label='Predictive Maintenance')
    can_access_proactive     = forms.BooleanField(required=False, label='Proactive Maintenance')
    can_access_bda           = forms.BooleanField(required=False, label='Breakdown Analysis')
    can_access_facilities    = forms.BooleanField(required=False, label='Utilities (stations, rounds)')
    can_access_inventory     = forms.BooleanField(required=False, label='Inventory (view, issue parts)')
    can_manage_inventory     = forms.BooleanField(required=False, label='Inventory management (receive, adjust, import, approve)')
    can_access_costs         = forms.BooleanField(required=False, label='Running costs and machine comparison')

    # Notification preferences
    notify_wr_new       = forms.BooleanField(required=False, label='New Work Request submitted')
    notify_wr_converted = forms.BooleanField(required=False, label='Work Request converted to WO')
    notify_wr_rejected  = forms.BooleanField(required=False, label='Work Request rejected')
    notify_wo_assigned  = forms.BooleanField(required=False, label='Work Order assigned to me')
    notify_wo_completed = forms.BooleanField(required=False, label='Work Order completed')
    notify_wo_overdue   = forms.BooleanField(required=False, label='Work Order overdue')
    notify_pm_due       = forms.BooleanField(required=False, label='PM Task due soon')
    notify_pm_overdue   = forms.BooleanField(required=False, label='PM Task overdue')
    notify_low_stock    = forms.BooleanField(required=False, label='Spare part below minimum stock')
    notify_safety_permit = forms.BooleanField(required=False, label='New Safety Permit needs approval')

    def clean_username(self):
        from django.contrib.auth.models import User
        username = self.cleaned_data['username']
        if User.objects.filter(username=username).exists():
            raise forms.ValidationError('This username already exists.')
        return username


class UserEditForm(forms.Form):
    first_name   = forms.CharField(max_length=100, label='First Name', required=False)
    last_name    = forms.CharField(max_length=100, label='Last Name', required=False)
    email        = forms.EmailField(required=False, label='Email')
    new_password = forms.CharField(widget=forms.PasswordInput, required=False,
                                   label='New Password (leave blank to keep current)')
    role         = forms.ChoiceField(choices=ROLE_CHOICES, label='Role')
    employee_id  = forms.CharField(max_length=50, required=False, label='Employee ID')
    department   = forms.CharField(max_length=100, required=False, label='Department')
    position     = forms.CharField(max_length=100, required=False, label='Job Position / Title',
                                   help_text='e.g. Senior Maintenance Engineer')
    phone        = forms.CharField(max_length=30, required=False, label='Phone')
    is_active    = forms.BooleanField(required=False, initial=True, label='Account Active')

    can_access_dashboard   = forms.BooleanField(required=False, label='Dashboard')
    can_access_assets      = forms.BooleanField(required=False, label='Assets')
    can_access_workrequest = forms.BooleanField(required=False, label='Work Requests')
    can_access_workorder   = forms.BooleanField(required=False, label='Work Orders')
    can_access_pm          = forms.BooleanField(required=False, label='PM Schedule')
    can_access_reports     = forms.BooleanField(required=False, label='Reports')

    can_create_wr      = forms.BooleanField(required=False, label='Submit Work Requests')
    can_convert_wr     = forms.BooleanField(required=False, label='Convert WR → WO')
    can_create_wo      = forms.BooleanField(required=False, label='Create/Edit Work Orders')
    can_close_wo       = forms.BooleanField(required=False, label='Close / Update WO Status')
    can_manage_assets  = forms.BooleanField(required=False, label='Add/Edit Assets')
    can_manage_pm      = forms.BooleanField(required=False, label='Manage PM Tasks')
    can_access_safety  = forms.BooleanField(required=False, label='Access Safety Permits')
    can_approve_safety = forms.BooleanField(required=False, label='Approve/Reject Safety Permits')

    # ISO & Advanced Module Access
    can_access_iso           = forms.BooleanField(required=False, label='ISO Dashboard')
    can_access_calibration   = forms.BooleanField(required=False, label='Calibration Management')
    can_access_ncr           = forms.BooleanField(required=False, label='NCR & Corrective Actions')
    can_access_iso_docs      = forms.BooleanField(required=False, label='ISO Documents')
    can_access_audits        = forms.BooleanField(required=False, label='Internal Audits')
    can_access_environmental = forms.BooleanField(required=False, label='Environmental Aspects')
    can_access_predictive    = forms.BooleanField(required=False, label='Predictive Maintenance')
    can_access_proactive     = forms.BooleanField(required=False, label='Proactive Maintenance')
    can_access_bda           = forms.BooleanField(required=False, label='Breakdown Analysis')
    can_access_facilities    = forms.BooleanField(required=False, label='Utilities (stations, rounds)')
    can_access_inventory     = forms.BooleanField(required=False, label='Inventory (view, issue parts)')
    can_manage_inventory     = forms.BooleanField(required=False, label='Inventory management (receive, adjust, import, approve)')
    can_access_costs         = forms.BooleanField(required=False, label='Running costs and machine comparison')

    notify_wr_new       = forms.BooleanField(required=False, label='New Work Request submitted')
    notify_wr_converted = forms.BooleanField(required=False, label='Work Request converted to WO')
    notify_wr_rejected  = forms.BooleanField(required=False, label='Work Request rejected')
    notify_wo_assigned  = forms.BooleanField(required=False, label='Work Order assigned to me')
    notify_wo_completed = forms.BooleanField(required=False, label='Work Order completed')
    notify_wo_overdue   = forms.BooleanField(required=False, label='Work Order overdue')
    notify_pm_due       = forms.BooleanField(required=False, label='PM Task due soon')
    notify_pm_overdue   = forms.BooleanField(required=False, label='PM Task overdue')
    notify_low_stock    = forms.BooleanField(required=False, label='Spare part below minimum stock')
    notify_safety_permit = forms.BooleanField(required=False, label='New Safety Permit needs approval')

    def __init__(self, *args, instance=None, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if instance and not self.is_bound:  # pre-fill when the page is first opened
            self.fields['first_name'].initial   = user.first_name if user else ''
            self.fields['last_name'].initial    = user.last_name  if user else ''
            self.fields['email'].initial        = user.email      if user else ''
            self.fields['role'].initial         = instance.role
            self.fields['employee_id'].initial  = instance.employee_id
            self.fields['department'].initial   = instance.department
            self.fields['position'].initial     = instance.position
            self.fields['phone'].initial        = instance.phone
            self.fields['is_active'].initial    = instance.is_active
            for f in ['can_access_dashboard','can_access_assets','can_access_workrequest',
                      'can_access_workorder','can_access_pm','can_access_reports',
                      'can_create_wr','can_convert_wr','can_create_wo',
                      'can_close_wo','can_manage_assets','can_manage_pm',
                      'can_access_safety','can_approve_safety',
                      'can_access_iso','can_access_calibration','can_access_ncr',
                      'can_access_iso_docs','can_access_audits','can_access_environmental',
                      'can_access_predictive','can_access_proactive','can_access_bda',
                      'can_access_facilities','can_access_inventory','can_manage_inventory','can_access_costs',
                      'notify_low_stock','notify_wr_new','notify_wr_converted','notify_wr_rejected',
                      'notify_wo_assigned','notify_wo_completed','notify_wo_overdue',
                      'notify_pm_due','notify_pm_overdue','notify_safety_permit']:
                self.fields[f].initial = getattr(instance, f, False)


# ── NEW MODULE FORMS ───────────────────────────────────────────────────────

class PredictiveRecordForm(forms.ModelForm):
    class Meta:
        model = PredictiveRecord
        fields = ['asset','parameter','value','unit','normal_min','normal_max','notes','recorded_by','recorded_at']
        widgets = {'recorded_at': forms.DateTimeInput(attrs={'type':'datetime-local'}),
                   'notes': forms.Textarea(attrs={'rows':2})}


class ProactiveActionForm(forms.ModelForm):
    class Meta:
        model = ProactiveAction
        fields = ['asset','title','action_type','priority','status','trigger_reason',
                  'action_plan','assigned_to','planned_date','estimated_hours','actual_hours',
                  'completed_date','result']
        widgets = {
            'planned_date':    forms.DateInput(attrs={'type':'date'}),
            'completed_date':  forms.DateInput(attrs={'type':'date'}),
            'trigger_reason':  forms.Textarea(attrs={'rows':2}),
            'action_plan':     forms.Textarea(attrs={'rows':3}),
            'result':          forms.Textarea(attrs={'rows':2}),
        }


class BreakdownAnalysisForm(forms.ModelForm):
    class Meta:
        model = BreakdownAnalysis
        fields = ['asset','work_order','work_request','title','failure_date','restored_date',
                  'total_downtime','production_loss','repair_cost','cause_category',
                  'analysis_method','problem_statement','team_members','immediate_action',
                  'why_1','why_2','why_3','why_4','why_5',
                  'physical_cause','human_cause','latent_cause','evidence',
                  'root_cause','corrective_actions','preventive_actions',
                  'lessons_learned','recurrence_risk','status',
                  'verified_effective','verification_date','effectiveness_check',
                  'analysed_by','approved_by']
        widgets = {
            'failure_date':       forms.DateInput(attrs={'type':'date'}),
            'restored_date':      forms.DateInput(attrs={'type':'date'}),
            'verification_date':  forms.DateInput(attrs={'type':'date'}),
            **{k: forms.Textarea(attrs={'rows':2}) for k in (
                'why_1','why_2','why_3','why_4','why_5','immediate_action','lessons_learned',
                'physical_cause','human_cause','latent_cause','evidence','effectiveness_check')},
            'problem_statement':  forms.Textarea(attrs={'rows':3}),
            'root_cause':         forms.Textarea(attrs={'rows':3}),
            'corrective_actions': forms.Textarea(attrs={'rows':3}),
            'preventive_actions': forms.Textarea(attrs={'rows':3}),
        }

    def clean(self):
        d = super().clean()
        fd, rd = d.get('failure_date'), d.get('restored_date')
        if fd and rd and rd < fd:
            self.add_error('restored_date', 'Restored date cannot be before the failure date.')
        for f in ('total_downtime', 'production_loss', 'repair_cost'):
            if d.get(f) is not None and d[f] < 0:
                self.add_error(f, 'Cannot be negative.')
        m = d.get('analysis_method')
        if m == '5-Why':
            for i in (1, 5):
                if not (d.get(f'why_{i}') or '').strip():
                    self.add_error(f'why_{i}', 'Required for a 5-Why analysis.')
        elif m == 'RCA':
            if not (d.get('problem_statement') or '').strip():
                self.add_error('problem_statement', 'Required for a Root Cause Analysis.')
            if not (d.get('physical_cause') or '').strip():
                self.add_error('physical_cause', 'Identify at least the physical root cause.')
        if d.get('status') in ('Approved', 'Closed') and not (d.get('approved_by') or '').strip():
            self.add_error('approved_by', 'Name the approver before approving or closing the analysis.')
        if d.get('status') == 'Closed' and d.get('verified_effective') == 'Pending':
            self.add_error('verified_effective', 'Verify the effectiveness of the actions before closing.')
        return d


class _NotEmptyMixin:
    """Inline rows that were touched must be complete; untouched extra rows are ignored."""


class BDAFishboneForm(forms.ModelForm):
    class Meta:
        model = BDAFishboneCause
        fields = ['category', 'cause', 'is_root']
        widgets = {'cause': forms.TextInput(attrs={'placeholder': 'Cause'})}


class BDAFmeaForm(forms.ModelForm):
    class Meta:
        model = BDAFmeaRow
        fields = ['item','failure_mode','effect','cause','controls','severity','occurrence','detection',
                  'action','owner','due_date','new_severity','new_occurrence','new_detection']
        widgets = {'due_date': forms.DateInput(attrs={'type': 'date'}),
                   **{k: forms.NumberInput(attrs={'min': 1, 'max': 10}) for k in (
                       'severity','occurrence','detection','new_severity','new_occurrence','new_detection')}}

    def clean(self):
        d = super().clean()
        n = [d.get('new_severity'), d.get('new_occurrence'), d.get('new_detection')]
        if any(n) and not all(n):
            raise forms.ValidationError('Enter all three revised scores (S, O, D) or none.')
        return d


class BDATimelineForm(forms.ModelForm):
    class Meta:
        model = BDATimelineEvent
        fields = ['when', 'event']


BDAFishboneFormSet = inlineformset_factory(BreakdownAnalysis, BDAFishboneCause, form=BDAFishboneForm,
                                           extra=4, can_delete=True)
BDAFmeaFormSet = inlineformset_factory(BreakdownAnalysis, BDAFmeaRow, form=BDAFmeaForm,
                                       extra=2, can_delete=True)
BDATimelineFormSet = inlineformset_factory(BreakdownAnalysis, BDATimelineEvent, form=BDATimelineForm,
                                           extra=3, can_delete=True)


class FacilityForm(forms.ModelForm):
    expected_shifts = forms.MultipleChoiceField(
        required=False, label='Daily round shifts',
        choices=[('Morning', 'Morning'), ('Afternoon', 'Afternoon'), ('Night', 'Night')],
        widget=forms.CheckboxSelectMultiple)

    class Meta:
        model = Facility
        fields = ['code','name','name_ar','facility_type','parent','status',
                  'area_sqm','responsible_person','phone','expected_shifts','notes']
        widgets = {'notes': forms.Textarea(attrs={'rows':2}),
                   'name_ar': forms.TextInput(attrs={'dir':'rtl'})}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        if self.instance and self.instance.pk:
            self.initial['expected_shifts'] = self.instance.shift_list
        self.fields['parent'].queryset = Facility.objects.exclude(pk=self.instance.pk) if self.instance.pk else Facility.objects.all()

    def clean_expected_shifts(self):
        order = ['Morning', 'Afternoon', 'Night']
        got = self.cleaned_data.get('expected_shifts') or []
        return ','.join(x for x in order if x in got)


class FacilityServiceRequestForm(forms.ModelForm):
    class Meta:
        model = FacilityServiceRequest
        fields = ['facility','category','priority','title','description',
                  'reported_by','reporter_phone','assigned_to','due_date','cost','notes']
        widgets = {
            'due_date':    forms.DateInput(attrs={'type':'date'}),
            'description': forms.Textarea(attrs={'rows':3}),
            'notes':       forms.Textarea(attrs={'rows':2}),
        }


# ── ISO MODULE FORMS ───────────────────────────────────────────────────────

from .models import (Instrument, CalibrationRecord, NonConformance,
                     ISODocument, InternalAudit, EnvironmentalAspect)


class InstrumentForm(forms.ModelForm):
    class Meta:
        model = Instrument
        fields = ['instrument_id','name','instrument_type','manufacturer','model_number',
                  'serial_number','range_min','range_max','unit','accuracy','location',
                  'asset','responsible_person','calibration_frequency','last_calibration',
                  'next_calibration','calibration_lab','status','iso_reference','notes']
        widgets = {
            'last_calibration': forms.DateInput(attrs={'type':'date'}),
            'next_calibration': forms.DateInput(attrs={'type':'date'}),
            'notes': forms.Textarea(attrs={'rows':2}),
        }


class CalibrationRecordForm(forms.ModelForm):
    class Meta:
        model = CalibrationRecord
        fields = ['instrument','calibration_date','next_due','performed_by','lab_name',
                  'certificate_number','result','reading_before','reading_after',
                  'reference_standard','temperature_c','humidity_pct','notes']
        widgets = {
            'calibration_date': forms.DateInput(attrs={'type':'date'}),
            'next_due':         forms.DateInput(attrs={'type':'date'}),
            'notes':            forms.Textarea(attrs={'rows':2}),
        }


class NonConformanceForm(forms.ModelForm):
    class Meta:
        model = NonConformance
        fields = ['title','source','grade','iso_standard','iso_clause','department',
                  'description','evidence','immediate_action','root_cause',
                  'corrective_action','preventive_action','status','raised_by',
                  'assigned_to','target_date','completed_date','verified_by',
                  'verified_date','verification_notes','linked_wo']
        widgets = {
            'target_date':      forms.DateInput(attrs={'type':'date'}),
            'completed_date':   forms.DateInput(attrs={'type':'date'}),
            'verified_date':    forms.DateInput(attrs={'type':'date'}),
            'description':      forms.Textarea(attrs={'rows':3}),
            'evidence':         forms.Textarea(attrs={'rows':2}),
            'immediate_action': forms.Textarea(attrs={'rows':2}),
            'root_cause':       forms.Textarea(attrs={'rows':2}),
            'corrective_action':forms.Textarea(attrs={'rows':3}),
            'preventive_action':forms.Textarea(attrs={'rows':2}),
            'verification_notes':forms.Textarea(attrs={'rows':2}),
        }


class ISODocumentForm(forms.ModelForm):
    class Meta:
        model = ISODocument
        fields = ['doc_number','title','doc_type','iso_standard','iso_clause','department',
                  'revision','status','prepared_by','reviewed_by','approved_by',
                  'issue_date','review_date','scope','location','change_summary','notes']
        widgets = {
            'issue_date':     forms.DateInput(attrs={'type':'date'}),
            'review_date':    forms.DateInput(attrs={'type':'date'}),
            'scope':          forms.Textarea(attrs={'rows':2}),
            'change_summary': forms.Textarea(attrs={'rows':2}),
            'notes':          forms.Textarea(attrs={'rows':2}),
        }


class InternalAuditForm(forms.ModelForm):
    class Meta:
        model = InternalAudit
        fields = ['title','iso_standard','audit_type','department','clauses_audited',
                  'lead_auditor','audit_team','auditee','planned_date','actual_date',
                  'duration_hours','status','scope','checklist_notes','summary',
                  'major_nc_count','minor_nc_count','observation_count','ofi_count',
                  'overall_result','next_audit_date']
        widgets = {
            'planned_date':    forms.DateInput(attrs={'type':'date'}),
            'actual_date':     forms.DateInput(attrs={'type':'date'}),
            'next_audit_date': forms.DateInput(attrs={'type':'date'}),
            'scope':           forms.Textarea(attrs={'rows':2}),
            'checklist_notes': forms.Textarea(attrs={'rows':5}),
            'summary':         forms.Textarea(attrs={'rows':3}),
            'audit_team':      forms.Textarea(attrs={'rows':2}),
        }


class EnvironmentalAspectForm(forms.ModelForm):
    class Meta:
        model = EnvironmentalAspect
        fields = ['activity','aspect','impact','condition','department','asset',
                  'severity','probability','detection','legal_requirement',
                  'control_measure','objective','responsible','review_date','notes']
        widgets = {
            'review_date':       forms.DateInput(attrs={'type':'date'}),
            'impact':            forms.TextInput(),
            'legal_requirement': forms.Textarea(attrs={'rows':2}),
            'control_measure':   forms.Textarea(attrs={'rows':2}),
            'objective':         forms.Textarea(attrs={'rows':2}),
            'notes':             forms.Textarea(attrs={'rows':2}),
        }


# ── SAFETY PERMIT FORM ─────────────────────────────────────────────────────

from .models import SafetyPermit

class SafetyPermitForm(forms.ModelForm):
    class Meta:
        model = SafetyPermit
        fields = ['work_order','permit_type','risk_level','work_description','location',
                  'requested_by','workers_involved','supervisor',
                  'hazards_identified','ppe_required','precautions_taken',
                  'isolation_required','isolation_details',
                  'fire_watch_required','gas_test_required','gas_test_result',
                  'valid_from','valid_until']
        widgets = {
            'work_description':   forms.Textarea(attrs={'rows':2}),
            'workers_involved':   forms.Textarea(attrs={'rows':2}),
            'hazards_identified': forms.Textarea(attrs={'rows':2}),
            'ppe_required':       forms.Textarea(attrs={'rows':2}),
            'precautions_taken':  forms.Textarea(attrs={'rows':2}),
            'isolation_details':  forms.Textarea(attrs={'rows':2}),
            'valid_from':  forms.DateTimeInput(attrs={'type':'datetime-local'}),
            'valid_until': forms.DateTimeInput(attrs={'type':'datetime-local'}),
        }


class SafetyPermitApprovalForm(forms.Form):
    decision = forms.ChoiceField(choices=[('Approved','Approve'),('Rejected','Reject')])
    approved_by = forms.CharField(max_length=100, label='Your Name (Safety Officer)')
    approval_notes = forms.CharField(widget=forms.Textarea(attrs={'rows':2}), required=False)
    rejection_reason = forms.CharField(widget=forms.Textarea(attrs={'rows':2}), required=False)


class SafetyPermitCloseForm(forms.Form):
    closed_by = forms.CharField(max_length=100, label='Closed By')
    closure_notes = forms.CharField(widget=forms.Textarea(attrs={'rows':3}),
                                    label='Site Cleared / Closure Notes', required=False)


# ══════════════════════════════════════════════════════════════════════════
# MONTHLY PM PLAN FORMS
# ══════════════════════════════════════════════════════════════════════════
from django.forms import inlineformset_factory
from django.utils import timezone as _tz
from .models import PMMonthlyPlan, PMPlanDay, PMSparePart


class PMUploadForm(forms.Form):
    year = forms.IntegerField(min_value=2020, max_value=2100, label='Year')
    month = forms.TypedChoiceField(choices=PMMonthlyPlan.MONTH_CHOICES, coerce=int, label='Month')
    file = forms.FileField(label='Excel file (.xlsx)')

    def clean_file(self):
        from .pmplan_service import MAX_UPLOAD_BYTES
        f = self.cleaned_data['file']
        if not f.name.lower().endswith('.xlsx'):
            raise forms.ValidationError('Only Excel .xlsx files are accepted. '
                                        'Download the template from this page to see the layout.')
        if f.size > MAX_UPLOAD_BYTES:
            raise forms.ValidationError('The file is larger than 2 MB.')
        return f


class PMPlanSettingsForm(forms.ModelForm):
    class Meta:
        model = PMMonthlyPlan
        fields = ['form_number', 'revision', 'pm_manager_name', 'planning_manager_name',
                  'engineering_manager_name', 'notes']
        widgets = {'notes': forms.Textarea(attrs={'rows': 3})}


class PMDayForm(forms.ModelForm):
    class Meta:
        model = PMPlanDay
        fields = ['status', 'performed_by', 'mechanical_activities',
                  'electrical_activities', 'notes']
        widgets = {
            'mechanical_activities': forms.Textarea(attrs={'rows': 4}),
            'electrical_activities': forms.Textarea(attrs={'rows': 4}),
            'notes': forms.Textarea(attrs={'rows': 3}),
            'performed_by': forms.TextInput(attrs={'placeholder': 'e.g. Ahmed Ali, Mohamed Hassan'}),
        }

    def clean(self):
        data = super().clean()
        status = data.get('status')
        if status == 'Completed':
            if self.instance.date and self.instance.date > _tz.localdate():
                raise forms.ValidationError(
                    'This task is planned for a future date — it cannot be marked Completed yet.')
            if not (data.get('performed_by') or '').strip():
                self.add_error('performed_by', 'Enter who performed the work.')
            if not ((data.get('mechanical_activities') or '').strip()
                    or (data.get('electrical_activities') or '').strip()):
                raise forms.ValidationError(
                    'Describe the work done: fill in the mechanical and/or the electrical activities.')
        elif status == 'Not Done':
            if not (data.get('notes') or '').strip():
                self.add_error('notes', 'Enter the reason the PM was not done.')
        return data


class PMSparePartForm(forms.ModelForm):
    class Meta:
        model = PMSparePart
        fields = ['part_name', 'part_code', 'quantity', 'unit', 'remarks']
        widgets = {'quantity': forms.NumberInput(attrs={'step': '0.01', 'min': '0.01'})}

    def clean_quantity(self):
        q = self.cleaned_data.get('quantity')
        if q is not None and q <= 0:
            raise forms.ValidationError('Quantity must be greater than zero.')
        return q


PMSparePartFormSet = inlineformset_factory(
    PMPlanDay, PMSparePart, form=PMSparePartForm, extra=3, can_delete=True)


# ═══ KPI module ═══════════════════════════════════════════════════════════
from .models import KPIMonth, KPIMachineMonth, KPIAction


class KPIMonthForm(forms.ModelForm):
    class Meta:
        model = KPIMonth
        fields = ['available_hours', 'operation_hours', 'mech_bd_hours', 'elec_bd_hours',
                  'mech_failures', 'elec_failures', 'other_failures',
                  'spare_parts_cost', 'consumable_cost', 'production_tons',
                  'pm_planned', 'pm_actual', 'notes']
        widgets = {'notes': forms.Textarea(attrs={'rows': 3})}

    def clean(self):
        d = super().clean()
        for f in ('available_hours', 'operation_hours', 'mech_bd_hours', 'elec_bd_hours',
                  'spare_parts_cost', 'consumable_cost', 'production_tons'):
            if d.get(f) is not None and d[f] < 0:
                self.add_error(f, 'Cannot be negative.')
        av, op = d.get('available_hours'), d.get('operation_hours')
        if av and op and op > av:
            self.add_error('operation_hours', 'Operation hours cannot exceed available hours.')
        bd = (d.get('mech_bd_hours') or 0) + (d.get('elec_bd_hours') or 0)
        if av and bd > av:
            self.add_error('mech_bd_hours', 'Total stop hours cannot exceed available hours.')
        if d.get('pm_actual') is not None and d.get('pm_planned') is not None \
                and d['pm_actual'] > d['pm_planned']:
            self.add_error('pm_actual', 'Actual PM cannot exceed planned PM.')
        return d


class KPIImportForm(forms.Form):
    year = forms.IntegerField(min_value=2020, max_value=2100, label='Year')
    file = forms.FileField(label='Department KPI workbook (.xlsx)')

    def clean_file(self):
        f = self.cleaned_data['file']
        if not f.name.lower().endswith('.xlsx'):
            raise forms.ValidationError('Only .xlsx workbooks are accepted.')
        if f.size > 5 * 1024 * 1024:
            raise forms.ValidationError('The file is larger than 5 MB.')
        return f


class KPIActionForm(forms.ModelForm):
    class Meta:
        model = KPIAction
        fields = ['description', 'owner', 'due_date', 'status']
        widgets = {'description': forms.Textarea(attrs={'rows': 3}),
                   'due_date': forms.DateInput(attrs={'type': 'date'})}


KPIMachineFormSet = inlineformset_factory(
    KPIMonth, KPIMachineMonth,
    fields=['division', 'machine_code', 'machine_name', 'available_hours', 'operation_hours',
            'elec_hours', 'mech_hours', 'elec_failures', 'mech_failures'],
    extra=3, can_delete=True)


# ═══ UTILITIES module ═════════════════════════════════════════════════════
from .models import ComponentType, ReadingParameter, UtilityComponent, ComponentSpec


class UtilityComponentForm(forms.ModelForm):
    class Meta:
        model = UtilityComponent
        fields = ['component_type','tag','name','status','asset','manufacturer','model_no',
                  'serial_no','install_date','sort_order','notes']
        widgets = {'install_date': forms.DateInput(attrs={'type':'date'}),
                   'notes': forms.Textarea(attrs={'rows':2})}

    def __init__(self, *a, facility=None, **kw):
        super().__init__(*a, **kw)
        self.facility = facility or getattr(self.instance, 'facility', None)
        self.fields['component_type'].queryset = ComponentType.objects.filter(is_active=True)
        self.fields['asset'].required = False

    def clean_tag(self):
        tag = self.cleaned_data['tag'].strip()
        qs = UtilityComponent.objects.filter(facility=self.facility, tag__iexact=tag)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError('This tag already exists in this station.')
        return tag


class ComponentSpecForm(forms.ModelForm):
    """A new nameplate row without a value is ignored (the suggested rows that are filled in when a
    component type is chosen would otherwise block saving the component)."""
    class Meta:
        model = ComponentSpec
        fields = ['name', 'value', 'unit']

    def has_changed(self):
        if self.instance.pk:
            return super().has_changed()
        return bool((self.data.get(self.add_prefix('value')) or '').strip())


ComponentSpecFormSet = inlineformset_factory(
    UtilityComponent, ComponentSpec, form=ComponentSpecForm,
    fields=['name', 'value', 'unit'], extra=3, can_delete=True)


class ComponentTypeForm(forms.ModelForm):
    class Meta:
        model = ComponentType
        fields = ['name','name_ar','icon','station_types','default_specs','sort_order','is_active']
        widgets = {'default_specs': forms.Textarea(attrs={'rows':4}),
                   'name_ar': forms.TextInput(attrs={'dir':'rtl'})}


class ReadingParameterForm(forms.ModelForm):
    class Meta:
        model = ReadingParameter
        fields = ['name','name_ar','unit','kind','choices','abnormal_values','min_normal','max_normal',
                  'is_cumulative','required','is_active','sort_order']
        widgets = {'name_ar': forms.TextInput(attrs={'dir':'rtl'})}

    def clean(self):
        d = super().clean()
        if d.get('kind') == 'choice' and not (d.get('choices') or '').strip():
            self.add_error('choices', 'List the options, comma separated.')
        lo, hi = d.get('min_normal'), d.get('max_normal')
        if lo is not None and hi is not None and lo > hi:
            self.add_error('max_normal', 'Maximum must be greater than minimum.')
        if d.get('kind') != 'number' and (lo is not None or hi is not None or d.get('is_cumulative')):
            self.add_error('kind', 'Limits and meter option only apply to Number readings.')
        return d


ReadingParameterFormSet = inlineformset_factory(
    ComponentType, ReadingParameter, form=ReadingParameterForm, extra=2, can_delete=True)


class StockItemForm(forms.ModelForm):
    opening_qty  = forms.DecimalField(required=False, min_value=0, max_digits=14, decimal_places=2, label='Opening quantity',
                                      help_text='Stock on the shelf today (new items only)')
    opening_cost = forms.DecimalField(required=False, min_value=0, max_digits=12, decimal_places=2, label='Unit cost of the opening stock')

    class Meta:
        model = StockItem
        fields = ['code', 'name', 'name_ar', 'category', 'group', 'unit', 'part_number', 'manufacturer', 'supplier', 'location',
                  'min_stock', 'reorder_qty', 'is_critical', 'notes']
        widgets = {'notes': forms.Textarea(attrs={'rows': 2})}

    def clean_code(self):
        c = self.cleaned_data['code'].strip()
        q = StockItem.objects.filter(code__iexact=c)
        if self.instance.pk:
            q = q.exclude(pk=self.instance.pk)
        if q.exists():
            raise forms.ValidationError('This code already exists.')
        return c
