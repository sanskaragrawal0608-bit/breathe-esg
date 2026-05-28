"""
Management command: python manage.py seed_demo

Creates a demo tenant, analyst user, and loads sample data through the parsers.
Run this after migrations to get a working demo immediately.
"""

from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from ingestion.models import Tenant, TenantMembership, IngestionBatch, EmissionRecord, AuditEvent
from ingestion.parsers.sap_parser import parse_sap_file
from ingestion.parsers.utility_parser import parse_utility_file
from ingestion.parsers.travel_parser import parse_travel_json
import json

SAP_SAMPLE = """Buchungsdatum,Werk,Material,Materialbezeichnung,Bewegungsart,Menge,Mengeneinheit,Kostenstelle,Lieferant
20240115,2000,MAT-10045,Diesel HSD,261,8500,L,CC-MFGFLOOR,IndianOil Corp
20240118,2000,MAT-10045,Diesel HSD,261,3200,L,CC-MFGFLOOR,IndianOil Corp
20240201,2000,MAT-10046,Petrol Unleaded,261,1100,L,CC-FLEET,HPCL
20240205,IN01,MAT-10047,Natural Gas CNG,261,2400,KG,CC-BOILER,IGL
20240210,IN01,MAT-10045,Diesel HSD,261,12000,L,CC-GENPWR,IndianOil Corp
20240215,IN02,MAT-10045,Diesel HSD,261,750000,L,CC-MFGFLOOR,IndianOil Corp
20240220,IN01,MAT-10048,LPG Autogas,261,890,L,CC-KITCHEN,BPCL
20240225,2000,MAT-10046,Petrol Unleaded,261,600,L,CC-FLEET,HPCL
20240228,IN01,MAT-99999,Unknown Material XYZ,261,200,UNKNOWN_UNIT,CC-TEST,TestVendor
"""

UTILITY_SAMPLE = """Account Number,Meter ID,Service Address,Bill Start Date,Bill End Date,Consumption (kWh),Peak Demand (kW),Tariff Code,Utility Name,Total Amount,Currency
ACC-BLR-001,MTR-001,Whitefield Bangalore India,2024-01-01,2024-01-31,48200,185,HT-2A,BESCOM,385600,INR
ACC-BLR-001,MTR-001,Whitefield Bangalore India,2024-02-01,2024-02-29,51800,192,HT-2A,BESCOM,414400,INR
ACC-BLR-002,MTR-002,Electronic City Bangalore India,2024-01-01,2024-01-31,32100,142,HT-2A,BESCOM,256800,INR
ACC-BLR-002,MTR-002,Electronic City Bangalore India,2024-02-01,2024-02-29,29800,138,HT-2A,BESCOM,238400,INR
ACC-MUM-001,MTR-003,Andheri Mumbai India,2024-01-18,2024-02-19,67400,310,HT-3,MSEDCL,539200,INR
ACC-MUM-001,MTR-003,Andheri Mumbai India,2024-02-20,2024-03-20,71200,325,HT-3,MSEDCL,569600,INR
ACC-DEL-001,MTR-004,Gurugram Delhi India,2024-01-05,2024-02-04,890000,1200,HV-1,DHBVN,7120000,INR
"""

TRAVEL_SAMPLE = json.dumps([
    {"trip_id": "TRP-001", "traveler_id": "EMP-101", "trip_type": "flight",
     "origin": "BLR", "destination": "DEL", "start_date": "2024-01-10",
     "end_date": "2024-01-10", "cabin_class": "economy", "vendor": "IndiGo",
     "amount": 8500, "currency": "INR"},
    {"trip_id": "TRP-002", "traveler_id": "EMP-102", "trip_type": "flight",
     "origin": "BOM", "destination": "LHR", "start_date": "2024-01-15",
     "end_date": "2024-01-15", "cabin_class": "business", "vendor": "British Airways",
     "amount": 185000, "currency": "INR"},
    {"trip_id": "TRP-003", "traveler_id": "EMP-102", "trip_type": "hotel",
     "origin": "", "destination": "LHR", "start_date": "2024-01-15",
     "end_date": "2024-01-18", "vendor": "Marriott Heathrow",
     "amount": 45000, "currency": "INR"},
    {"trip_id": "TRP-004", "traveler_id": "EMP-103", "trip_type": "flight",
     "origin": "DEL", "destination": "SIN", "start_date": "2024-02-05",
     "end_date": "2024-02-05", "cabin_class": "economy", "vendor": "Singapore Airlines",
     "amount": 32000, "currency": "INR"},
    {"trip_id": "TRP-005", "traveler_id": "EMP-103", "trip_type": "hotel",
     "origin": "", "destination": "SIN", "start_date": "2024-02-05",
     "end_date": "2024-02-08", "vendor": "Marina Bay Sands",
     "amount": 62000, "currency": "INR"},
    {"trip_id": "TRP-006", "traveler_id": "EMP-104", "trip_type": "taxi",
     "origin": "BLR", "destination": "BLR", "distance_km": 45,
     "start_date": "2024-01-20", "vendor": "Ola",
     "amount": 850, "currency": "INR"},
    {"trip_id": "TRP-007", "traveler_id": "EMP-105", "trip_type": "flight",
     "origin": "BLR", "destination": "JFK", "start_date": "2024-02-20",
     "end_date": "2024-02-20", "cabin_class": "economy", "vendor": "Emirates",
     "amount": 95000, "currency": "INR"},
    {"trip_id": "TRP-008", "traveler_id": "EMP-101", "trip_type": "train",
     "origin": "", "destination": "", "distance_km": 350,
     "start_date": "2024-03-01", "vendor": "Indian Railways",
     "amount": 1200, "currency": "INR"},
])


class Command(BaseCommand):
    help = 'Seed demo data: tenant, analyst user, and sample records'

    def handle(self, *args, **options):
        self.stdout.write('🌱 Seeding demo data...')

        # Create tenant
        tenant, _ = Tenant.objects.get_or_create(
            slug='acme-corp',
            defaults={'name': 'Acme Manufacturing Pvt Ltd'}
        )
        self.stdout.write(f'  ✓ Tenant: {tenant.name}')

        # Create analyst user
        analyst, created = User.objects.get_or_create(
            username='analyst',
            defaults={
                'email': 'analyst@acme.com',
                'first_name': 'Priya',
                'last_name': 'Sharma',
            }
        )
        if created:
            analyst.set_password('demo1234')
            analyst.save()

        TenantMembership.objects.get_or_create(
            user=analyst,
            defaults={'tenant': tenant, 'role': TenantMembership.ROLE_ANALYST}
        )
        self.stdout.write(f'  ✓ User: analyst / demo1234')

        # Create admin user
        admin_user, created = User.objects.get_or_create(
            username='admin',
            defaults={'email': 'admin@acme.com', 'first_name': 'Rahul', 'last_name': 'Mehta', 'is_staff': True}
        )
        if created:
            admin_user.set_password('admin1234')
            admin_user.save()

        TenantMembership.objects.get_or_create(
            user=admin_user,
            defaults={'tenant': tenant, 'role': TenantMembership.ROLE_ADMIN}
        )
        self.stdout.write(f'  ✓ User: admin / admin1234')

        # Ingest sample data
        self._ingest('SAP', SAP_SAMPLE, 'sap_export_q1_2024.csv', tenant, analyst)
        self._ingest('UTILITY', UTILITY_SAMPLE, 'utility_portal_q1_2024.csv', tenant, analyst)
        self._ingest('TRAVEL', TRAVEL_SAMPLE, 'travel_export_q1_2024.json', tenant, analyst)

        self.stdout.write(self.style.SUCCESS('\n✅ Demo data seeded successfully!'))
        self.stdout.write('   Login at /api/auth/login/ with analyst/demo1234')

    def _ingest(self, source_type, content, filename, tenant, user):
        batch = IngestionBatch.objects.create(
            tenant=tenant, source_type=source_type,
            status=IngestionBatch.STATUS_PROCESSING,
            original_filename=filename, ingested_by=user, reporting_year=2024,
        )
        if source_type == 'SAP':
            result = parse_sap_file(content, filename)
        elif source_type == 'UTILITY':
            result = parse_utility_file(content, filename)
        else:
            result = parse_travel_json(content, filename)

        for r in result['records']:
            rec = EmissionRecord.objects.create(tenant=tenant, batch=batch, source_type=source_type, **r)
            if rec.is_anomalous:
                rec.review_status = EmissionRecord.STATUS_FLAGGED
                rec.save()

        batch.status = IngestionBatch.STATUS_READY
        batch.row_count = len(result['records'])
        batch.error_count = len(result['errors'])
        batch.warning_count = len(result['warnings'])
        batch.save()

        AuditEvent.objects.create(
            tenant=tenant, actor=user, action=AuditEvent.ACTION_BATCH_INGESTED,
            batch=batch, note=f"Demo seed: {len(result['records'])} records from {filename}"
        )
        self.stdout.write(f'  ✓ {source_type}: {len(result["records"])} records '
                          f'({len(result["errors"])} errors, {len(result["warnings"])} warnings)')
