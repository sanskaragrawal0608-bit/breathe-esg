"""
Breathe ESG — Data Models
=========================
Design decisions documented in MODEL.md. Key principles:
- Every table is tenant-scoped. Analysts only ever see their own tenant's data.
- Raw values are always preserved. Normalized values are computed at ingestion time.
- Every state transition is logged in AuditEvent — immutable append-only trail.
- EmissionRecord is the canonical unit. One row = one activity that produced emissions.
"""

from django.db import models
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
import uuid


class Tenant(models.Model):
    """
    A client company. All other records belong to a tenant.
    Analysts are assigned to exactly one tenant via TenantMembership.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    slug = models.SlugField(unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.name

    class Meta:
        ordering = ['name']


class TenantMembership(models.Model):
    """Links a Django user to a tenant with a role."""
    ROLE_ANALYST = 'ANALYST'
    ROLE_ADMIN = 'ADMIN'
    ROLE_CHOICES = [(ROLE_ANALYST, 'Analyst'), (ROLE_ADMIN, 'Admin')]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='membership')
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='members')
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default=ROLE_ANALYST)
    joined_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.user.username} @ {self.tenant.name} ({self.role})"


class UnitConversion(models.Model):
    """
    Lookup table for unit normalization.
    All activity quantities are normalized to a canonical SI unit before emission factor is applied.
    E.g. gallons → litres, MMBtu → kWh, miles → km.
    """
    from_unit = models.CharField(max_length=50)
    to_unit = models.CharField(max_length=50)
    factor = models.FloatField(help_text="Multiply from_unit by this to get to_unit")
    notes = models.TextField(blank=True)

    def __str__(self):
        return f"1 {self.from_unit} = {self.factor} {self.to_unit}"

    class Meta:
        unique_together = ('from_unit', 'to_unit')


class IngestionBatch(models.Model):
    """
    One upload / ingestion run. Groups all records that came in together.
    An analyst reviews at batch level first, then row by row.
    """
    SOURCE_SAP = 'SAP'
    SOURCE_UTILITY = 'UTILITY'
    SOURCE_TRAVEL = 'TRAVEL'
    SOURCE_CHOICES = [
        (SOURCE_SAP, 'SAP Export (Fuel & Procurement)'),
        (SOURCE_UTILITY, 'Utility Portal CSV (Electricity)'),
        (SOURCE_TRAVEL, 'Corporate Travel Platform (Flights/Hotels/Ground)'),
    ]

    STATUS_PROCESSING = 'PROCESSING'
    STATUS_READY = 'READY'
    STATUS_FAILED = 'FAILED'
    STATUS_CHOICES = [
        (STATUS_PROCESSING, 'Processing'),
        (STATUS_READY, 'Ready for Review'),
        (STATUS_FAILED, 'Failed'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='batches')
    source_type = models.CharField(max_length=20, choices=SOURCE_CHOICES)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PROCESSING)
    original_filename = models.CharField(max_length=500, blank=True)
    ingested_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='batches_created')
    ingested_at = models.DateTimeField(auto_now_add=True)
    row_count = models.IntegerField(default=0)
    error_count = models.IntegerField(default=0)
    warning_count = models.IntegerField(default=0)
    processing_log = models.TextField(blank=True, help_text="Raw parser output / errors")
    reporting_year = models.IntegerField(null=True, blank=True)

    def __str__(self):
        return f"{self.source_type} batch {self.id} ({self.tenant.name}) — {self.ingested_at.date()}"

    @property
    def pending_count(self):
        return self.records.filter(review_status=EmissionRecord.STATUS_PENDING).count()

    @property
    def approved_count(self):
        return self.records.filter(review_status=EmissionRecord.STATUS_APPROVED).count()

    @property
    def flagged_count(self):
        return self.records.filter(review_status=EmissionRecord.STATUS_FLAGGED).count()

    class Meta:
        ordering = ['-ingested_at']


class EmissionRecord(models.Model):
    """
    The canonical unit of data. One row = one emission-producing activity.

    Design notes:
    - raw_* fields are NEVER modified after ingestion — they are the source of truth
    - normalized_* fields are computed during ingestion
    - kg_co2e is the final emission figure used in reporting
    - review_status gates whether this record is visible to auditors
    - once LOCKED, no field may be edited (enforced in serializer + save())
    """

    # --- Scope classification ---
    SCOPE_1 = '1'
    SCOPE_2 = '2'
    SCOPE_3 = '3'
    SCOPE_CHOICES = [('1', 'Scope 1 — Direct'), ('2', 'Scope 2 — Purchased Energy'), ('3', 'Scope 3 — Value Chain')]

    # Scope 3 categories (GHG Protocol)
    CAT_BUSINESS_TRAVEL = 'S3-C6'
    CAT_FUEL_ENERGY = 'S3-C3'
    CATEGORY_CHOICES = [
        ('S1-STATIONARY', 'S1: Stationary combustion'),
        ('S1-MOBILE', 'S1: Mobile combustion'),
        ('S2-PURCHASED', 'S2: Purchased electricity'),
        ('S3-C1', 'S3 Cat 1: Purchased goods & services'),
        ('S3-C3', 'S3 Cat 3: Fuel & energy related'),
        ('S3-C6', 'S3 Cat 6: Business travel'),
    ]

    # --- Review lifecycle ---
    STATUS_PENDING = 'PENDING'
    STATUS_FLAGGED = 'FLAGGED'
    STATUS_APPROVED = 'APPROVED'
    STATUS_LOCKED = 'LOCKED'
    STATUS_CHOICES = [
        (STATUS_PENDING, 'Pending Review'),
        (STATUS_FLAGGED, 'Flagged — needs attention'),
        (STATUS_APPROVED, 'Approved'),
        (STATUS_LOCKED, 'Locked for Audit'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='records')
    batch = models.ForeignKey(IngestionBatch, on_delete=models.CASCADE, related_name='records')

    # --- Scope & category ---
    scope = models.CharField(max_length=1, choices=SCOPE_CHOICES)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES)

    # --- Source traceability ---
    source_type = models.CharField(max_length=20, choices=IngestionBatch.SOURCE_CHOICES)
    source_row_id = models.CharField(max_length=255, blank=True,
        help_text="Original row identifier in the upstream system (PO number, meter ID, trip ID, etc.)")

    # --- Raw values — immutable after ingestion ---
    raw_quantity = models.FloatField(null=True, blank=True)
    raw_unit = models.CharField(max_length=50, blank=True)
    raw_date_start = models.DateField(null=True, blank=True)
    raw_date_end = models.DateField(null=True, blank=True)
    raw_description = models.TextField(blank=True)
    raw_supplier = models.CharField(max_length=255, blank=True)
    raw_location = models.CharField(max_length=255, blank=True)
    raw_metadata = models.JSONField(default=dict, blank=True,
        help_text="Full original row as parsed — preserves fields not mapped to columns")

    # --- Normalized values ---
    normalized_quantity = models.FloatField(null=True, blank=True,
        help_text="Quantity in canonical unit (litres for fuel, kWh for electricity, km for travel)")
    normalized_unit = models.CharField(max_length=50, blank=True)
    emission_factor = models.FloatField(null=True, blank=True,
        help_text="kg CO2e per normalized unit, from IPCC AR6")
    emission_factor_source = models.CharField(max_length=255, blank=True,
        help_text="Citation for the emission factor used")
    kg_co2e = models.FloatField(null=True, blank=True,
        help_text="Final emission figure: normalized_quantity × emission_factor")

    # --- Anomaly detection ---
    is_anomalous = models.BooleanField(default=False)
    anomaly_reason = models.TextField(blank=True,
        help_text="Why this row was flagged as suspicious during ingestion")

    # --- Review state ---
    review_status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    reviewed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='reviewed_records')
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.TextField(blank=True)

    # --- Edit tracking ---
    ingested_at = models.DateTimeField(auto_now_add=True)
    last_edited_at = models.DateTimeField(auto_now=True)
    edited_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='edited_records')

    def save(self, *args, **kwargs):
        if self.pk:
            try:
                old = EmissionRecord.objects.get(pk=self.pk)
                if old.review_status == self.STATUS_LOCKED and self.review_status == self.STATUS_LOCKED:
                    raise ValidationError("Cannot edit a LOCKED record. Records locked for audit are immutable.")
            except EmissionRecord.DoesNotExist:
                pass
        super().save(*args, **kwargs)

    def __str__(self):
        return f"[{self.scope}] {self.source_type} — {self.kg_co2e:.2f} kg CO2e" if self.kg_co2e else f"[{self.scope}] {self.source_type} — uncomputed"

    class Meta:
        ordering = ['-ingested_at']
        indexes = [
            models.Index(fields=['tenant', 'review_status']),
            models.Index(fields=['tenant', 'scope']),
            models.Index(fields=['batch']),
        ]


class AuditEvent(models.Model):
    """
    Immutable append-only audit trail. Every status change, edit, or approval is recorded here.
    This table is never updated — only inserted into.
    """
    ACTION_STATUS_CHANGE = 'STATUS_CHANGE'
    ACTION_FIELD_EDIT = 'FIELD_EDIT'
    ACTION_BATCH_INGESTED = 'BATCH_INGESTED'
    ACTION_LOCKED = 'LOCKED'
    ACTION_CHOICES = [
        (ACTION_STATUS_CHANGE, 'Status changed'),
        (ACTION_FIELD_EDIT, 'Field edited'),
        (ACTION_BATCH_INGESTED, 'Batch ingested'),
        (ACTION_LOCKED, 'Locked for audit'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='audit_events')
    record = models.ForeignKey(EmissionRecord, on_delete=models.CASCADE,
        related_name='audit_events', null=True, blank=True)
    batch = models.ForeignKey(IngestionBatch, on_delete=models.CASCADE,
        related_name='audit_events', null=True, blank=True)
    action = models.CharField(max_length=30, choices=ACTION_CHOICES)
    actor = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    timestamp = models.DateTimeField(auto_now_add=True)
    field_name = models.CharField(max_length=100, blank=True)
    previous_value = models.TextField(blank=True)
    new_value = models.TextField(blank=True)
    note = models.TextField(blank=True)

    class Meta:
        ordering = ['-timestamp']

    def __str__(self):
        return f"{self.action} by {self.actor} at {self.timestamp}"
