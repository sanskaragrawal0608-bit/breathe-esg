from rest_framework import serializers
from django.contrib.auth.models import User
from .models import Tenant, TenantMembership, IngestionBatch, EmissionRecord, AuditEvent


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'first_name', 'last_name']


class TenantSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tenant
        fields = ['id', 'name', 'slug', 'created_at', 'is_active']


class IngestionBatchSerializer(serializers.ModelSerializer):
    ingested_by_name = serializers.SerializerMethodField()
    pending_count = serializers.ReadOnlyField()
    approved_count = serializers.ReadOnlyField()
    flagged_count = serializers.ReadOnlyField()
    source_type_display = serializers.CharField(source='get_source_type_display', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)

    def get_ingested_by_name(self, obj):
        if obj.ingested_by:
            return obj.ingested_by.get_full_name() or obj.ingested_by.username
        return None

    class Meta:
        model = IngestionBatch
        fields = [
            'id', 'source_type', 'source_type_display', 'status', 'status_display',
            'original_filename', 'ingested_by', 'ingested_by_name', 'ingested_at',
            'row_count', 'error_count', 'warning_count', 'processing_log',
            'reporting_year', 'pending_count', 'approved_count', 'flagged_count',
        ]
        read_only_fields = ['id', 'ingested_at', 'ingested_by', 'row_count', 'error_count']


class EmissionRecordSerializer(serializers.ModelSerializer):
    scope_display = serializers.CharField(source='get_scope_display', read_only=True)
    category_display = serializers.CharField(source='get_category_display', read_only=True)
    review_status_display = serializers.CharField(source='get_review_status_display', read_only=True)
    reviewed_by_name = serializers.SerializerMethodField()

    def get_reviewed_by_name(self, obj):
        if obj.reviewed_by:
            return obj.reviewed_by.get_full_name() or obj.reviewed_by.username
        return None

    def validate(self, data):
        # Prevent editing locked records
        if self.instance and self.instance.review_status == EmissionRecord.STATUS_LOCKED:
            raise serializers.ValidationError("This record is locked for audit and cannot be edited.")
        return data

    class Meta:
        model = EmissionRecord
        fields = [
            'id', 'batch', 'scope', 'scope_display', 'category', 'category_display',
            'source_type', 'source_row_id',
            'raw_quantity', 'raw_unit', 'raw_date_start', 'raw_date_end',
            'raw_description', 'raw_supplier', 'raw_location', 'raw_metadata',
            'normalized_quantity', 'normalized_unit',
            'emission_factor', 'emission_factor_source', 'kg_co2e',
            'is_anomalous', 'anomaly_reason',
            'review_status', 'review_status_display',
            'reviewed_by', 'reviewed_by_name', 'reviewed_at', 'review_note',
            'ingested_at', 'last_edited_at',
        ]
        read_only_fields = [
            'id', 'batch', 'source_type', 'source_row_id',
            'raw_quantity', 'raw_unit', 'raw_date_start', 'raw_date_end',
            'raw_description', 'raw_supplier', 'raw_location', 'raw_metadata',
            'normalized_quantity', 'normalized_unit', 'emission_factor', 'emission_factor_source',
            'ingested_at', 'reviewed_by', 'reviewed_at',
        ]


class AuditEventSerializer(serializers.ModelSerializer):
    actor_name = serializers.SerializerMethodField()
    action_display = serializers.CharField(source='get_action_display', read_only=True)

    def get_actor_name(self, obj):
        if obj.actor:
            return obj.actor.get_full_name() or obj.actor.username
        return 'System'

    class Meta:
        model = AuditEvent
        fields = [
            'id', 'action', 'action_display', 'actor', 'actor_name',
            'timestamp', 'field_name', 'previous_value', 'new_value', 'note',
        ]
