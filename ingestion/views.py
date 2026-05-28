"""
API Views for Breathe ESG
=========================
All views enforce tenant isolation — analysts only see their own tenant's data.
"""

import json
import logging
from datetime import datetime

from django.contrib.auth import authenticate, login, logout
from django.utils import timezone
from rest_framework import status, generics
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Tenant, TenantMembership, IngestionBatch, EmissionRecord, AuditEvent
from .serializers import (
    IngestionBatchSerializer, EmissionRecordSerializer,
    AuditEventSerializer, TenantSerializer, UserSerializer
)
from .parsers.sap_parser import parse_sap_file
from .parsers.utility_parser import parse_utility_file
from .parsers.travel_parser import parse_travel_json

logger = logging.getLogger(__name__)


def get_tenant(request):
    """Get the tenant for the current user. Raises if not found."""
    try:
        return request.user.membership.tenant
    except TenantMembership.DoesNotExist:
        return None


def log_audit(tenant, actor, action, record=None, batch=None,
              field_name='', prev='', new='', note=''):
    AuditEvent.objects.create(
        tenant=tenant, actor=actor, action=action,
        record=record, batch=batch,
        field_name=field_name, previous_value=str(prev),
        new_value=str(new), note=note,
    )


# ─── Auth ────────────────────────────────────────────────────────────────────

@api_view(['POST'])
@permission_classes([AllowAny])
def login_view(request):
    username = request.data.get('username')
    password = request.data.get('password')
    user = authenticate(request, username=username, password=password)
    if user:
        login(request, user)
        from rest_framework.authtoken.models import Token
        token, _ = Token.objects.get_or_create(user=user)
        tenant = get_tenant(request)
        return Response({
            'token': token.key,
            'user': UserSerializer(user).data,
            'tenant': TenantSerializer(tenant).data if tenant else None,
        })
    return Response({'error': 'Invalid credentials'}, status=status.HTTP_401_UNAUTHORIZED)


@api_view(['POST'])
def logout_view(request):
    logout(request)
    return Response({'message': 'Logged out'})


@api_view(['GET'])
def me_view(request):
    tenant = get_tenant(request)
    return Response({
        'user': UserSerializer(request.user).data,
        'tenant': TenantSerializer(tenant).data if tenant else None,
        'role': request.user.membership.role if hasattr(request.user, 'membership') else None,
    })


# ─── Dashboard Summary ────────────────────────────────────────────────────────

@api_view(['GET'])
def dashboard_summary(request):
    tenant = get_tenant(request)
    if not tenant:
        return Response({'error': 'No tenant'}, status=400)

    records = EmissionRecord.objects.filter(tenant=tenant)
    batches = IngestionBatch.objects.filter(tenant=tenant)

    scope_totals = {}
    for scope in ['1', '2', '3']:
        total = sum(r.kg_co2e or 0 for r in records.filter(scope=scope, review_status=EmissionRecord.STATUS_APPROVED))
        scope_totals[f'scope_{scope}_kg_co2e'] = round(total, 2)

    return Response({
        'total_records': records.count(),
        'pending': records.filter(review_status=EmissionRecord.STATUS_PENDING).count(),
        'flagged': records.filter(review_status=EmissionRecord.STATUS_FLAGGED).count(),
        'approved': records.filter(review_status=EmissionRecord.STATUS_APPROVED).count(),
        'locked': records.filter(review_status=EmissionRecord.STATUS_LOCKED).count(),
        'total_batches': batches.count(),
        'total_kg_co2e_approved': round(
            sum(r.kg_co2e or 0 for r in records.filter(review_status__in=[
                EmissionRecord.STATUS_APPROVED, EmissionRecord.STATUS_LOCKED])), 2),
        **scope_totals,
        'by_source': {
            'SAP': records.filter(source_type='SAP').count(),
            'UTILITY': records.filter(source_type='UTILITY').count(),
            'TRAVEL': records.filter(source_type='TRAVEL').count(),
        },
    })


# ─── Ingestion ────────────────────────────────────────────────────────────────

@api_view(['POST'])
def ingest_file(request):
    """
    Accepts a file upload + source_type parameter.
    Parses, normalizes, creates EmissionRecords, logs an AuditEvent.
    """
    tenant = get_tenant(request)
    if not tenant:
        return Response({'error': 'No tenant associated with your account'}, status=400)

    source_type = request.data.get('source_type', '').upper()
    if source_type not in ('SAP', 'UTILITY', 'TRAVEL'):
        return Response({'error': 'source_type must be SAP, UTILITY, or TRAVEL'}, status=400)

    uploaded_file = request.FILES.get('file')
    if not uploaded_file:
        return Response({'error': 'No file provided'}, status=400)

    # Read file content
    try:
        raw_bytes = uploaded_file.read()
        try:
            content = raw_bytes.decode('utf-8')
        except UnicodeDecodeError:
            content = raw_bytes.decode('latin-1')
    except Exception as e:
        return Response({'error': f'Could not read file: {e}'}, status=400)

    # Create batch
    batch = IngestionBatch.objects.create(
        tenant=tenant,
        source_type=source_type,
        status=IngestionBatch.STATUS_PROCESSING,
        original_filename=uploaded_file.name,
        ingested_by=request.user,
        reporting_year=request.data.get('reporting_year'),
    )

    # Parse
    try:
        if source_type == 'SAP':
            result = parse_sap_file(content, uploaded_file.name)
        elif source_type == 'UTILITY':
            result = parse_utility_file(content, uploaded_file.name)
        else:
            result = parse_travel_json(content, uploaded_file.name)
    except Exception as e:
        batch.status = IngestionBatch.STATUS_FAILED
        batch.processing_log = f"Parser crashed: {str(e)}"
        batch.save()
        logger.exception("Parser crash for batch %s", batch.id)
        return Response({'error': f'Parser error: {str(e)}'}, status=500)

    errors = result.get('errors', [])
    warnings = result.get('warnings', [])
    parsed_records = result.get('records', [])

    # Persist records
    created_records = []
    for r in parsed_records:
        rec = EmissionRecord.objects.create(
            tenant=tenant,
            batch=batch,
            source_type=source_type,
            **r,
        )
        # Auto-flag anomalous records
        if rec.is_anomalous:
            rec.review_status = EmissionRecord.STATUS_FLAGGED
            rec.save()
        created_records.append(rec)

    # Update batch
    batch.status = IngestionBatch.STATUS_READY if not errors else IngestionBatch.STATUS_READY
    if len(parsed_records) == 0 and errors:
        batch.status = IngestionBatch.STATUS_FAILED
    batch.row_count = len(created_records)
    batch.error_count = len(errors)
    batch.warning_count = len(warnings)
    batch.processing_log = json.dumps({
        'errors': errors[:50],
        'warnings': warnings[:50],
        'stats': result.get('stats', {}),
    }, indent=2)
    batch.save()

    # Audit event
    log_audit(
        tenant=tenant, actor=request.user,
        action=AuditEvent.ACTION_BATCH_INGESTED,
        batch=batch,
        note=f"Ingested {len(created_records)} records from {uploaded_file.name}",
    )

    return Response({
        'batch_id': str(batch.id),
        'status': batch.status,
        'rows_created': len(created_records),
        'errors': errors[:10],
        'warnings': warnings[:10],
        'stats': result.get('stats', {}),
    }, status=201)


# ─── Batches ─────────────────────────────────────────────────────────────────

class BatchListView(generics.ListAPIView):
    serializer_class = IngestionBatchSerializer

    def get_queryset(self):
        tenant = get_tenant(self.request)
        qs = IngestionBatch.objects.filter(tenant=tenant)
        source = self.request.query_params.get('source_type')
        if source:
            qs = qs.filter(source_type=source)
        return qs


class BatchDetailView(generics.RetrieveAPIView):
    serializer_class = IngestionBatchSerializer

    def get_queryset(self):
        return IngestionBatch.objects.filter(tenant=get_tenant(self.request))


# ─── Records ─────────────────────────────────────────────────────────────────

class RecordListView(generics.ListAPIView):
    serializer_class = EmissionRecordSerializer

    def get_queryset(self):
        tenant = get_tenant(self.request)
        qs = EmissionRecord.objects.filter(tenant=tenant).select_related('batch', 'reviewed_by')
        q = self.request.query_params
        if q.get('batch'):
            qs = qs.filter(batch_id=q['batch'])
        if q.get('status'):
            qs = qs.filter(review_status=q['status'])
        if q.get('scope'):
            qs = qs.filter(scope=q['scope'])
        if q.get('source_type'):
            qs = qs.filter(source_type=q['source_type'])
        if q.get('anomalous') == 'true':
            qs = qs.filter(is_anomalous=True)
        return qs


class RecordDetailView(generics.RetrieveUpdateAPIView):
    serializer_class = EmissionRecordSerializer

    def get_queryset(self):
        return EmissionRecord.objects.filter(tenant=get_tenant(self.request))

    def perform_update(self, serializer):
        record = self.get_object()
        old_status = record.review_status
        instance = serializer.save(edited_by=self.request.user)

        # Log any status change
        if old_status != instance.review_status:
            log_audit(
                tenant=get_tenant(self.request),
                actor=self.request.user,
                action=AuditEvent.ACTION_STATUS_CHANGE,
                record=instance,
                field_name='review_status',
                prev=old_status,
                new=instance.review_status,
            )


# ─── Review Actions ───────────────────────────────────────────────────────────

@api_view(['POST'])
def approve_record(request, pk):
    tenant = get_tenant(request)
    try:
        record = EmissionRecord.objects.get(pk=pk, tenant=tenant)
    except EmissionRecord.DoesNotExist:
        return Response({'error': 'Not found'}, status=404)

    if record.review_status == EmissionRecord.STATUS_LOCKED:
        return Response({'error': 'Record is locked — cannot change status'}, status=400)

    old_status = record.review_status
    record.review_status = EmissionRecord.STATUS_APPROVED
    record.reviewed_by = request.user
    record.reviewed_at = timezone.now()
    record.review_note = request.data.get('note', '')
    record.save()

    log_audit(tenant=tenant, actor=request.user, action=AuditEvent.ACTION_STATUS_CHANGE,
              record=record, field_name='review_status', prev=old_status,
              new=EmissionRecord.STATUS_APPROVED, note=record.review_note)

    return Response(EmissionRecordSerializer(record).data)


@api_view(['POST'])
def flag_record(request, pk):
    tenant = get_tenant(request)
    try:
        record = EmissionRecord.objects.get(pk=pk, tenant=tenant)
    except EmissionRecord.DoesNotExist:
        return Response({'error': 'Not found'}, status=404)

    if record.review_status == EmissionRecord.STATUS_LOCKED:
        return Response({'error': 'Record is locked'}, status=400)

    old_status = record.review_status
    note = request.data.get('note', '')
    if not note:
        return Response({'error': 'A reason is required when flagging a record'}, status=400)

    record.review_status = EmissionRecord.STATUS_FLAGGED
    record.reviewed_by = request.user
    record.reviewed_at = timezone.now()
    record.review_note = note
    record.anomaly_reason = (record.anomaly_reason + '; ' + note).strip('; ')
    record.save()

    log_audit(tenant=tenant, actor=request.user, action=AuditEvent.ACTION_STATUS_CHANGE,
              record=record, field_name='review_status', prev=old_status,
              new=EmissionRecord.STATUS_FLAGGED, note=note)

    return Response(EmissionRecordSerializer(record).data)


@api_view(['POST'])
def lock_batch(request, batch_id):
    """Lock all approved records in a batch for audit. Irreversible."""
    tenant = get_tenant(request)
    try:
        batch = IngestionBatch.objects.get(pk=batch_id, tenant=tenant)
    except IngestionBatch.DoesNotExist:
        return Response({'error': 'Batch not found'}, status=404)

    pending = batch.records.filter(review_status=EmissionRecord.STATUS_PENDING).count()
    if pending > 0:
        return Response(
            {'error': f'Cannot lock: {pending} records still pending review. Approve or flag all records first.'},
            status=400
        )

    approved = batch.records.filter(review_status=EmissionRecord.STATUS_APPROVED)
    count = approved.count()
    approved.update(review_status=EmissionRecord.STATUS_LOCKED)

    log_audit(tenant=tenant, actor=request.user, action=AuditEvent.ACTION_LOCKED,
              batch=batch, note=f"Locked {count} records for audit")

    return Response({'locked_count': count, 'batch_id': str(batch_id)})


@api_view(['POST'])
def bulk_approve(request):
    """Approve multiple records at once."""
    tenant = get_tenant(request)
    record_ids = request.data.get('record_ids', [])
    note = request.data.get('note', 'Bulk approved')

    updated = 0
    for rid in record_ids:
        try:
            record = EmissionRecord.objects.get(pk=rid, tenant=tenant)
            if record.review_status not in (EmissionRecord.STATUS_LOCKED,):
                old = record.review_status
                record.review_status = EmissionRecord.STATUS_APPROVED
                record.reviewed_by = request.user
                record.reviewed_at = timezone.now()
                record.review_note = note
                record.save()
                log_audit(tenant=tenant, actor=request.user, action=AuditEvent.ACTION_STATUS_CHANGE,
                          record=record, field_name='review_status', prev=old,
                          new=EmissionRecord.STATUS_APPROVED, note=note)
                updated += 1
        except EmissionRecord.DoesNotExist:
            pass

    return Response({'approved_count': updated})


# ─── Audit Trail ─────────────────────────────────────────────────────────────

class AuditTrailView(generics.ListAPIView):
    serializer_class = AuditEventSerializer

    def get_queryset(self):
        tenant = get_tenant(self.request)
        qs = AuditEvent.objects.filter(tenant=tenant)
        if self.request.query_params.get('record'):
            qs = qs.filter(record_id=self.request.query_params['record'])
        if self.request.query_params.get('batch'):
            qs = qs.filter(batch_id=self.request.query_params['batch'])
        return qs
