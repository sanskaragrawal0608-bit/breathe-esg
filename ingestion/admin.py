from django.contrib import admin
from .models import Tenant, TenantMembership, IngestionBatch, EmissionRecord, AuditEvent, UnitConversion

@admin.register(Tenant)
class TenantAdmin(admin.ModelAdmin):
    list_display = ['name', 'slug', 'is_active', 'created_at']

@admin.register(TenantMembership)
class TenantMembershipAdmin(admin.ModelAdmin):
    list_display = ['user', 'tenant', 'role', 'joined_at']

@admin.register(IngestionBatch)
class BatchAdmin(admin.ModelAdmin):
    list_display = ['id', 'tenant', 'source_type', 'status', 'row_count', 'ingested_at']
    list_filter = ['source_type', 'status', 'tenant']

@admin.register(EmissionRecord)
class RecordAdmin(admin.ModelAdmin):
    list_display = ['id', 'tenant', 'scope', 'source_type', 'kg_co2e', 'review_status', 'is_anomalous']
    list_filter = ['scope', 'source_type', 'review_status', 'is_anomalous', 'tenant']
    search_fields = ['source_row_id', 'raw_description']

@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    list_display = ['action', 'actor', 'tenant', 'timestamp']
    list_filter = ['action', 'tenant']

@admin.register(UnitConversion)
class UnitConversionAdmin(admin.ModelAdmin):
    list_display = ['from_unit', 'to_unit', 'factor']
