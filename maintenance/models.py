from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
from django.core.validators import MinValueValidator, MaxValueValidator


class Asset(models.Model):
    CATEGORY_CHOICES = [
        ('Electrical', 'Electrical'),
        ('Mechanical', 'Mechanical'),
        ('Automation/PLC', 'Automation/PLC'),
        ('HVAC', 'HVAC'),
        ('Hydraulic', 'Hydraulic'),
        ('Conveyor', 'Conveyor'),
        ('Other', 'Other'),
    ]
    STATUS_CHOICES = [
        ('Operational', 'Operational'),
        ('Under Maintenance', 'Under Maintenance'),
        ('Offline', 'Offline'),
    ]

    asset_id   = models.CharField(max_length=50, unique=True)
    name       = models.CharField(max_length=200)
    category   = models.CharField(max_length=50, choices=CATEGORY_CHOICES)
    location   = models.CharField(max_length=200)
    status     = models.CharField(max_length=50, choices=STATUS_CHOICES, default='Operational')
    manufacturer = models.CharField(max_length=100, blank=True)
    model_number = models.CharField(max_length=100, blank=True)
    serial_number = models.CharField(max_length=100, blank=True)
    purchase_date = models.DateField(null=True, blank=True)
    last_pm_date  = models.DateField(null=True, blank=True)
    qr_token     = models.CharField(max_length=16, unique=True, null=True, blank=True, editable=False,
                                    help_text='Random code printed in the machine QR sticker')
    kpi_tracked  = models.BooleanField(default=False, help_text='Include this machine in the automatic KPI calculation')
    kpi_division = models.CharField(max_length=60, blank=True, help_text='KPI group, e.g. Extrusion, Insulation')
    notes      = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.asset_id} - {self.name}"

    class Meta:
        ordering = ['asset_id']


class WorkOrder(models.Model):
    PRIORITY_CHOICES = [
        ('Critical', 'Critical'),
        ('Medium', 'Medium'),
        ('Low', 'Low'),
    ]
    STATUS_CHOICES = [
        ('Open', 'Open'),
        ('In Progress', 'In Progress'),
        ('On Hold', 'On Hold'),
        ('Completed', 'Completed'),
        ('Cancelled', 'Cancelled'),
    ]
    TYPE_CHOICES = [
        ('Corrective', 'Corrective'),
        ('Preventive', 'Preventive'),
        ('Emergency', 'Emergency'),
        ('Inspection', 'Inspection'),
    ]

    wo_number    = models.CharField(max_length=20, unique=True, editable=False)
    title        = models.CharField(max_length=200)
    description  = models.TextField(blank=True)
    asset        = models.ForeignKey(Asset, on_delete=models.SET_NULL, null=True, related_name='work_orders')
    wo_type      = models.CharField(max_length=50, choices=TYPE_CHOICES, default='Corrective')
    priority     = models.CharField(max_length=20, choices=PRIORITY_CHOICES, default='Medium')
    status       = models.CharField(max_length=20, choices=STATUS_CHOICES, default='Open')
    assigned_to  = models.CharField(max_length=100, blank=True)
    due_date     = models.DateField(null=True, blank=True)
    completed_date = models.DateField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True,
                                        verbose_name='Completed At (exact timestamp)',
                                        help_text='Used to calculate actual cycle time')
    estimated_hours = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    actual_hours    = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    parts_cost   = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    labor_cost   = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    notes        = models.TextField(blank=True)
    created_by   = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name='created_work_orders')
    closed_by    = models.CharField(max_length=150, blank=True,
                                    verbose_name='Closed / Completed By')
    created_at   = models.DateTimeField(auto_now_add=True)
    updated_at   = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        if not self.wo_number:
            last = WorkOrder.objects.order_by('id').last()
            num = (last.id + 1) if last else 1
            self.wo_number = f"WO-{num:04d}"
        super().save(*args, **kwargs)

    def is_overdue(self):
        return self.due_date and self.due_date < timezone.now().date() and self.status not in ['Completed', 'Cancelled']

    def cycle_time_hours(self):
        """
        Actual time from WO creation to completion, in hours.
        Returns None if not yet completed.
        """
        if self.completed_at and self.created_at:
            delta = self.completed_at - self.created_at
            return round(delta.total_seconds() / 3600, 1)
        return None

    def cycle_time_display(self):
        """Human-friendly cycle time, e.g. '2d 4h' or '5h 30m'."""
        hours = self.cycle_time_hours()
        if hours is None:
            return None
        total_minutes = int(hours * 60)
        days, rem_minutes = divmod(total_minutes, 1440)
        hrs, mins = divmod(rem_minutes, 60)
        if days > 0:
            return f"{days}d {hrs}h"
        elif hrs > 0:
            return f"{hrs}h {mins}m"
        else:
            return f"{mins}m"

    def __str__(self):
        return f"{self.wo_number} - {self.title}"


    class Meta:
        ordering = ['-created_at']


class PMSchedule(models.Model):
    FREQUENCY_CHOICES = [
        ('Daily', 'Daily'),
        ('Weekly', 'Weekly'),
        ('Monthly', 'Monthly'),
        ('Quarterly', 'Quarterly'),
        ('Semi-Annual', 'Semi-Annual'),
        ('Annual', 'Annual'),
    ]
    STATUS_CHOICES = [
        ('Active', 'Active'),
        ('Inactive', 'Inactive'),
    ]

    task_name    = models.CharField(max_length=200)
    asset        = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name='pm_schedules')
    frequency    = models.CharField(max_length=20, choices=FREQUENCY_CHOICES)
    next_due     = models.DateField()
    assigned_to  = models.CharField(max_length=100, blank=True)
    estimated_hours = models.DecimalField(max_digits=4, decimal_places=1, default=1.0)
    instructions = models.TextField(blank=True)
    status       = models.CharField(max_length=20, choices=STATUS_CHOICES, default='Active')
    last_completed = models.DateField(null=True, blank=True)
    created_at   = models.DateTimeField(auto_now_add=True)

    def is_overdue(self):
        return self.next_due < timezone.now().date() and self.status == 'Active'

    def __str__(self):
        return f"{self.task_name} - {self.asset.name}"

    class Meta:
        ordering = ['next_due']


class WorkRequest(models.Model):
    PRIORITY_CHOICES = [
        ('Critical', 'Critical'),
        ('High',     'High'),
        ('Medium',   'Medium'),
        ('Low',      'Low'),
    ]
    STATUS_CHOICES = [
        ('New',          'New'),
        ('Under Review', 'Under Review'),
        ('Approved',     'Approved'),
        ('Rejected',     'Rejected'),
        ('Converted',    'Converted to WO'),
    ]
    ALARM_TYPE_CHOICES = [
        ('Electrical Fault',    'Electrical Fault'),
        ('Mechanical Failure',  'Mechanical Failure'),
        ('PLC/Automation Fault','PLC/Automation Fault'),
        ('Overheat',            'Overheat'),
        ('Vibration',           'Vibration'),
        ('Noise/Sound',         'Noise/Sound'),
        ('Leakage',             'Leakage'),
        ('Production Stop',     'Production Stop'),
        ('Safety Hazard',       'Safety Hazard'),
        ('Power Failure',       'Power Failure'),
        ('Sensor Fault',        'Sensor Fault'),
        ('Other',               'Other'),
    ]
    BREAKDOWN_CHOICES = [
        ('Full Breakdown',    'Full Breakdown'),
        ('Partial Breakdown', 'Partial Breakdown'),
        ('Performance Loss',  'Performance Loss'),
        ('No Breakdown',      'No Breakdown — Preventive'),
    ]

    wr_number         = models.CharField(max_length=20, unique=True, editable=False)
    title             = models.CharField(max_length=200)
    asset             = models.ForeignKey(Asset, on_delete=models.SET_NULL, null=True, related_name='work_requests')
    location          = models.CharField(max_length=200, blank=True)
    alarm_type        = models.CharField(max_length=50, choices=ALARM_TYPE_CHOICES)
    alarm_code        = models.CharField(max_length=100, blank=True, help_text='Alarm/Error code shown on HMI or PLC')
    breakdown_type    = models.CharField(max_length=50, choices=BREAKDOWN_CHOICES, default='Full Breakdown')
    priority          = models.CharField(max_length=20, choices=PRIORITY_CHOICES, default='Medium')
    status            = models.CharField(max_length=20, choices=STATUS_CHOICES, default='New')
    description       = models.TextField(help_text='Describe the problem in detail')
    symptoms          = models.TextField(blank=True, help_text='What symptoms are observed?')
    production_impact = models.TextField(blank=True, help_text='Impact on production / safety')
    client_uid        = models.CharField(max_length=40, blank=True, db_index=True, editable=False,
                          help_text='Set by the mobile app so a retried upload is never saved twice')
    reported_by       = models.CharField(max_length=100)
    reporter_phone    = models.CharField(max_length=30, blank=True)
    reporter_department = models.CharField(max_length=100, blank=True)
    breakdown_time    = models.DateTimeField(default=timezone.now, help_text='When did the breakdown occur?')
    downtime_hours    = models.DecimalField(max_digits=6, decimal_places=1, null=True, blank=True, help_text='Estimated downtime in hours')

    # After conversion
    converted_to_wo   = models.OneToOneField('WorkOrder', on_delete=models.SET_NULL, null=True, blank=True, related_name='work_request')
    reviewed_by       = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='reviewed_requests')
    review_notes      = models.TextField(blank=True)
    reviewed_at       = models.DateTimeField(null=True, blank=True)

    created_by        = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='created_requests')
    created_at        = models.DateTimeField(auto_now_add=True)
    updated_at        = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        if not self.wr_number:
            last = WorkRequest.objects.order_by('id').last()
            num = (last.id + 1) if last else 1
            self.wr_number = f"WR-{num:04d}"
        super().save(*args, **kwargs)

    def is_urgent(self):
        return self.priority in ['Critical', 'High']

    def __str__(self):
        return f"{self.wr_number} - {self.title}"

    class Meta:
        ordering = ['-created_at']


class SparePartUsage(models.Model):
    work_order   = models.ForeignKey(WorkOrder, on_delete=models.CASCADE, related_name='parts')
    part_name    = models.CharField(max_length=200)
    part_number  = models.CharField(max_length=100, blank=True)
    quantity     = models.PositiveIntegerField(default=1)
    unit_cost    = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    def total_cost(self):
        return self.quantity * self.unit_cost

    def __str__(self):
        return f"{self.part_name} x{self.quantity}"


class UserProfile(models.Model):
    """Extended profile for each user — stores access permissions."""

    ROLE_CHOICES = [
        ('admin',       'Administrator'),
        ('section_head','Section Head'),
        ('engineer',    'Maintenance Engineer'),
        ('technician',  'Technician'),
        ('operator',    'Operator'),
        ('viewer',      'Viewer (Read Only)'),
    ]

    user               = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    role               = models.CharField(max_length=30, choices=ROLE_CHOICES, default='technician')
    employee_id        = models.CharField(max_length=50, blank=True)
    department         = models.CharField(max_length=100, blank=True)
    position           = models.CharField(max_length=100, blank=True, verbose_name='Job Position/Title',
                                          help_text='e.g. Senior Maintenance Engineer, Production Supervisor')
    phone              = models.CharField(max_length=30, blank=True)
    photo              = models.CharField(max_length=200, blank=True)  # initials fallback
    is_active          = models.BooleanField(default=True)

    # Page-level access permissions
    can_access_dashboard    = models.BooleanField(default=True)
    can_access_assets       = models.BooleanField(default=False)
    can_access_workrequest  = models.BooleanField(default=False)
    can_access_workorder    = models.BooleanField(default=False)
    can_access_pm           = models.BooleanField(default=False)
    can_access_reports      = models.BooleanField(default=False)

    # Action-level permissions
    can_create_wr      = models.BooleanField(default=False, verbose_name='Can Create Work Requests')
    can_convert_wr     = models.BooleanField(default=False, verbose_name='Can Convert WR → WO')
    can_create_wo      = models.BooleanField(default=False, verbose_name='Can Create Work Orders')
    can_close_wo       = models.BooleanField(default=False, verbose_name='Can Close/Complete WOs')
    can_manage_assets  = models.BooleanField(default=False, verbose_name='Can Add/Edit Assets')
    can_manage_pm      = models.BooleanField(default=False, verbose_name='Can Manage PM Schedule')

    # Notification preferences
    notify_wr_new       = models.BooleanField(default=False, verbose_name='Notify: New Work Request submitted')
    notify_wr_converted = models.BooleanField(default=False, verbose_name='Notify: Work Request converted to WO')
    notify_wr_rejected  = models.BooleanField(default=False, verbose_name='Notify: Work Request rejected')
    notify_wo_assigned  = models.BooleanField(default=False, verbose_name='Notify: Work Order assigned to me')
    notify_wo_completed = models.BooleanField(default=False, verbose_name='Notify: Work Order completed')
    notify_wo_overdue   = models.BooleanField(default=False, verbose_name='Notify: Work Order overdue')
    notify_pm_due       = models.BooleanField(default=False, verbose_name='Notify: PM Task due soon')
    notify_pm_overdue   = models.BooleanField(default=False, verbose_name='Notify: PM Task overdue')
    notify_safety_permit = models.BooleanField(default=False, verbose_name='Notify: New Safety Permit needs approval')
    notify_low_stock     = models.BooleanField(default=False, verbose_name='Notify: Spare part below minimum stock')

    # Safety module permissions
    can_access_safety   = models.BooleanField(default=False, verbose_name='Can Access Safety Permits')
    can_approve_safety  = models.BooleanField(default=False, verbose_name='Can Approve/Reject Safety Permits')

    # ISO module access permissions
    can_access_iso           = models.BooleanField(default=False, verbose_name='Can Access ISO Dashboard')
    can_access_calibration   = models.BooleanField(default=False, verbose_name='Can Access Calibration')
    can_access_ncr           = models.BooleanField(default=False, verbose_name='Can Access NCR / Corrective Actions')
    can_access_iso_docs      = models.BooleanField(default=False, verbose_name='Can Access ISO Documents')
    can_access_audits        = models.BooleanField(default=False, verbose_name='Can Access Internal Audits')
    can_access_environmental = models.BooleanField(default=False, verbose_name='Can Access Environmental Aspects')
    can_access_predictive    = models.BooleanField(default=False, verbose_name='Can Access Predictive Maintenance')
    can_access_proactive     = models.BooleanField(default=False, verbose_name='Can Access Proactive Maintenance')
    can_access_bda           = models.BooleanField(default=False, verbose_name='Can Access Breakdown Analysis')
    can_access_facilities    = models.BooleanField(default=False, verbose_name='Can Access Utilities')
    can_access_inventory     = models.BooleanField(default=False, verbose_name='Can Access Inventory (view, issue parts)')
    can_access_costs         = models.BooleanField(default=False, verbose_name='Can see and enter running costs (energy, water, air, gas) and compare machines')
    can_manage_inventory     = models.BooleanField(default=False, verbose_name='Can Manage Inventory (receive, adjust, import, approve purchase requests)')

    created_at         = models.DateTimeField(auto_now_add=True)
    updated_at         = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user.get_full_name() or self.user.username} ({self.get_role_display()})"

    def apply_role_defaults(self):
        """Apply sensible default permissions based on selected role."""
        role = self.role
        ISO_FIELDS = ['can_access_iso','can_access_calibration','can_access_ncr',
                      'can_access_iso_docs','can_access_audits','can_access_environmental',
                      'can_access_predictive','can_access_proactive','can_access_bda',
                      'can_access_facilities','can_access_inventory']
        # Reset all first
        for f in ['can_access_dashboard','can_access_assets','can_access_workrequest',
                  'can_access_workorder','can_access_pm','can_access_reports',
                  'can_create_wr','can_convert_wr','can_create_wo','can_close_wo',
                  'can_manage_assets','can_manage_pm',
                  'can_access_safety','can_approve_safety',
                  'notify_wr_new','notify_wr_converted','notify_wr_rejected',
                  'notify_wo_assigned','notify_wo_completed','notify_wo_overdue',
                  'notify_pm_due','notify_pm_overdue','notify_safety_permit','can_manage_inventory','notify_low_stock','can_access_costs'] + ISO_FIELDS:
            setattr(self, f, False)

        self.can_access_dashboard = True  # everyone sees dashboard

        if role == 'admin':
            for f in ['can_access_assets','can_access_workrequest','can_access_workorder',
                      'can_access_pm','can_access_reports','can_create_wr','can_convert_wr',
                      'can_create_wo','can_close_wo','can_manage_assets','can_manage_pm',
                      'can_access_safety','can_approve_safety',
                      'notify_wr_new','notify_wr_converted','notify_wr_rejected',
                      'notify_wo_assigned','notify_wo_completed','notify_wo_overdue',
                      'notify_pm_due','notify_pm_overdue','notify_safety_permit','can_manage_inventory','notify_low_stock','can_access_costs'] + ISO_FIELDS:
                setattr(self, f, True)

        elif role == 'section_head':
            for f in ['can_access_assets','can_access_workrequest','can_access_workorder',
                      'can_access_pm','can_access_reports','can_create_wr','can_convert_wr',
                      'can_create_wo','can_close_wo','can_manage_assets','can_manage_pm',
                      'can_access_safety','can_approve_safety',
                      'notify_wr_new','notify_wr_converted','notify_wr_rejected',
                      'notify_wo_assigned','notify_wo_completed','notify_wo_overdue',
                      'notify_pm_due','notify_pm_overdue','notify_safety_permit','can_manage_inventory','notify_low_stock','can_access_costs'] + ISO_FIELDS:
                setattr(self, f, True)

        elif role == 'engineer':
            for f in ['can_access_assets','can_access_workrequest','can_access_workorder',
                      'can_access_pm','can_access_reports','can_create_wr','can_create_wo',
                      'can_close_wo','can_manage_pm','can_access_safety',
                      'notify_wr_new','notify_wo_assigned','notify_wo_overdue',
                      'notify_pm_due','notify_pm_overdue','notify_safety_permit',
                      'can_access_predictive','can_access_proactive','can_access_bda',
                      'can_access_calibration','can_access_ncr','can_access_inventory','notify_low_stock']:
                setattr(self, f, True)

        elif role == 'technician':
            for f in ['can_access_workrequest','can_access_workorder','can_access_safety',
                      'can_create_wr','notify_wo_assigned','can_access_facilities','can_access_inventory']:
                setattr(self, f, True)

        elif role == 'operator':
            self.can_access_workrequest = True
            self.can_create_wr = True
            self.notify_wr_converted = True
            self.notify_wo_completed = True

        elif role == 'viewer':
            for f in ['can_access_assets','can_access_workrequest','can_access_workorder',
                      'can_access_pm','can_access_reports','can_access_safety'] + ISO_FIELDS:
                setattr(self, f, True)

    class Meta:
        ordering = ['user__username']


class Notification(models.Model):
    TYPE_CHOICES = [
        ('wr_new',       'New Work Request'),
        ('wr_converted', 'Work Request Converted to WO'),
        ('wo_assigned',  'Work Order Assigned'),
        ('wo_completed', 'Work Order Completed'),
        ('wo_overdue',   'Work Order Overdue'),
        ('pm_due',       'PM Task Due'),
        ('pm_overdue',   'PM Task Overdue'),
        ('wr_rejected',  'Work Request Rejected'),
    ]
    PRIORITY_CHOICES = [
        ('critical', 'Critical'),
        ('high',     'High'),
        ('normal',   'Normal'),
        ('low',      'Low'),
    ]

    recipient     = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notifications')
    notif_type    = models.CharField(max_length=30, choices=TYPE_CHOICES)
    priority      = models.CharField(max_length=10, choices=PRIORITY_CHOICES, default='normal')
    title         = models.CharField(max_length=200)
    message       = models.TextField()
    link          = models.CharField(max_length=300, blank=True)  # URL to redirect on click
    is_read       = models.BooleanField(default=False)
    created_at    = models.DateTimeField(auto_now_add=True)

    # Optional references
    work_request  = models.ForeignKey('WorkRequest', on_delete=models.SET_NULL, null=True, blank=True, related_name='notifications')
    work_order    = models.ForeignKey('WorkOrder',   on_delete=models.SET_NULL, null=True, blank=True, related_name='notifications')

    def __str__(self):
        return f"→ {self.recipient.username}: {self.title}"

    class Meta:
        ordering = ['-created_at']


class CompanySettings(models.Model):
    """
    Singleton model — only ONE record exists.
    Admin fills this in; all users see it in the header bar.
    """
    factory_name     = models.CharField(max_length=200, default='My Factory', verbose_name='Factory / Company Name')
    factory_name_ar  = models.CharField(max_length=200, blank=True, verbose_name='Factory Name (Arabic)')
    location         = models.CharField(max_length=300, blank=True, verbose_name='Location / Address')
    location_ar      = models.CharField(max_length=300, blank=True, verbose_name='Location (Arabic)')
    logo_text        = models.CharField(max_length=10, blank=True, default='🏭', verbose_name='Logo Icon/Emoji')
    phone            = models.CharField(max_length=50, blank=True, verbose_name='Contact Phone')
    email            = models.EmailField(blank=True, verbose_name='Contact Email')
    website          = models.CharField(max_length=200, blank=True, verbose_name='Website')
    welcome_message  = models.CharField(max_length=300, blank=True, verbose_name='Welcome Message (English)')
    welcome_message_ar = models.CharField(max_length=300, blank=True, verbose_name='Welcome Message (Arabic)')
    updated_by       = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    updated_at       = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Company Settings — {self.factory_name}"

    def save(self, *args, **kwargs):
        # Enforce singleton — only one record allowed
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def get(cls):
        obj, _ = cls.objects.get_or_create(pk=1, defaults={'factory_name': 'My Factory'})
        return obj

    class Meta:
        verbose_name = 'Company Settings'
        verbose_name_plural = 'Company Settings'


# ── PREDICTIVE MAINTENANCE ─────────────────────────────────────────────────

class PredictiveRecord(models.Model):
    """Log sensor readings and condition monitoring data for assets."""
    CONDITION_CHOICES = [
        ('Good',     'Good'),
        ('Warning',  'Warning'),
        ('Critical', 'Critical'),
        ('Failed',   'Failed'),
    ]
    PARAMETER_CHOICES = [
        ('Temperature',  'Temperature (°C)'),
        ('Vibration',    'Vibration (mm/s)'),
        ('Current',      'Current (A)'),
        ('Voltage',      'Voltage (V)'),
        ('Pressure',     'Pressure (bar)'),
        ('RPM',          'Speed (RPM)'),
        ('Oil Level',    'Oil Level (%)'),
        ('Noise',        'Noise Level (dB)'),
        ('Humidity',     'Humidity (%)'),
        ('Power',        'Power (kW)'),
        ('Other',        'Other'),
    ]

    asset         = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name='predictive_records')
    parameter     = models.CharField(max_length=50, choices=PARAMETER_CHOICES)
    value         = models.DecimalField(max_digits=10, decimal_places=2)
    unit          = models.CharField(max_length=20, blank=True)
    normal_min    = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    normal_max    = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    condition     = models.CharField(max_length=20, choices=CONDITION_CHOICES, default='Good')
    notes         = models.TextField(blank=True)
    recorded_by   = models.CharField(max_length=100, blank=True)
    recorded_at   = models.DateTimeField(default=timezone.now)
    created_at    = models.DateTimeField(auto_now_add=True)

    def calculate_condition(self):
        if self.normal_min is not None and self.normal_max is not None:
            val = float(self.value)
            mn  = float(self.normal_min)
            mx  = float(self.normal_max)
            rng = mx - mn
            if val < mn or val > mx:
                deviation = min(abs(val - mn), abs(val - mx))
                if deviation > rng * 0.3:
                    return 'Critical'
                return 'Warning'
            return 'Good'
        return self.condition

    def __str__(self):
        return f"{self.asset.name} — {self.parameter}: {self.value}"

    class Meta:
        ordering = ['-recorded_at']


# ── PROACTIVE MAINTENANCE ──────────────────────────────────────────────────

class ProactiveAction(models.Model):
    """Planned proactive actions based on inspection findings or trends."""
    PRIORITY_CHOICES = [
        ('Critical', 'Critical'),
        ('High',     'High'),
        ('Medium',   'Medium'),
        ('Low',      'Low'),
    ]
    STATUS_CHOICES = [
        ('Planned',     'Planned'),
        ('In Progress', 'In Progress'),
        ('Completed',   'Completed'),
        ('Cancelled',   'Cancelled'),
    ]
    TYPE_CHOICES = [
        ('Lubrication',        'Lubrication'),
        ('Alignment',          'Alignment'),
        ('Belt Replacement',   'Belt Replacement'),
        ('Filter Change',      'Filter Change'),
        ('Calibration',        'Calibration'),
        ('Cleaning',           'Cleaning'),
        ('Tightening',         'Tightening'),
        ('Adjustment',         'Adjustment'),
        ('Part Replacement',   'Part Replacement'),
        ('Inspection',         'Inspection'),
        ('Other',              'Other'),
    ]

    asset         = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name='proactive_actions')
    title         = models.CharField(max_length=200)
    action_type   = models.CharField(max_length=50, choices=TYPE_CHOICES)
    priority      = models.CharField(max_length=20, choices=PRIORITY_CHOICES, default='Medium')
    status        = models.CharField(max_length=20, choices=STATUS_CHOICES, default='Planned')
    trigger_reason = models.TextField(help_text='What observation or data triggered this action?')
    action_plan   = models.TextField(blank=True, help_text='Detailed steps to take')
    assigned_to   = models.CharField(max_length=100, blank=True)
    planned_date  = models.DateField()
    completed_date = models.DateField(null=True, blank=True)
    estimated_hours = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    actual_hours  = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    result        = models.TextField(blank=True, help_text='Outcome after action was taken')
    created_by    = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at    = models.DateTimeField(auto_now_add=True)

    def is_overdue(self):
        from datetime import date
        return self.planned_date < date.today() and self.status not in ['Completed', 'Cancelled']

    def __str__(self):
        return f"{self.title} — {self.asset.name}"

    class Meta:
        ordering = ['planned_date']


# ── BREAKDOWN ANALYSIS ─────────────────────────────────────────────────────

class BreakdownAnalysis(models.Model):
    """Root cause analysis and failure analysis for completed breakdowns."""
    CAUSE_CATEGORY = [
        ('Mechanical',   'Mechanical Failure'),
        ('Electrical',   'Electrical Failure'),
        ('Operational',  'Operational Error'),
        ('Design',       'Design Deficiency'),
        ('Maintenance',  'Maintenance Error'),
        ('External',     'External Factor'),
        ('Wear',         'Normal Wear & Tear'),
        ('Unknown',      'Unknown'),
    ]
    METHOD_CHOICES = [
        ('5-Why',        '5-Why Analysis'),
        ('Fishbone',     'Fishbone (Ishikawa)'),
        ('FMEA',         'FMEA'),
        ('RCA',          'Root Cause Analysis'),
        ('Other',        'Other'),
    ]

    work_order      = models.OneToOneField(WorkOrder, on_delete=models.CASCADE,
                                           related_name='breakdown_analysis', null=True, blank=True)
    work_request    = models.ForeignKey(WorkRequest, on_delete=models.SET_NULL,
                                         null=True, blank=True, related_name='analyses')
    asset           = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name='breakdown_analyses')
    title           = models.CharField(max_length=200)
    failure_date    = models.DateField()
    restored_date   = models.DateField(null=True, blank=True)
    total_downtime  = models.DecimalField(max_digits=8, decimal_places=1, null=True, blank=True,
                                          help_text='Total downtime in hours')
    production_loss = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True,
                                          help_text='Estimated production loss (EGP)')
    repair_cost     = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    cause_category  = models.CharField(max_length=30, choices=CAUSE_CATEGORY)
    analysis_method = models.CharField(max_length=20, choices=METHOD_CHOICES, default='5-Why')

    # 5-Why fields
    why_1 = models.TextField(blank=True, verbose_name='Why 1 — What failed?')
    why_2 = models.TextField(blank=True, verbose_name='Why 2 — Why did it fail?')
    why_3 = models.TextField(blank=True, verbose_name='Why 3 — Why did that happen?')
    why_4 = models.TextField(blank=True, verbose_name='Why 4 — Why was that the case?')
    why_5 = models.TextField(blank=True, verbose_name='Why 5 — Root Cause')

    # Common (all methods) — ISO 9001:2015 10.2 / ISO 55001:2014 10.1
    problem_statement = models.TextField(blank=True, help_text='What happened, where, when, how big (facts only)')
    team_members      = models.CharField(max_length=250, blank=True, help_text='Analysis team (cross-functional)')
    immediate_action  = models.TextField(blank=True, verbose_name='Immediate / containment action')
    STATUS_CHOICES = [('Draft', 'Draft'), ('Under Review', 'Under Review'),
                      ('Approved', 'Approved'), ('Closed', 'Closed')]
    status            = models.CharField(max_length=15, choices=STATUS_CHOICES, default='Draft')

    # RCA (physical / human / latent roots)
    physical_cause = models.TextField(blank=True, help_text='Physical root: what physically failed and why')
    human_cause    = models.TextField(blank=True, help_text='Human root: decisions or actions that allowed it')
    latent_cause   = models.TextField(blank=True, help_text='Latent root: system, procedure, design or management gap')
    evidence       = models.TextField(blank=True, help_text='Evidence collected (photos, data, parts, interviews)')

    # Effectiveness verification (ISO 9001 10.2.1 e)
    EFFECT_CHOICES = [('Pending', 'Pending'), ('Effective', 'Effective'), ('Not effective', 'Not effective')]
    verified_effective = models.CharField(max_length=15, choices=EFFECT_CHOICES, default='Pending')
    verification_date  = models.DateField(null=True, blank=True)
    effectiveness_check = models.TextField(blank=True, help_text='How was effectiveness verified?')

    root_cause          = models.TextField(help_text='Final determined root cause')
    corrective_actions  = models.TextField(help_text='What was done to fix this breakdown?')
    preventive_actions  = models.TextField(blank=True, help_text='What will prevent this from happening again?')
    lessons_learned     = models.TextField(blank=True)
    recurrence_risk     = models.CharField(max_length=10, choices=[
        ('High','High'),('Medium','Medium'),('Low','Low')], default='Medium')
    analysed_by         = models.CharField(max_length=100, blank=True)
    approved_by         = models.CharField(max_length=100, blank=True)
    created_at          = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"BDA — {self.asset.name} ({self.failure_date})"

    class Meta:
        ordering = ['-failure_date']
        verbose_name = 'Breakdown Analysis'
        verbose_name_plural = 'Breakdown Analyses'

    @property
    def report_number(self):
        return f"BDA-{self.pk:04d}" if self.pk else "BDA-new"

    @property
    def total_cost(self):
        return (self.production_loss or 0) + (self.repair_cost or 0)


class BDAFishboneCause(models.Model):
    """One cause on the Ishikawa diagram (6M categories)."""
    CATEGORY_CHOICES = [
        ('Man', 'Man (people, skills, training)'),
        ('Machine', 'Machine (equipment, tooling)'),
        ('Method', 'Method (procedure, standard)'),
        ('Material', 'Material (parts, lubricant, raw material)'),
        ('Measurement', 'Measurement (inspection, data, calibration)'),
        ('Environment', 'Environment (heat, dust, power, plant)'),
    ]
    analysis = models.ForeignKey(BreakdownAnalysis, on_delete=models.CASCADE, related_name='fishbone_causes')
    category = models.CharField(max_length=15, choices=CATEGORY_CHOICES)
    cause    = models.CharField(max_length=250)
    is_root  = models.BooleanField(default=False, verbose_name='Root cause')

    class Meta:
        ordering = ['id']


class BDAFmeaRow(models.Model):
    """One FMEA line (IEC 60812 / SAE J1739 style). Scores 1-10."""
    analysis = models.ForeignKey(BreakdownAnalysis, on_delete=models.CASCADE, related_name='fmea_rows')
    item         = models.CharField(max_length=150, blank=True, verbose_name='Item / component')
    failure_mode = models.CharField(max_length=250)
    effect       = models.CharField(max_length=250, verbose_name='Effect of failure')
    cause        = models.CharField(max_length=250, verbose_name='Cause of failure')
    controls     = models.CharField(max_length=250, blank=True, verbose_name='Current controls')
    severity     = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(10)])
    occurrence   = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(10)])
    detection    = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(10)])
    action       = models.CharField(max_length=250, blank=True, verbose_name='Recommended action')
    owner        = models.CharField(max_length=100, blank=True)
    due_date     = models.DateField(null=True, blank=True)
    new_severity   = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(10)])
    new_occurrence = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(10)])
    new_detection  = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(10)])

    class Meta:
        ordering = ['id']

    @property
    def rpn(self):
        return self.severity * self.occurrence * self.detection

    @property
    def new_rpn(self):
        if self.new_severity and self.new_occurrence and self.new_detection:
            return self.new_severity * self.new_occurrence * self.new_detection
        return None

    @staticmethod
    def band(rpn):
        if rpn is None:
            return ''
        return 'Critical' if rpn >= 200 else 'High' if rpn >= 100 else 'Medium' if rpn >= 50 else 'Low'

    @property
    def priority(self):
        return self.band(self.rpn)

    @property
    def new_priority(self):
        return self.band(self.new_rpn)

    @property
    def severity_flag(self):
        return self.severity >= 9      # act on high severity regardless of RPN


class BDATimelineEvent(models.Model):
    """Sequence of events leading to the failure (RCA)."""
    analysis = models.ForeignKey(BreakdownAnalysis, on_delete=models.CASCADE, related_name='timeline')
    when     = models.CharField(max_length=60, help_text='e.g. 03/12 14:30')
    event    = models.CharField(max_length=300)

    class Meta:
        ordering = ['id']


# ── FACILITIES MANAGEMENT ──────────────────────────────────────────────────

class Facility(models.Model):
    """Locations, buildings, floors and zones in the facility."""
    STATION_TYPES = ['MV Station', 'LV Station', 'Water Station', 'Gas Station', 'Air Station']
    TYPE_CHOICES = [
        ('MV Station',    'Medium Voltage (MV) Station'),
        ('LV Station',    'Low Voltage (LV) Station / Transformers'),
        ('Water Station', 'Water Station'),
        ('Gas Station',   'Gas Station'),
        ('Air Station',   'Compressed Air Station'),
        ('Building',      'Building'),
        ('Floor',         'Floor'),
        ('Hall',          'Production Hall'),
        ('Zone',          'Zone / Area'),
        ('Substation',    'Electrical Substation'),
        ('Utility Room',  'Utility Room'),
        ('Warehouse',     'Warehouse'),
        ('Office',        'Office'),
        ('Outdoor',       'Outdoor Area'),
        ('Other',         'Other'),
    ]
    STATUS_CHOICES = [
        ('Active',        'Active / In Use'),
        ('Under Renovation', 'Under Renovation'),
        ('Closed',        'Closed'),
    ]

    code          = models.CharField(max_length=20, unique=True)
    name          = models.CharField(max_length=200)
    name_ar       = models.CharField(max_length=200, blank=True)
    facility_type = models.CharField(max_length=30, choices=TYPE_CHOICES)
    parent        = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True,
                                      related_name='sub_facilities')
    status        = models.CharField(max_length=30, choices=STATUS_CHOICES, default='Active')
    area_sqm      = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True,
                                        help_text='Area in square meters')
    responsible_person = models.CharField(max_length=100, blank=True)
    phone         = models.CharField(max_length=30, blank=True)
    notes         = models.TextField(blank=True)
    expected_shifts = models.CharField(max_length=60, blank=True, default='Morning',
                                       help_text='Shifts in which a daily round is expected (comma separated)')
    created_at    = models.DateTimeField(auto_now_add=True)

    @property
    def is_station(self):
        return self.facility_type in self.STATION_TYPES

    @property
    def shift_list(self):
        return [x for x in (self.expected_shifts or '').split(',') if x]

    def asset_count(self):
        return Asset.objects.filter(location__icontains=self.name).count()

    def __str__(self):
        return f"{self.code} — {self.name}"

    class Meta:
        ordering = ['code']
        verbose_name = 'Utility / Facility'
        verbose_name_plural = 'Utilities'


class FacilityServiceRequest(models.Model):
    """Service requests for facility issues — cleaning, AC, plumbing, civil works."""
    CATEGORY_CHOICES = [
        ('Civil',         'Civil / Construction'),
        ('Electrical',    'Electrical'),
        ('Plumbing',      'Plumbing'),
        ('HVAC',          'HVAC / Air Conditioning'),
        ('Cleaning',      'Cleaning / Housekeeping'),
        ('Security',      'Security'),
        ('IT',            'IT / Network'),
        ('Fire Safety',   'Fire Safety'),
        ('Pest Control',  'Pest Control'),
        ('Other',         'Other'),
    ]
    PRIORITY_CHOICES = [
        ('Urgent',   'Urgent'),
        ('High',     'High'),
        ('Medium',   'Medium'),
        ('Low',      'Low'),
    ]
    STATUS_CHOICES = [
        ('Open',        'Open'),
        ('In Progress', 'In Progress'),
        ('Completed',   'Completed'),
        ('Rejected',    'Rejected'),
    ]

    sr_number     = models.CharField(max_length=20, unique=True, editable=False)
    facility      = models.ForeignKey(Facility, on_delete=models.SET_NULL, null=True,
                                      related_name='service_requests')
    category      = models.CharField(max_length=30, choices=CATEGORY_CHOICES)
    priority      = models.CharField(max_length=20, choices=PRIORITY_CHOICES, default='Medium')
    status        = models.CharField(max_length=20, choices=STATUS_CHOICES, default='Open')
    title         = models.CharField(max_length=200)
    description   = models.TextField()
    reported_by   = models.CharField(max_length=100)
    reporter_phone = models.CharField(max_length=30, blank=True)
    assigned_to   = models.CharField(max_length=100, blank=True)
    due_date      = models.DateField(null=True, blank=True)
    completed_date = models.DateField(null=True, blank=True)
    cost          = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    notes         = models.TextField(blank=True)
    created_by    = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at    = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if not self.sr_number:
            last = FacilityServiceRequest.objects.order_by('id').last()
            num  = (last.id + 1) if last else 1
            self.sr_number = f"SR-{num:04d}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.sr_number} — {self.title}"

    class Meta:
        ordering = ['-created_at']


# ── UTILITIES: components, reading catalogue, daily rounds ────────────────

class ComponentType(models.Model):
    """Catalogue entry: Transformer, Pump, Gas regulator ... Drives nameplate fields and round checklist."""
    name       = models.CharField(max_length=80, unique=True)
    name_ar    = models.CharField(max_length=80, blank=True)
    icon       = models.CharField(max_length=8, blank=True, default='⚙️')
    station_types = models.CharField(max_length=200, blank=True,
                       help_text='Station types where it is normally used (comma separated)')
    default_specs = models.TextField(blank=True,
                       help_text='Nameplate fields suggested for a new component, one per line: Name|unit')
    sort_order = models.PositiveSmallIntegerField(default=0)
    is_active  = models.BooleanField(default=True)

    class Meta:
        ordering = ['sort_order', 'name']

    def __str__(self):
        return self.name

    @property
    def spec_suggestions(self):
        out = []
        for line in (self.default_specs or '').splitlines():
            if line.strip():
                n, _, u = line.partition('|')
                out.append((n.strip(), u.strip()))
        return out


class ReadingParameter(models.Model):
    """One item on the technician's daily check for a component type."""
    KIND_CHOICES = [('number', 'Number'), ('ok', 'OK / Not OK'),
                    ('choice', 'Choice list'), ('text', 'Text')]
    component_type = models.ForeignKey(ComponentType, on_delete=models.CASCADE, related_name='parameters')
    name       = models.CharField(max_length=100)
    name_ar    = models.CharField(max_length=100, blank=True)
    unit       = models.CharField(max_length=20, blank=True)
    kind       = models.CharField(max_length=10, choices=KIND_CHOICES, default='number')
    choices    = models.CharField(max_length=200, blank=True, help_text='Comma separated, for Choice list')
    abnormal_values = models.CharField(max_length=200, blank=True,
                       help_text='Choice values that are abnormal (comma separated)')
    min_normal = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    max_normal = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    is_cumulative = models.BooleanField(default=False,
                       help_text='Running-hours / meter reading: must not go down between rounds')
    required   = models.BooleanField(default=True)
    sort_order = models.PositiveSmallIntegerField(default=0)
    is_active  = models.BooleanField(default=True)

    class Meta:
        ordering = ['sort_order', 'id']

    def __str__(self):
        return f"{self.component_type.name}: {self.name}"

    @property
    def choice_list(self):
        return [c.strip() for c in (self.choices or '').split(',') if c.strip()]

    @property
    def abnormal_list(self):
        return [c.strip() for c in (self.abnormal_values or '').split(',') if c.strip()]

    @property
    def range_text(self):
        if self.kind != 'number':
            return ''
        lo, hi = self.min_normal, self.max_normal
        f = lambda x: ('%f' % x).rstrip('0').rstrip('.')
        if lo is not None and hi is not None:
            return f"{f(lo)} – {f(hi)}"
        if hi is not None:
            return f"≤ {f(hi)}"
        if lo is not None:
            return f"≥ {f(lo)}"
        return ''


class UtilityComponent(models.Model):
    """A transformer, pump, regulator ... installed in a station."""
    STATUS_CHOICES = [('In Service', 'In Service'), ('Standby', 'Standby'),
                      ('Out of Service', 'Out of Service')]
    facility       = models.ForeignKey(Facility, on_delete=models.CASCADE, related_name='components')
    component_type = models.ForeignKey(ComponentType, on_delete=models.PROTECT, related_name='components')
    tag            = models.CharField(max_length=30, help_text='e.g. TR-01, P-03')
    name           = models.CharField(max_length=150, blank=True)
    status         = models.CharField(max_length=20, choices=STATUS_CHOICES, default='In Service')
    asset          = models.ForeignKey(Asset, on_delete=models.SET_NULL, null=True, blank=True,
                                       related_name='utility_components',
                                       help_text='Link to the asset register for work orders and PM')
    manufacturer   = models.CharField(max_length=100, blank=True)
    model_no       = models.CharField(max_length=100, blank=True)
    serial_no      = models.CharField(max_length=100, blank=True)
    install_date   = models.DateField(null=True, blank=True)
    notes          = models.TextField(blank=True)
    sort_order     = models.PositiveSmallIntegerField(default=0)
    created_at     = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['facility', 'sort_order', 'tag']
        unique_together = [('facility', 'tag')]

    def __str__(self):
        return f"{self.tag} {self.name}".strip()

    @property
    def title(self):
        return f"{self.tag} — {self.name}" if self.name else self.tag


class ComponentSpec(models.Model):
    """Nameplate / design data row (rated kW, kVA, voltage, flow ...)."""
    component = models.ForeignKey(UtilityComponent, on_delete=models.CASCADE, related_name='specs')
    name  = models.CharField(max_length=80)
    value = models.CharField(max_length=60)
    unit  = models.CharField(max_length=20, blank=True)

    class Meta:
        ordering = ['id']

    def __str__(self):
        return f"{self.name}: {self.value} {self.unit}".strip()


class ComponentLimit(models.Model):
    """Per-component override of a parameter's normal range (e.g. each pump has its own rated current)."""
    component  = models.ForeignKey(UtilityComponent, on_delete=models.CASCADE, related_name='limits')
    parameter  = models.ForeignKey(ReadingParameter, on_delete=models.CASCADE, related_name='overrides')
    min_normal = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    max_normal = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)

    class Meta:
        unique_together = [('component', 'parameter')]


class UtilityRound(models.Model):
    """One technician round on one station in one shift (a controlled record)."""
    SHIFT_CHOICES = [('Morning', 'Morning'), ('Afternoon', 'Afternoon'), ('Night', 'Night')]
    STATUS_CHOICES = [('Draft', 'Draft'), ('Submitted', 'Submitted'), ('Reviewed', 'Reviewed')]
    facility    = models.ForeignKey(Facility, on_delete=models.CASCADE, related_name='rounds')
    round_date  = models.DateField()
    shift       = models.CharField(max_length=10, choices=SHIFT_CHOICES, default='Morning')
    status      = models.CharField(max_length=10, choices=STATUS_CHOICES, default='Draft')
    performed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name='utility_rounds')
    performer_name = models.CharField(max_length=100, blank=True)
    remarks     = models.TextField(blank=True)
    abnormal_count = models.PositiveIntegerField(default=0)
    submitted_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.CharField(max_length=100, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.CharField(max_length=250, blank=True)
    created_at  = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-round_date', '-id']
        unique_together = [('facility', 'round_date', 'shift')]

    @property
    def number(self):
        return f"UR-{self.pk:05d}" if self.pk else "UR-new"

    def __str__(self):
        return f"{self.facility.code} {self.round_date} {self.shift}"


class UtilityReading(models.Model):
    round     = models.ForeignKey(UtilityRound, on_delete=models.CASCADE, related_name='readings')
    component = models.ForeignKey(UtilityComponent, on_delete=models.CASCADE, related_name='readings')
    parameter = models.ForeignKey(ReadingParameter, on_delete=models.CASCADE, related_name='readings')
    value_num  = models.DecimalField(max_digits=14, decimal_places=3, null=True, blank=True)
    value_text = models.CharField(max_length=120, blank=True)
    is_abnormal = models.BooleanField(default=False)
    comment    = models.CharField(max_length=250, blank=True)

    class Meta:
        unique_together = [('round', 'component', 'parameter')]
        ordering = ['component__sort_order', 'component__tag', 'parameter__sort_order']

    @property
    def display(self):
        if self.parameter.kind == 'number' and self.value_num is not None:
            return ('%f' % self.value_num).rstrip('0').rstrip('.')
        return self.value_text


# ══════════════════════════════════════════════════════════════════════════
# ISO MODULES
# ══════════════════════════════════════════════════════════════════════════

# ── MODULE 1: CALIBRATION MANAGEMENT ──────────────────────────────────────

class Instrument(models.Model):
    """Measuring instruments and gauges requiring calibration."""
    TYPE_CHOICES = [
        ('Pressure Gauge',    'Pressure Gauge'),
        ('Temperature',       'Temperature Meter/Sensor'),
        ('Multimeter',        'Electrical Multimeter'),
        ('Clamp Meter',       'Clamp Meter'),
        ('Torque Wrench',     'Torque Wrench'),
        ('Vernier Caliper',   'Vernier Caliper'),
        ('Micrometer',        'Micrometer'),
        ('Flow Meter',        'Flow Meter'),
        ('Vibration Meter',   'Vibration Meter'),
        ('Sound Level Meter', 'Sound Level Meter'),
        ('Scale/Balance',     'Scale / Balance'),
        ('Thermometer',       'Thermometer'),
        ('Hygrometer',        'Hygrometer'),
        ('Tachometer',        'Tachometer'),
        ('Power Analyzer',    'Power Analyzer'),
        ('Other',             'Other'),
    ]
    FREQUENCY_CHOICES = [
        ('Monthly',    'Monthly'),
        ('Quarterly',  'Quarterly (3 months)'),
        ('Semi-Annual','Semi-Annual (6 months)'),
        ('Annual',     'Annual (12 months)'),
        ('2 Years',    'Every 2 Years'),
    ]
    STATUS_CHOICES = [
        ('Active',      'Active — In Service'),
        ('Due',         'Calibration Due'),
        ('Overdue',     'Overdue'),
        ('In Cal',      'Sent for Calibration'),
        ('Out of Service', 'Out of Service'),
        ('Scrapped',    'Scrapped'),
    ]

    instrument_id    = models.CharField(max_length=50, unique=True)
    name             = models.CharField(max_length=200)
    instrument_type  = models.CharField(max_length=50, choices=TYPE_CHOICES)
    manufacturer     = models.CharField(max_length=100, blank=True)
    model_number     = models.CharField(max_length=100, blank=True)
    serial_number    = models.CharField(max_length=100, blank=True)
    range_min        = models.CharField(max_length=50, blank=True, verbose_name='Measurement Range Min')
    range_max        = models.CharField(max_length=50, blank=True, verbose_name='Measurement Range Max')
    unit             = models.CharField(max_length=30, blank=True, verbose_name='Measurement Unit')
    accuracy         = models.CharField(max_length=50, blank=True, verbose_name='Accuracy / Tolerance')
    location         = models.CharField(max_length=200, blank=True)
    asset            = models.ForeignKey(Asset, on_delete=models.SET_NULL, null=True, blank=True,
                                         related_name='instruments', verbose_name='Used on Asset')
    responsible_person = models.CharField(max_length=100, blank=True)
    calibration_frequency = models.CharField(max_length=20, choices=FREQUENCY_CHOICES, default='Annual')
    last_calibration = models.DateField(null=True, blank=True)
    next_calibration = models.DateField(null=True, blank=True)
    calibration_lab  = models.CharField(max_length=200, blank=True, verbose_name='Calibration Laboratory')
    status           = models.CharField(max_length=20, choices=STATUS_CHOICES, default='Active')
    iso_reference    = models.CharField(max_length=100, blank=True, default='ISO 9001:2015 Cl.7.1.5',
                                        verbose_name='ISO Reference')
    notes            = models.TextField(blank=True)
    created_at       = models.DateTimeField(auto_now_add=True)

    def is_overdue(self):
        from datetime import date
        return self.next_calibration and self.next_calibration < date.today()

    def days_until_due(self):
        from datetime import date
        if self.next_calibration:
            return (self.next_calibration - date.today()).days
        return None

    def __str__(self):
        return f"{self.instrument_id} — {self.name}"

    class Meta:
        ordering = ['next_calibration']


class CalibrationRecord(models.Model):
    """History of calibration events for each instrument."""
    RESULT_CHOICES = [
        ('Pass',           'Pass — Within Tolerance'),
        ('Pass with Note', 'Pass with Note'),
        ('Fail',           'Fail — Out of Tolerance'),
        ('Adjusted',       'Adjusted & Pass'),
        ('Scrapped',       'Scrapped'),
    ]

    instrument       = models.ForeignKey(Instrument, on_delete=models.CASCADE,
                                          related_name='calibration_records')
    calibration_date = models.DateField()
    next_due         = models.DateField()
    performed_by     = models.CharField(max_length=100)
    lab_name         = models.CharField(max_length=200, blank=True)
    certificate_number = models.CharField(max_length=100, blank=True)
    result           = models.CharField(max_length=20, choices=RESULT_CHOICES)
    reading_before   = models.CharField(max_length=100, blank=True, verbose_name='Reading Before Calibration')
    reading_after    = models.CharField(max_length=100, blank=True, verbose_name='Reading After Calibration')
    reference_standard = models.CharField(max_length=200, blank=True)
    temperature_c    = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True,
                                           verbose_name='Ambient Temperature (°C)')
    humidity_pct     = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True,
                                           verbose_name='Humidity (%)')
    notes            = models.TextField(blank=True)
    created_by       = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at       = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.instrument.instrument_id} — {self.calibration_date} — {self.result}"

    class Meta:
        ordering = ['-calibration_date']


# ── MODULE 2: NCR & CORRECTIVE ACTIONS ────────────────────────────────────

class NonConformance(models.Model):
    """Non-Conformance Reports (NCR) — ISO 9001 Cl.10.2, ISO 14001 Cl.10.2"""
    SOURCE_CHOICES = [
        ('Internal Audit',    'Internal Audit'),
        ('External Audit',    'External Audit (Certification Body)'),
        ('Customer Complaint','Customer Complaint'),
        ('Process Monitoring','Process Monitoring'),
        ('Supplier Issue',    'Supplier Issue'),
        ('Incident',          'Incident / Near Miss'),
        ('Inspection',        'Inspection Finding'),
        ('Other',             'Other'),
    ]
    GRADE_CHOICES = [
        ('Major',       'Major Non-Conformance'),
        ('Minor',       'Minor Non-Conformance'),
        ('Observation', 'Observation'),
        ('Opportunity', 'Opportunity for Improvement'),
    ]
    ISO_CHOICES = [
        ('ISO 9001',  'ISO 9001:2015'),
        ('ISO 14001', 'ISO 14001:2015'),
        ('ISO 55001', 'ISO 55001:2014'),
        ('ISO 45001', 'ISO 45001:2018'),
        ('Internal',  'Internal Standard'),
        ('Other',     'Other'),
    ]
    STATUS_CHOICES = [
        ('Open',           'Open'),
        ('Under Analysis', 'Under Root Cause Analysis'),
        ('Action Planned', 'Corrective Action Planned'),
        ('In Progress',    'Corrective Action In Progress'),
        ('Completed',      'Action Completed'),
        ('Verified',       'Verified Effective — Closed'),
        ('Rejected',       'Rejected / Invalid'),
    ]

    ncr_number       = models.CharField(max_length=20, unique=True, editable=False)
    title            = models.CharField(max_length=200)
    source           = models.CharField(max_length=30, choices=SOURCE_CHOICES)
    grade            = models.CharField(max_length=20, choices=GRADE_CHOICES)
    iso_standard     = models.CharField(max_length=20, choices=ISO_CHOICES)
    iso_clause       = models.CharField(max_length=50, blank=True,
                                        verbose_name='ISO Clause Reference',
                                        help_text='e.g. 7.1.5, 8.1, 10.2')
    department       = models.CharField(max_length=100, blank=True)
    description      = models.TextField(verbose_name='Description of Non-Conformance')
    evidence         = models.TextField(blank=True, verbose_name='Objective Evidence')
    immediate_action = models.TextField(blank=True, verbose_name='Immediate / Containment Action')
    root_cause       = models.TextField(blank=True)
    corrective_action = models.TextField(blank=True)
    preventive_action = models.TextField(blank=True)
    status           = models.CharField(max_length=20, choices=STATUS_CHOICES, default='Open')
    raised_by        = models.CharField(max_length=100)
    assigned_to      = models.CharField(max_length=100, blank=True)
    target_date      = models.DateField(null=True, blank=True)
    completed_date   = models.DateField(null=True, blank=True)
    verified_by      = models.CharField(max_length=100, blank=True)
    verified_date    = models.DateField(null=True, blank=True)
    verification_notes = models.TextField(blank=True)
    linked_wo        = models.ForeignKey(WorkOrder, on_delete=models.SET_NULL,
                                          null=True, blank=True, related_name='ncrs')
    created_by       = models.ForeignKey(User, on_delete=models.SET_NULL,
                                          null=True, blank=True)
    created_at       = models.DateTimeField(auto_now_add=True)
    updated_at       = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        if not self.ncr_number:
            last = NonConformance.objects.order_by('id').last()
            num  = (last.id + 1) if last else 1
            self.ncr_number = f"NCR-{num:04d}"
        super().save(*args, **kwargs)

    def is_overdue(self):
        from datetime import date
        return (self.target_date and self.target_date < date.today()
                and self.status not in ['Verified', 'Rejected'])

    def __str__(self):
        return f"{self.ncr_number} — {self.title}"

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Non-Conformance'
        verbose_name_plural = 'Non-Conformances'


# ── MODULE 3: ISO DOCUMENT CONTROL ────────────────────────────────────────

class ISODocument(models.Model):
    """Controlled documents — procedures, work instructions, forms, records."""
    TYPE_CHOICES = [
        ('Procedure',         'Procedure (PR)'),
        ('Work Instruction',  'Work Instruction (WI)'),
        ('Form',              'Form / Template (FM)'),
        ('Record',            'Record (RC)'),
        ('Policy',            'Policy'),
        ('Manual',            'Manual'),
        ('External Document', 'External Document'),
        ('Drawing',           'Drawing / Specification'),
    ]
    STATUS_CHOICES = [
        ('Draft',    'Draft'),
        ('Review',   'Under Review'),
        ('Approved', 'Approved — Controlled'),
        ('Obsolete', 'Obsolete'),
    ]
    ISO_CHOICES = [
        ('ISO 9001',  'ISO 9001:2015'),
        ('ISO 14001', 'ISO 14001:2015'),
        ('ISO 55001', 'ISO 55001:2014'),
        ('All',       'All Standards'),
        ('Internal',  'Internal Only'),
    ]

    doc_number       = models.CharField(max_length=50, unique=True, verbose_name='Document Number')
    title            = models.CharField(max_length=300)
    doc_type         = models.CharField(max_length=30, choices=TYPE_CHOICES)
    iso_standard     = models.CharField(max_length=20, choices=ISO_CHOICES)
    iso_clause       = models.CharField(max_length=100, blank=True, verbose_name='Related ISO Clause(s)')
    department       = models.CharField(max_length=100, blank=True)
    revision         = models.CharField(max_length=10, default='00', verbose_name='Revision No.')
    status           = models.CharField(max_length=20, choices=STATUS_CHOICES, default='Draft')
    prepared_by      = models.CharField(max_length=100, blank=True)
    reviewed_by      = models.CharField(max_length=100, blank=True)
    approved_by      = models.CharField(max_length=100, blank=True)
    issue_date       = models.DateField(null=True, blank=True)
    review_date      = models.DateField(null=True, blank=True, verbose_name='Next Review Date')
    scope            = models.TextField(blank=True, verbose_name='Scope / Purpose')
    location         = models.CharField(max_length=300, blank=True,
                                        verbose_name='Storage Location / File Path',
                                        help_text='e.g. Server/ISO/Procedures/PR-001 or SharePoint link')
    change_summary   = models.TextField(blank=True, verbose_name='Change / Revision Summary')
    notes            = models.TextField(blank=True)
    created_by       = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at       = models.DateTimeField(auto_now_add=True)
    updated_at       = models.DateTimeField(auto_now=True)

    def is_due_for_review(self):
        from datetime import date
        return self.review_date and self.review_date <= date.today()

    def __str__(self):
        return f"{self.doc_number} Rev.{self.revision} — {self.title}"

    class Meta:
        ordering = ['doc_number']
        verbose_name = 'ISO Document'


# ── MODULE 4: INTERNAL AUDIT ───────────────────────────────────────────────

class InternalAudit(models.Model):
    """Internal audit plans and results."""
    TYPE_CHOICES = [
        ('System',   'System Audit'),
        ('Process',  'Process Audit'),
        ('Product',  'Product / Output Audit'),
        ('Supplier', 'Supplier Audit'),
    ]
    STATUS_CHOICES = [
        ('Planned',    'Planned'),
        ('In Progress','In Progress'),
        ('Completed',  'Completed'),
        ('Cancelled',  'Cancelled'),
    ]
    ISO_CHOICES = [
        ('ISO 9001',  'ISO 9001:2015'),
        ('ISO 14001', 'ISO 14001:2015'),
        ('ISO 55001', 'ISO 55001:2014'),
        ('Combined',  'Combined Audit'),
    ]

    audit_number     = models.CharField(max_length=20, unique=True, editable=False)
    title            = models.CharField(max_length=200)
    iso_standard     = models.CharField(max_length=20, choices=ISO_CHOICES)
    audit_type       = models.CharField(max_length=20, choices=TYPE_CHOICES, default='System')
    department       = models.CharField(max_length=100)
    clauses_audited  = models.CharField(max_length=300, blank=True,
                                         help_text='e.g. 4.1, 4.2, 7.1, 8.1')
    lead_auditor     = models.CharField(max_length=100)
    audit_team       = models.TextField(blank=True, help_text='Other auditors involved')
    auditee          = models.CharField(max_length=100, blank=True, verbose_name='Auditee / Department Head')
    planned_date     = models.DateField()
    actual_date      = models.DateField(null=True, blank=True)
    duration_hours   = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    status           = models.CharField(max_length=20, choices=STATUS_CHOICES, default='Planned')
    scope            = models.TextField(blank=True)
    checklist_notes  = models.TextField(blank=True, verbose_name='Audit Checklist & Notes')
    summary          = models.TextField(blank=True, verbose_name='Audit Summary')
    major_nc_count   = models.PositiveIntegerField(default=0, verbose_name='Major NCs Found')
    minor_nc_count   = models.PositiveIntegerField(default=0, verbose_name='Minor NCs Found')
    observation_count = models.PositiveIntegerField(default=0, verbose_name='Observations')
    ofi_count        = models.PositiveIntegerField(default=0, verbose_name='Opportunities for Improvement')
    overall_result   = models.CharField(max_length=50, blank=True,
                                         verbose_name='Overall Audit Result')
    next_audit_date  = models.DateField(null=True, blank=True)
    created_by       = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at       = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if not self.audit_number:
            last = InternalAudit.objects.order_by('id').last()
            num  = (last.id + 1) if last else 1
            self.audit_number = f"AUD-{num:04d}"
        super().save(*args, **kwargs)

    def total_findings(self):
        return self.major_nc_count + self.minor_nc_count + self.observation_count + self.ofi_count

    def __str__(self):
        return f"{self.audit_number} — {self.title}"

    class Meta:
        ordering = ['-planned_date']


# ── MODULE 5: ENVIRONMENTAL ASPECTS (ISO 14001) ────────────────────────────

class EnvironmentalAspect(models.Model):
    """Environmental aspects and impacts register — ISO 14001 Cl.6.1.2"""
    ASPECT_CHOICES = [
        ('Air Emission',      'Air Emission'),
        ('Water Discharge',   'Water Discharge'),
        ('Waste Generation',  'Waste Generation'),
        ('Soil Contamination','Soil Contamination'),
        ('Energy Use',        'Energy Use'),
        ('Water Use',         'Water Consumption'),
        ('Noise',             'Noise / Vibration'),
        ('Chemical Use',      'Chemical Use / Storage'),
        ('Spill Risk',        'Spill / Leak Risk'),
        ('Other',             'Other'),
    ]
    CONDITION_CHOICES = [
        ('Normal',     'Normal Operations'),
        ('Abnormal',   'Abnormal Operations'),
        ('Emergency',  'Emergency Conditions'),
    ]
    SIGNIFICANCE_CHOICES = [
        ('Significant',     'Significant'),
        ('Non-Significant', 'Non-Significant'),
    ]

    aspect_number    = models.CharField(max_length=20, unique=True, editable=False)
    activity         = models.CharField(max_length=200, verbose_name='Activity / Process / Product')
    aspect           = models.CharField(max_length=50, choices=ASPECT_CHOICES)
    impact           = models.CharField(max_length=300, verbose_name='Environmental Impact')
    condition        = models.CharField(max_length=20, choices=CONDITION_CHOICES, default='Normal')
    department       = models.CharField(max_length=100, blank=True)
    asset            = models.ForeignKey(Asset, on_delete=models.SET_NULL, null=True, blank=True,
                                          related_name='env_aspects')
    # Significance evaluation (1-5 scale)
    severity         = models.IntegerField(default=3, verbose_name='Severity (1-5)')
    probability      = models.IntegerField(default=3, verbose_name='Probability (1-5)')
    detection        = models.IntegerField(default=3, verbose_name='Detection Difficulty (1-5)')
    significance_score = models.IntegerField(default=0, editable=False)
    significance     = models.CharField(max_length=20, choices=SIGNIFICANCE_CHOICES,
                                         default='Non-Significant')
    legal_requirement = models.TextField(blank=True, verbose_name='Applicable Legal Requirements')
    control_measure  = models.TextField(blank=True, verbose_name='Control Measures / Actions')
    objective        = models.TextField(blank=True, verbose_name='Environmental Objective / Target')
    responsible      = models.CharField(max_length=100, blank=True)
    review_date      = models.DateField(null=True, blank=True)
    notes            = models.TextField(blank=True)
    created_by       = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at       = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if not self.aspect_number:
            last = EnvironmentalAspect.objects.order_by('id').last()
            num  = (last.id + 1) if last else 1
            self.aspect_number = f"ENV-{num:04d}"
        self.significance_score = self.severity * self.probability * self.detection
        self.significance = 'Significant' if self.significance_score >= 27 else 'Non-Significant'
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.aspect_number} — {self.activity} / {self.aspect}"

    class Meta:
        ordering = ['-significance_score']


# ── SAFETY PERMIT MODULE (Work Permit / Permit to Work) ───────────────────

class SafetyPermit(models.Model):
    """
    Digital Permit to Work — replaces paper safety permission forms.
    Automatically generated when a Work Order is created, reviewed and
    approved by a safety-authorized user before maintenance work starts.
    """
    PERMIT_TYPE_CHOICES = [
        ('General',         'General Work Permit'),
        ('Hot Work',        'Hot Work Permit (Welding/Cutting/Grinding)'),
        ('Confined Space',  'Confined Space Entry Permit'),
        ('Electrical',      'Electrical Isolation / LOTO Permit'),
        ('Working at Height','Working at Height Permit'),
        ('Excavation',      'Excavation Permit'),
        ('Lifting',         'Lifting Operation Permit'),
        ('Chemical',        'Chemical Handling Permit'),
        ('Other',           'Other'),
    ]
    STATUS_CHOICES = [
        ('Pending',   'Pending Approval'),
        ('Approved',  'Approved — Work May Start'),
        ('Active',    'Active — Work In Progress'),
        ('Suspended', 'Suspended'),
        ('Closed',    'Closed — Work Completed'),
        ('Rejected',  'Rejected'),
        ('Expired',   'Expired'),
    ]
    RISK_LEVEL_CHOICES = [
        ('Low',      'Low Risk'),
        ('Medium',   'Medium Risk'),
        ('High',     'High Risk'),
        ('Critical', 'Critical Risk'),
    ]

    permit_number     = models.CharField(max_length=20, unique=True, editable=False)
    work_order        = models.ForeignKey(WorkOrder, on_delete=models.CASCADE,
                                          related_name='safety_permits')
    permit_type       = models.CharField(max_length=30, choices=PERMIT_TYPE_CHOICES, default='General')
    status            = models.CharField(max_length=20, choices=STATUS_CHOICES, default='Pending')
    risk_level        = models.CharField(max_length=20, choices=RISK_LEVEL_CHOICES, default='Medium')

    # Work details — pulled from WO automatically, editable
    work_description  = models.TextField(verbose_name='Description of Work to be Performed')
    location          = models.CharField(max_length=300, blank=True)

    # People
    requested_by      = models.CharField(max_length=100, verbose_name='Permit Requested By (Technician)')
    workers_involved   = models.TextField(blank=True, verbose_name='Names of All Workers on Site')
    supervisor         = models.CharField(max_length=100, blank=True, verbose_name='Direct Supervisor')
    approved_by        = models.CharField(max_length=100, blank=True, verbose_name='Safety Officer / Approver')

    # Hazards & precautions (checklist style, stored as text for flexibility)
    hazards_identified  = models.TextField(blank=True, verbose_name='Hazards Identified')
    ppe_required        = models.TextField(blank=True, verbose_name='Required PPE')
    precautions_taken   = models.TextField(blank=True, verbose_name='Precautions / Control Measures')
    isolation_required  = models.BooleanField(default=False, verbose_name='Isolation / LOTO Required')
    isolation_details    = models.TextField(blank=True, verbose_name='Isolation Details (points, tags, locks)')
    fire_watch_required  = models.BooleanField(default=False, verbose_name='Fire Watch Required')
    gas_test_required    = models.BooleanField(default=False, verbose_name='Gas Test Required')
    gas_test_result      = models.CharField(max_length=200, blank=True, verbose_name='Gas Test Result')

    # Validity
    valid_from         = models.DateTimeField(default=timezone.now)
    valid_until         = models.DateTimeField(null=True, blank=True)

    # Approval trail
    approval_notes      = models.TextField(blank=True)
    rejection_reason     = models.TextField(blank=True)
    approved_at          = models.DateTimeField(null=True, blank=True)

    # Closure
    closed_by           = models.CharField(max_length=100, blank=True)
    closed_at            = models.DateTimeField(null=True, blank=True)
    closure_notes        = models.TextField(blank=True, verbose_name='Site Cleared / Closure Notes')

    created_by          = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                                            related_name='created_permits')
    created_at           = models.DateTimeField(auto_now_add=True)
    updated_at            = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        if not self.permit_number:
            last = SafetyPermit.objects.order_by('id').last()
            num  = (last.id + 1) if last else 1
            self.permit_number = f"PTW-{num:04d}"
        super().save(*args, **kwargs)

    def is_expired(self):
        from datetime import datetime
        return (self.valid_until and self.valid_until < timezone.now()
                and self.status not in ['Closed', 'Rejected'])

    def response_time_hours(self):
        """
        Time from permit creation (requested) to the safety officer's
        decision (approved_at — set on both Approve and Reject).
        Returns None if not yet decided.
        """
        if self.approved_at and self.created_at:
            delta = self.approved_at - self.created_at
            return round(delta.total_seconds() / 3600, 2)
        return None

    def response_time_display(self):
        """Human-friendly response time, e.g. '2h 15m' or '1d 3h'."""
        hours = self.response_time_hours()
        if hours is None:
            return None
        total_minutes = int(hours * 60)
        days, rem_minutes = divmod(total_minutes, 1440)
        hrs, mins = divmod(rem_minutes, 60)
        if days > 0:
            return f"{days}d {hrs}h"
        elif hrs > 0:
            return f"{hrs}h {mins}m"
        else:
            return f"{mins}m"

    def __str__(self):
        return f"{self.permit_number} — {self.get_permit_type_display()} — {self.work_order.wo_number}"

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Safety Permit'
        verbose_name_plural = 'Safety Permits'


# ══════════════════════════════════════════════════════════════════════════
# MONTHLY PREVENTIVE MAINTENANCE PLAN  (form EG-FR-36)
# ══════════════════════════════════════════════════════════════════════════

class PMMonthlyPlan(models.Model):
    """
    One monthly preventive maintenance plan (the paper form EG-FR-36).
    Uploaded from Excel; every previous month stays available as history.
    """
    MONTH_CHOICES = [
        (1, 'January'), (2, 'February'), (3, 'March'), (4, 'April'),
        (5, 'May'), (6, 'June'), (7, 'July'), (8, 'August'),
        (9, 'September'), (10, 'October'), (11, 'November'), (12, 'December'),
    ]

    year   = models.PositiveSmallIntegerField()
    month  = models.PositiveSmallIntegerField(choices=MONTH_CHOICES)

    # Document control — mirrors the header/footer of the paper form
    form_number = models.CharField(max_length=30, default='EG-FR-36')
    revision    = models.CharField(max_length=10, default='2')

    # Sign-off block of the paper form
    pm_manager_name          = models.CharField(max_length=100, blank=True,
                                                verbose_name='Preventive Maintenance Manager')
    planning_manager_name    = models.CharField(max_length=100, blank=True,
                                                verbose_name='Planning Manager')
    engineering_manager_name = models.CharField(max_length=100, blank=True,
                                                verbose_name='Engineering Department Manager')

    notes           = models.TextField(blank=True)
    source_filename = models.CharField(max_length=255, blank=True)
    uploaded_by     = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                                        related_name='uploaded_pm_plans')
    uploaded_at     = models.DateTimeField(auto_now_add=True)
    updated_at      = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-year', '-month']
        unique_together = [('year', 'month')]
        verbose_name = 'Monthly PM Plan'
        verbose_name_plural = 'Monthly PM Plans'

    def __str__(self):
        return f"{self.month_name} {self.year}"

    @property
    def month_name(self):
        return dict(self.MONTH_CHOICES).get(self.month, str(self.month))

    @property
    def days_in_month(self):
        import calendar
        return calendar.monthrange(self.year, self.month)[1]

    def stats(self):
        """Counts used on the list page, detail page and reports."""
        today = timezone.localdate()
        days = PMPlanDay.objects.filter(item__plan=self)
        total = days.count()
        completed = days.filter(status='Completed').count()
        not_done = days.filter(status='Not Done').count()
        overdue = days.filter(status='Planned', date__lt=today).count()
        upcoming = days.filter(status='Planned', date__gte=today).count()
        due_so_far = completed + not_done + overdue          # tasks whose date has arrived
        compliance = round(completed * 100 / due_so_far) if due_so_far else None
        progress = round(completed * 100 / total) if total else 0
        return {
            'machines': self.items.count(),
            'total': total, 'completed': completed, 'not_done': not_done,
            'overdue': overdue, 'upcoming': upcoming,
            'compliance': compliance, 'progress': progress,
        }


class PMPlanItem(models.Model):
    """A machine/equipment row in a monthly plan (one row of the paper form)."""
    plan         = models.ForeignKey(PMMonthlyPlan, on_delete=models.CASCADE, related_name='items')
    machine_code = models.CharField(max_length=50)
    machine_name = models.CharField(max_length=200, blank=True)
    frequency    = models.CharField(max_length=20, blank=True,
                                    help_text='Frequency code as written on the plan (e.g. M, H, Y)')
    asset        = models.ForeignKey(Asset, on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name='monthly_pm_items',
                                     help_text='Linked automatically when the code matches an Asset ID')
    sort_order   = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['sort_order', 'id']
        unique_together = [('plan', 'machine_code')]

    def __str__(self):
        return f"{self.machine_code} — {self.machine_name}" if self.machine_name else self.machine_code

    @property
    def short_name(self):
        """First part of a bilingual 'English | Arabic' name, used where space is tight."""
        return self.machine_name.split(' | ')[0].strip() if self.machine_name else ''


class PMPlanDay(models.Model):
    """
    One planned PM task: a machine on a specific date.
    Also holds the execution record once the work is done.
    """
    STATUS_CHOICES = [
        ('Planned',   'Planned'),
        ('Completed', 'Completed'),
        ('Not Done',  'Not Done'),
    ]

    item   = models.ForeignKey(PMPlanItem, on_delete=models.CASCADE, related_name='days')
    date   = models.DateField(db_index=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='Planned')

    # Execution record
    mechanical_activities = models.TextField(blank=True, verbose_name='Mechanical activities')
    electrical_activities = models.TextField(blank=True, verbose_name='Electrical activities')
    performed_by          = models.CharField(max_length=200, blank=True,
                                             verbose_name='Performed by (names)')
    notes                 = models.TextField(blank=True, verbose_name='Notes / reason if not done')
    completed_at          = models.DateTimeField(null=True, blank=True)
    recorded_by           = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                                              related_name='recorded_pm_days',
                                              verbose_name='Recorded by (system user)')

    class Meta:
        ordering = ['date', 'item__sort_order']
        unique_together = [('item', 'date')]

    def __str__(self):
        return f"{self.item.machine_code} — {self.date}"

    @property
    def is_overdue(self):
        return self.status == 'Planned' and self.date < timezone.localdate()

    @property
    def display_status(self):
        return 'Overdue' if self.is_overdue else self.status


class PMSparePart(models.Model):
    """A spare part consumed during one PM task."""
    day       = models.ForeignKey(PMPlanDay, on_delete=models.CASCADE, related_name='spare_parts')
    part_name = models.CharField(max_length=200)
    part_code = models.CharField(max_length=60, blank=True)
    quantity  = models.DecimalField(max_digits=8, decimal_places=2, default=1)
    unit      = models.CharField(max_length=20, default='pcs')
    remarks   = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ['id']

    def __str__(self):
        return f"{self.part_name} x{self.quantity}"


# ═══════════════════════════════════════════════════════════════════════════
#  KPI MODULE  (department performance — mirrors the monthly KPI workbook)
#  Aligned with: SMRP / CMRP metric practice, ISO 9001:2015 6.2, 9.1.1, 9.1.3,
#  ISO 14001:2015 9.1, ISO 55001:2014 6.2 / 9.1.
# ═══════════════════════════════════════════════════════════════════════════
class KPIMonth(models.Model):
    """Raw monthly inputs for the department.  Every KPI is calculated from
    these numbers, so the sheet can never disagree with itself."""
    STATUS_CHOICES = [('Draft', 'Draft'), ('Approved', 'Approved')]

    year  = models.PositiveSmallIntegerField()
    month = models.PositiveSmallIntegerField()

    available_hours  = models.DecimalField(max_digits=10, decimal_places=2, default=0,
                         help_text='Scheduled machine hours (machines x planned hours)')
    operation_hours  = models.DecimalField(max_digits=10, decimal_places=2, default=0,
                         help_text='Hours the machines actually ran')
    mech_bd_hours    = models.DecimalField(max_digits=9, decimal_places=2, default=0,
                         verbose_name='Mechanical stop hours')
    elec_bd_hours    = models.DecimalField(max_digits=9, decimal_places=2, default=0,
                         verbose_name='Electrical stop hours')
    mech_failures    = models.PositiveIntegerField(default=0)
    elec_failures    = models.PositiveIntegerField(default=0)
    other_failures   = models.PositiveIntegerField(default=0,
                         help_text='Failures not split into mechanical / electrical (e.g. imported history)')

    spare_parts_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    consumable_cost  = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    production_tons  = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    pm_planned = models.PositiveIntegerField(default=0)
    pm_actual  = models.PositiveIntegerField(default=0)

    notes   = models.TextField(blank=True)
    status  = models.CharField(max_length=10, choices=STATUS_CHOICES, default='Draft')
    entered_by  = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name='kpi_entries')
    approved_by = models.CharField(max_length=150, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    created_at  = models.DateTimeField(auto_now_add=True)
    updated_at  = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-year', '-month']
        unique_together = [('year', 'month')]

    MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July',
              'August', 'September', 'October', 'November', 'December']

    @property
    def month_name(self):
        return self.MONTHS[self.month - 1]

    @property
    def is_locked(self):
        return self.status == 'Approved'

    @property
    def total_failures(self):
        return self.mech_failures + self.elec_failures + self.other_failures

    def __str__(self):
        return f"KPI {self.month_name} {self.year}"


class KPIMachineMonth(models.Model):
    """Per-machine monthly figures (the 'KPI by machine' sheet)."""
    kpi_month = models.ForeignKey(KPIMonth, on_delete=models.CASCADE, related_name='machines')
    division  = models.CharField(max_length=60, blank=True)
    machine_code = models.CharField(max_length=40)
    machine_name = models.CharField(max_length=150, blank=True)
    asset = models.ForeignKey(Asset, on_delete=models.SET_NULL, null=True, blank=True,
                              related_name='kpi_months')
    available_hours = models.DecimalField(max_digits=9, decimal_places=2, default=0)
    operation_hours = models.DecimalField(max_digits=9, decimal_places=2, default=0)
    elec_hours   = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    mech_hours   = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    elec_failures = models.PositiveIntegerField(default=0)
    mech_failures = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['division', 'machine_code']
        unique_together = [('kpi_month', 'machine_code')]

    @property
    def stop_hours(self):
        return self.elec_hours + self.mech_hours

    @property
    def failures(self):
        return self.elec_failures + self.mech_failures

    def __str__(self):
        return f"{self.machine_code} {self.kpi_month}"


class KPIObjective(models.Model):
    """One measured KPI line (the 'Objective' sheet): target, weight, direction.
    `metric` selects the formula in kpi_service.METRICS."""
    DIRECTION_CHOICES = [('lower', 'Lower is better'), ('higher', 'Higher is better')]

    objective_no = models.PositiveSmallIntegerField(default=1)
    objective    = models.CharField(max_length=250, help_text='WHAT we are trying to achieve (ISO 9001 6.2.1)')
    name         = models.CharField(max_length=200, help_text='Measure / KPI name')
    metric       = models.CharField(max_length=40)
    unit         = models.CharField(max_length=20, blank=True)
    direction    = models.CharField(max_length=8, choices=DIRECTION_CHOICES, default='lower')
    weight       = models.DecimalField(max_digits=5, decimal_places=2, default=0,
                                       help_text='Percent of the total (all active KPIs should add to 100)')
    owner        = models.CharField(max_length=100, blank=True, default='Engineering Manager')
    frequency    = models.CharField(max_length=20, default='Monthly')
    standard_ref = models.CharField(max_length=120, blank=True,
                                    help_text='Reference e.g. SMRP 5.4.1 / ISO 55001 9.1')
    sort_order   = models.PositiveSmallIntegerField(default=0)
    is_active    = models.BooleanField(default=True)

    class Meta:
        ordering = ['sort_order', 'id']

    def __str__(self):
        return self.name


class KPITarget(models.Model):
    objective = models.ForeignKey(KPIObjective, on_delete=models.CASCADE, related_name='targets')
    year   = models.PositiveSmallIntegerField()
    target = models.DecimalField(max_digits=12, decimal_places=3)

    class Meta:
        unique_together = [('objective', 'year')]


class KPIAction(models.Model):
    """Improvement action raised when a KPI is missed (ISO 9001 9.1.3 / 10.3)."""
    STATUS_CHOICES = [('Open', 'Open'), ('In Progress', 'In Progress'), ('Done', 'Done')]
    objective   = models.ForeignKey(KPIObjective, on_delete=models.CASCADE, related_name='actions')
    year        = models.PositiveSmallIntegerField()
    month       = models.PositiveSmallIntegerField()
    description = models.TextField(verbose_name='Action / root cause')
    owner       = models.CharField(max_length=100, blank=True)
    due_date    = models.DateField(null=True, blank=True)
    status      = models.CharField(max_length=12, choices=STATUS_CHOICES, default='Open')
    created_by  = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at  = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


class PushSubscription(models.Model):
    """A phone / browser that agreed to receive push notifications for a user."""
    user       = models.ForeignKey(User, on_delete=models.CASCADE, related_name='push_subscriptions')
    endpoint   = models.TextField(unique=True)
    p256dh     = models.CharField(max_length=200)
    auth       = models.CharField(max_length=100)
    user_agent = models.CharField(max_length=250, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.user.username} push #{self.pk}"


# ═══════════════════════════════════════════════════════════════════════════
#  INVENTORY — spare parts & consumables (mechanical / electrical stores)
#  Stock is kept in FIFO cost layers (StockBatch); every change is a StockMovement.
# ═══════════════════════════════════════════════════════════════════════════

class StockItem(models.Model):
    CATEGORY_CHOICES = [('Mechanical', 'Mechanical store'), ('Electrical', 'Electrical store')]

    code         = models.CharField(max_length=60, unique=True, help_text='Store code / part number used on the shelf')
    name         = models.CharField(max_length=250)
    name_ar      = models.CharField(max_length=250, blank=True)
    category     = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default='Mechanical', db_index=True)
    group        = models.CharField(max_length=80, blank=True, help_text='e.g. Bearings, Belts, Contactors, Oils')
    unit         = models.CharField(max_length=20, default='pcs')
    manufacturer = models.CharField(max_length=120, blank=True)
    part_number  = models.CharField(max_length=100, blank=True, help_text="Manufacturer's part number")
    supplier     = models.CharField(max_length=150, blank=True)
    location     = models.CharField(max_length=80, blank=True, help_text='Shelf / rack / bin')
    min_stock    = models.DecimalField(max_digits=12, decimal_places=2, default=0, help_text='Alert when stock falls to this level')
    reorder_qty  = models.DecimalField(max_digits=12, decimal_places=2, default=0, help_text='Quantity to order when restocking')
    is_critical  = models.BooleanField(default=False, help_text='Machine stops without it - keep a safety stock')
    is_active    = models.BooleanField(default=True)
    notes        = models.TextField(blank=True)
    on_hand      = models.DecimalField(max_digits=14, decimal_places=2, default=0, editable=False, db_index=True)
    created_at   = models.DateTimeField(auto_now_add=True)
    updated_at   = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['category', 'code']

    def __str__(self):
        return f'{self.code} - {self.name}'

    @property
    def is_low(self):
        return self.min_stock > 0 and self.on_hand <= self.min_stock

    @property
    def is_out(self):
        return self.on_hand <= 0

    @property
    def status(self):
        if self.on_hand <= 0:
            return 'out'
        return 'low' if self.is_low else 'ok'


class StockBatch(models.Model):
    """One purchase / receipt = one FIFO layer with its own unit cost."""
    item        = models.ForeignKey(StockItem, on_delete=models.CASCADE, related_name='batches')
    received_at = models.DateField(default=timezone.localdate)
    qty_in      = models.DecimalField(max_digits=14, decimal_places=2)
    qty_left    = models.DecimalField(max_digits=14, decimal_places=2)
    unit_cost   = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    reference   = models.CharField(max_length=100, blank=True, help_text='Invoice / PO / delivery note')
    supplier    = models.CharField(max_length=150, blank=True)
    created_by  = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at  = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['received_at', 'id']          # oldest first = FIFO order


class StockMovement(models.Model):
    KIND_CHOICES = [
        ('Opening', 'Opening balance'), ('Receipt', 'Receipt'), ('Issue', 'Issue'),
        ('Return', 'Return to store'), ('Adjust+', 'Count adjustment (+)'), ('Adjust-', 'Count adjustment (-)'),
    ]
    item          = models.ForeignKey(StockItem, on_delete=models.CASCADE, related_name='movements')
    kind          = models.CharField(max_length=10, choices=KIND_CHOICES)
    qty           = models.DecimalField(max_digits=14, decimal_places=2, help_text='Always positive; the kind gives the direction')
    total_cost    = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    balance_after = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    date          = models.DateTimeField(default=timezone.now, db_index=True)
    work_order    = models.ForeignKey('WorkOrder', on_delete=models.SET_NULL, null=True, blank=True, related_name='stock_movements')
    asset         = models.ForeignKey('Asset', on_delete=models.SET_NULL, null=True, blank=True, related_name='stock_movements')
    reference     = models.CharField(max_length=100, blank=True)
    note          = models.CharField(max_length=300, blank=True)
    created_by    = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at    = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date', '-id']

    @property
    def direction(self):
        return -1 if self.kind in ('Issue', 'Adjust-') else 1

    @property
    def signed_qty(self):
        return self.qty * self.direction

    @property
    def unit_cost(self):
        return (self.total_cost / self.qty) if self.qty else 0


class PurchaseRequest(models.Model):
    STATUS_CHOICES = [
        ('Draft', 'Draft'), ('Submitted', 'Submitted for approval'), ('Approved', 'Approved'),
        ('Rejected', 'Rejected'), ('Ordered', 'Ordered'), ('Partial', 'Partially received'),
        ('Received', 'Received'), ('Cancelled', 'Cancelled'),
    ]
    PRIORITY_CHOICES = [('Normal', 'Normal'), ('Urgent', 'Urgent'), ('Critical', 'Critical - machine waiting')]

    number        = models.CharField(max_length=20, unique=True, editable=False)
    status        = models.CharField(max_length=12, choices=STATUS_CHOICES, default='Draft', db_index=True)
    priority      = models.CharField(max_length=10, choices=PRIORITY_CHOICES, default='Normal')
    reason        = models.TextField(blank=True)
    needed_by     = models.DateField(null=True, blank=True)
    requested_by  = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='purchase_requests')
    created_at    = models.DateTimeField(auto_now_add=True)
    submitted_at  = models.DateTimeField(null=True, blank=True)
    decided_by    = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    decided_at    = models.DateTimeField(null=True, blank=True)
    decision_note = models.CharField(max_length=300, blank=True)
    order_ref     = models.CharField(max_length=100, blank=True, help_text='Purchase order number')

    class Meta:
        ordering = ['-id']

    def save(self, *args, **kwargs):
        if not self.number:
            last = PurchaseRequest.objects.order_by('-id').first()
            self.number = f'PR-{(last.pk + 1 if last else 1):05d}'
        super().save(*args, **kwargs)

    def __str__(self):
        return self.number

    @property
    def estimated_total(self):
        return sum((l.qty * l.est_unit_cost for l in self.lines.all()), 0)


class PurchaseRequestLine(models.Model):
    request       = models.ForeignKey(PurchaseRequest, on_delete=models.CASCADE, related_name='lines')
    item          = models.ForeignKey(StockItem, on_delete=models.PROTECT, related_name='request_lines')
    qty           = models.DecimalField(max_digits=12, decimal_places=2)
    est_unit_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    qty_received  = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    note          = models.CharField(max_length=200, blank=True)

    @property
    def total(self):
        return self.qty * self.est_unit_cost

    @property
    def qty_open(self):
        return max(self.qty - self.qty_received, 0)


# ───────────────────────── Running costs (energy, water, compressed air, gas) ─────────────────────────
class UtilityPrice(models.Model):
    """Unit prices for one month.  A month without its own row uses the latest earlier month."""
    month         = models.DateField(unique=True, help_text='First day of the month')
    elec_per_kwh  = models.DecimalField(max_digits=10, decimal_places=4, default=0)
    water_per_m3  = models.DecimalField(max_digits=10, decimal_places=4, default=0)
    gas_per_m3    = models.DecimalField(max_digits=10, decimal_places=4, default=0)
    note          = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ['-month']

    def __str__(self):
        return f'Prices {self.month:%Y-%m}'


class CostProfile(models.Model):
    """What the cost module needs to know about one machine."""
    asset       = models.OneToOneField(Asset, on_delete=models.CASCADE, related_name='cost_profile')
    rated_kw    = models.DecimalField(max_digits=9, decimal_places=2, default=0, help_text='Nameplate power in kW')
    load_factor = models.DecimalField(max_digits=4, decimal_places=2, default=0.70,
                                      help_text='Average load while running, 0.10 - 1.00 (used when there is no meter)')
    air_share   = models.DecimalField(max_digits=7, decimal_places=2, default=0,
                                      help_text='Share of compressed air used (percent or any relative number; 0 = none)')
    gas_group   = models.CharField(max_length=60, blank=True, help_text='Gas meter / furnace this machine is served by')
    output_unit = models.CharField(max_length=20, blank=True, help_text='Production unit: tons, m, pcs ...')
    is_active   = models.BooleanField(default=True)

    class Meta:
        ordering = ['asset__location', 'asset__name']

    def __str__(self):
        return f'Cost profile {self.asset}'


class ConsumptionEntry(models.Model):
    """Monthly figures typed in for one machine.  A blank value means 'not measured' (the system estimates or allocates)."""
    asset          = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name='consumption')
    month          = models.DateField(help_text='First day of the month')
    kwh_meter      = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    water_m3       = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    gas_m3         = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    run_hours      = models.DecimalField(max_digits=9, decimal_places=2, null=True, blank=True,
                                         help_text='Overrides the operating hours of the KPI module')
    production_qty = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)

    class Meta:
        unique_together = [('asset', 'month')]
        ordering = ['-month']


class PoolEntry(models.Model):
    """Shared totals that are split between machines: compressor kWh, a gas meter, the plant electricity bill."""
    KIND_CHOICES = [('air_kwh', 'Compressors electricity (kWh)'), ('gas', 'Gas meter (m3)'),
                    ('elec_bill', 'Plant electricity bill (kWh)')]
    month = models.DateField()
    kind  = models.CharField(max_length=12, choices=KIND_CHOICES)
    group = models.CharField(max_length=60, blank=True, help_text='Gas meter name; empty for the others')
    total = models.DecimalField(max_digits=16, decimal_places=2, default=0)

    class Meta:
        unique_together = [('month', 'kind', 'group')]
