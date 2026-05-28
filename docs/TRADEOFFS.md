# TRADEOFFS.md — Three Things Deliberately Not Built

---

## 1. Background job queue (Celery + Redis)

**What it is:** Ingestion currently runs synchronously in the HTTP request. A large SAP file (10,000 rows) will block the request for several seconds.

**Why I didn't build it:** Celery requires Redis as a broker, which adds a third service to the deployment. For a 4-day prototype with sample files of ~10–50 rows, synchronous ingestion is fast enough and far simpler to debug.

**What breaks without it:** Files over ~5,000 rows will hit a request timeout (30s on Railway/Render). A facilities manager uploading a full year of hourly meter readings (~8,760 rows) would see a 504 error even if the processing succeeded.

**How I'd add it:** Replace the `parse_*` call in `ingest_file` view with `ingest_batch.delay(batch.id, content, source_type)`. Return a 202 Accepted immediately with the batch ID. The frontend polls `/api/batches/{id}/` until `status == READY`. This is a 1-day addition once the infrastructure is in place.

---

## 2. OAuth / SSO authentication

**What it is:** The prototype uses Django's built-in username/password auth with DRF token authentication.

**Why I didn't build it:** Enterprise clients use Okta, Azure AD, or Google Workspace SSO. Implementing SAML 2.0 or OIDC requires the client's IdP configuration, test accounts, and 2–3 days of integration work. Token auth is functional and lets the evaluators log in immediately with `analyst / demo1234`.

**What breaks without it:** A real enterprise deployment cannot ship without SSO. Requiring employees to maintain a separate password for Breathe ESG is a security and adoption problem. The client's IT security team will reject any SaaS that doesn't support their IdP.

**How I'd add it:** `python-social-auth` or `django-allauth` with the OIDC backend. All user provisioning would flow through the IdP — no manual user creation needed. TenantMembership would be assigned based on IdP group membership.

---

## 3. Emission factor versioning

**What it is:** Emission factors are currently hardcoded constants in `settings.py`. When IPCC publishes a new assessment report (AR7 expected ~2027), or when CEA updates the Indian grid factor annually, there is no mechanism to track which factor version was used for which record.

**Why I didn't build it:** A proper `EmissionFactorVersion` model with `factor_set`, `version_name`, `effective_date`, and `superseded_date` adds significant schema complexity. It also requires a UI for factor management and a re-computation workflow for historical records. This is a week of work, not a day.

**What breaks without it:** Two problems:
1. If the CEA grid factor updates from 0.716 to 0.682, we can't tell which records used which factor without looking at the ingestion date and inferring.
2. Auditors in some frameworks (CDP, GHG Protocol) require disclosure of which emission factor database and version was used. `emission_factor_source` (a free-text field) partially addresses this but is not machine-queryable.

**How I'd add it:** A `EmissionFactorSet` model (`name`, `version`, `published_by`, `effective_from`) with a FK from `EmissionRecord`. The ingestion parser looks up the currently-active factor set for the record's `source_type` and `reporting_year`. Re-computation against a new factor set creates a new batch rather than modifying existing records.

---

## Honourable mentions (things reduced in scope, not eliminated)

**Real-time anomaly thresholds per client:** Currently hardcoded (100,000L for SAP). A production system would let each tenant configure their own thresholds based on their facility sizes.

**Export to CSV/Excel:** Analysts often need to send approved data to their finance team or paste into a GHG reporting tool (Watershed, Persefoni, Sweep). An export endpoint would take 2 hours to build but wasn't a stated deliverable.

**Duplicate detection:** If the same batch file is uploaded twice, we create duplicate records. A hash of the file content checked against existing batches would prevent this. Not built because it requires a design decision: do we silently deduplicate, or surface the duplicate as an error for the analyst to resolve?
