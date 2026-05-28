# MODEL.md — Data Model & Design Decisions

## Overview

The data model is built around five core principles:

1. **Tenant isolation** — every table is scoped to a `Tenant`. No cross-tenant data leakage is possible at the query layer.
2. **Immutable raw values** — what came in from the source is never modified. Raw fields are append-only.
3. **Explicit normalization** — normalized values are computed at ingestion time and stored separately. The original and the derived always coexist.
4. **Append-only audit trail** — every state transition writes a new `AuditEvent` row. Nothing is deleted or updated in that table.
5. **Review gates access** — a record cannot reach auditors without passing through `APPROVED → LOCKED`.

---

## Entity Relationship

```
Tenant
  ├── TenantMembership (User ↔ Tenant, with role)
  ├── IngestionBatch (one upload run)
  │     └── EmissionRecord (one emission-producing activity)
  │           └── AuditEvent (immutable state change log)
  └── AuditEvent (batch-level events also land here)

UnitConversion (global lookup, not tenant-scoped)
```

---

## Table Definitions

### `Tenant`

| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID PK | |
| `name` | varchar(255) | Display name e.g. "Acme Manufacturing Pvt Ltd" |
| `slug` | slug, unique | URL-safe identifier e.g. "acme-manufacturing" |
| `is_active` | bool | Soft-disable without deleting |
| `created_at` | timestamptz | |

**Design note:** UUID primary key throughout. Integer PKs are predictable and leak record counts — not appropriate for a multi-tenant SaaS.

---

### `TenantMembership`

| Column | Type | Notes |
|--------|------|-------|
| `user_id` | FK → auth.User, OneToOne | One user belongs to exactly one tenant |
| `tenant_id` | FK → Tenant | |
| `role` | enum(ANALYST, ADMIN) | ADMIN can lock batches; ANALYST can approve/flag |
| `joined_at` | timestamptz | |

**Design note:** OneToOne on user enforces single-tenant membership per user. If a consultant needs access to multiple clients, they get separate user accounts — a deliberate constraint that simplifies the permission model.

---

### `IngestionBatch`

Represents one upload / ingestion run. Groups all `EmissionRecord`s that came in together.

| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID PK | |
| `tenant_id` | FK → Tenant | |
| `source_type` | enum(SAP, UTILITY, TRAVEL) | |
| `status` | enum(PROCESSING, READY, FAILED) | |
| `original_filename` | varchar(500) | Preserved for traceability |
| `ingested_by` | FK → User, nullable | SET NULL on user delete — preserves batch |
| `ingested_at` | timestamptz | Auto |
| `row_count` | int | Records successfully parsed |
| `error_count` | int | Rows that failed parsing |
| `warning_count` | int | Rows with non-fatal issues |
| `processing_log` | text | JSON blob: errors[], warnings[], stats{} |
| `reporting_year` | int, nullable | The GHG reporting year this data belongs to |

**Design note:** `reporting_year` is stored on the batch, not derived from record dates. A March 2024 electricity bill might cover a billing period ending April 5 — the analyst decides which reporting year it belongs to, not the parser.

---

### `EmissionRecord`

The canonical unit of data. One row = one emission-producing activity.

| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID PK | |
| `tenant_id` | FK → Tenant | |
| `batch_id` | FK → IngestionBatch | |
| `scope` | char(1), enum(1,2,3) | GHG Protocol scope |
| `category` | varchar(20) | GHG Protocol category code (e.g. S3-C6) |
| `source_type` | varchar(20) | Denormalized from batch — allows filtering without join |
| `source_row_id` | varchar(255) | Original identifier: PO number, meter ID, trip ID |
| **Raw fields** (immutable after ingestion) | | |
| `raw_quantity` | float, nullable | Exactly as it appeared in the source |
| `raw_unit` | varchar(50) | Exactly as it appeared: "GAL", "L", "KWH", etc. |
| `raw_date_start` | date, nullable | Billing period start or activity date |
| `raw_date_end` | date, nullable | Billing period end |
| `raw_description` | text | Human-readable description from source |
| `raw_supplier` | varchar(255) | Vendor/utility/airline name |
| `raw_location` | varchar(255) | Plant name, service address, city |
| `raw_metadata` | jsonb | Full original row — preserves every field not mapped to a column |
| **Normalized fields** (computed at ingestion) | | |
| `normalized_quantity` | float, nullable | In canonical unit: litres / kWh / km / nights |
| `normalized_unit` | varchar(50) | "L", "kWh", "km", "nights" |
| `emission_factor` | float, nullable | kg CO₂e per normalized unit |
| `emission_factor_source` | varchar(255) | Citation: "IPCC AR6 WG3 Table 11.2" |
| `kg_co2e` | float, nullable | Final figure: normalized_quantity × emission_factor |
| **Anomaly** | | |
| `is_anomalous` | bool | Set by parser heuristics |
| `anomaly_reason` | text | Human-readable explanation |
| **Review lifecycle** | | |
| `review_status` | enum(PENDING, FLAGGED, APPROVED, LOCKED) | |
| `reviewed_by` | FK → User, nullable | |
| `reviewed_at` | timestamptz, nullable | |
| `review_note` | text | Analyst's note |
| **Edit tracking** | | |
| `ingested_at` | timestamptz | Auto, never changes |
| `last_edited_at` | timestamptz | Auto-updated on save |
| `edited_by` | FK → User, nullable | Last editor |

**Why raw and normalized coexist:**

Auditors need a fixed number they can trace back to a source document. If we only stored raw values and computed CO₂e at query time, the emission figure could change if we updated the emission factor table. By storing `emission_factor` and `kg_co2e` at ingestion time alongside their `emission_factor_source` citation, the record is self-contained and reproducible.

**Why `raw_metadata` is JSONB:**

SAP exports contain 30+ columns; we only map 8. Discarding the rest would mean we can't answer "what was the cost center for this purchase?" during an analyst query. `raw_metadata` preserves everything without needing to pre-define every possible SAP field as a column.

**Lock enforcement:**

`EmissionRecord.save()` raises `ValidationError` if the existing record has `review_status=LOCKED` and the new status is also `LOCKED`. The serializer enforces this at the API layer before `save()` is even called.

---

### `AuditEvent`

Immutable append-only table. Rows are only ever inserted, never updated or deleted.

| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID PK | |
| `tenant_id` | FK → Tenant | |
| `record_id` | FK → EmissionRecord, nullable | Null for batch-level events |
| `batch_id` | FK → IngestionBatch, nullable | |
| `action` | enum(STATUS_CHANGE, FIELD_EDIT, BATCH_INGESTED, LOCKED) | |
| `actor_id` | FK → User, nullable (SET NULL) | |
| `timestamp` | timestamptz | Auto |
| `field_name` | varchar(100) | Which field changed |
| `previous_value` | text | String representation of old value |
| `new_value` | text | String representation of new value |
| `note` | text | Free-text context |

**Why not use Django's built-in model signals or `django-auditlog`?**

Third-party audit libraries log everything automatically but produce noisy output that's hard to query for "show me all status changes on batch X." Explicit `AuditEvent.objects.create()` calls in the view layer give us full control over what gets logged and why.

---

### `UnitConversion`

Global lookup table (not tenant-scoped — units don't vary by client).

| Column | Type | Notes |
|--------|------|-------|
| `from_unit` | varchar(50) | e.g. "GAL" |
| `to_unit` | varchar(50) | e.g. "L" |
| `factor` | float | Multiply from_unit × factor = to_unit |
| `notes` | text | Citation |

Unique constraint on `(from_unit, to_unit)`.

---

## Scope & Category Mapping

| Source | Scope | GHG Protocol Category |
|--------|-------|-----------------------|
| SAP — fuel consumption | 1 | S1-STATIONARY or S1-MOBILE |
| Utility — purchased electricity | 2 | S2-PURCHASED |
| Travel — flights | 3 | S3-C6 (Business Travel) |
| Travel — hotels | 3 | S3-C6 (Business Travel) |
| Travel — ground transport | 3 | S3-C6 (Business Travel) |
| SAP — purchased goods (non-fuel) | 3 | S3-C1 (Purchased Goods & Services) |

---

## Review Lifecycle State Machine

```
PENDING → APPROVED → LOCKED   (normal path)
PENDING → FLAGGED  → PENDING  (analyst flags, then re-reviews)
FLAGGED → APPROVED → LOCKED   (flagged but ultimately OK)
LOCKED  → (no transitions)    (terminal state — immutable)
```

`LOCKED` is enforced at three layers:
1. `EmissionRecord.save()` — model layer
2. `EmissionRecordSerializer.validate()` — serializer layer
3. `lock_batch` view — checks for pending records before allowing lock

---

## Multi-tenancy Implementation

All querysets are filtered by `tenant`:

```python
def get_queryset(self):
    tenant = request.user.membership.tenant
    return EmissionRecord.objects.filter(tenant=tenant)
```

This is applied in every `ListAPIView`, `RetrieveAPIView`, and `UpdateAPIView`. There is no middleware-level row filtering — the explicit queryset filter is easier to audit and test.

**What we did NOT do:** Row-level security in Postgres. RLS is powerful but requires careful migration management and is invisible to the Django ORM layer. For this prototype, queryset-level filtering is the right tradeoff.

---

## Indexes

```python
indexes = [
    Index(fields=['tenant', 'review_status']),  # primary dashboard query
    Index(fields=['tenant', 'scope']),           # scope rollup
    Index(fields=['batch']),                      # batch detail view
]
```

---

## Emission Factor Versioning (current limitation)

Emission factors are stored as constants in `settings.py` and written to `EmissionRecord.emission_factor` at ingestion time. The `emission_factor_source` field records the citation (e.g. "IPCC AR6 WG3 Table 11.2").

**What this means:** If IPCC publishes AR7 and factors change, historical records retain their AR6 values — which is correct for audit purposes. Re-ingestion with new factors would create a new batch.

**What a production system would add:** A versioned `EmissionFactorTable` model with an `effective_date`, so each record can reference exactly which version of which table was used.
