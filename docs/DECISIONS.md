# DECISIONS.md — Ambiguity Resolution Log

Every non-obvious decision made during this build, the reasoning, and what I would ask the PM.

---

## SAP: Why flat file over OData / IDoc

**Chose:** Pipe/comma-delimited flat file (MB51 material document list export)

**Reasoning:**
- OData requires SAP Gateway module activation + Basis team involvement. Most mid-market SAP clients have not done this. Day-1 integration via OData is unrealistic without a multi-week IT engagement.
- IDoc XML is for EDI partner interchange — machine-to-machine, not analytics pipelines. The format is deeply nested, transaction-type-dependent, and requires SAP-side IDoc configuration.
- Flat file export (transaction SE16 / SM35 / AL11 download) is what a sustainability lead *actually* emails you. It's the least-friction path.
- We support both German (`Menge`, `Werk`, `Bewegungsart`) and English column headers because SAP's display language depends on user locale settings, and a client's German subsidiary will produce German headers.

**What I'd ask the PM:** "Does the client have SAP Basis support available? Is there appetite to set up a recurring flat file drop to an SFTP or S3 bucket, or will this always be manual upload?" For a recurring integration, I'd want to move to S3 → Lambda → API rather than manual upload.

---

## SAP: Which movement types to ingest

**Chose:** Only consumption movements: 201 (goods issue to cost center), 261 (goods issue to order), 551 (scrapping).

**Excluded:** 101 (goods receipt), 301 (transfer posting), 501 (receipt without PO). These represent goods arriving, not being consumed — they don't directly create emissions in Scope 1.

**Reasoning:** A goods receipt records that diesel arrived at the plant. The emission happens when it's burned. Movement type 261 (goods issue to production order) is the closest proxy for actual consumption.

**Limitation acknowledged:** This assumes the client's SAP is configured to issue fuel to orders/cost centers when consumed. Some clients record receipt and assume consumption — we'd need to confirm with their SAP consultant.

---

## SAP: What to do when fuel type can't be identified

**Chose:** Ingest the record, flag it as anomalous, set `kg_co2e = null`.

**Alternative considered:** Reject the row entirely.

**Reasoning:** Rejecting means the analyst never sees it. Flagging means they can investigate and potentially reclassify. A null emission figure is honest — it says "we have activity data but couldn't compute emissions" rather than silently dropping the record.

---

## Utility: Why portal CSV over PDF or Green Button API

**Chose:** CSV download from utility's online portal

**PDF rejected because:** Layout changes break extraction. pdfplumber works until the utility redesigns their bill template. We'd be maintaining fragile extraction logic with no notice of breakage.

**Green Button API rejected because:** Requires utility-side enablement of the ESPI (Energy Services Provider Interface) standard. Major US utilities support it; most Indian utilities (BESCOM, MSEDCL, DHBVN) do not as of 2024. Our sample client is India-based.

**Reasoning:** The portal CSV is what a facilities manager actually downloads. It's the realistic path for 90% of clients in the first 6 months of onboarding.

**What I'd ask the PM:** "How often will this data be uploaded — monthly by the facilities team, or does the client want automation?" If automation is needed, I'd add SFTP polling or a scheduled scraper (with client permission) rather than manual upload.

---

## Utility: Billing periods that cross months

**Chose:** Store raw billing period as-is (`raw_date_start`, `raw_date_end`). Do NOT prorate to calendar months.

**Reasoning:** Proration requires assuming uniform daily consumption (electricity use on March 18 = electricity use on April 18). This assumption introduces error. Some industries have weekly consumption patterns; some have holiday shutdowns mid-period.

**Consequence:** When generating a monthly emissions report, the analyst must decide which period to attribute a crossing bill to. We expose `raw_date_start` and `raw_date_end` so they can make an informed call.

**What I'd ask the PM:** "How do your auditors want crossing bills handled? Some frameworks (GHG Protocol) allow either approach if applied consistently."

---

## Utility: Grid emission factor selection

**Chose:** Location-based emission factor using `service_address` field. India default: 0.716 kg CO₂e/kWh (CEA 2023). UK: 0.233. US: 0.386.

**Market-based factor excluded because:** Market-based factors require the client to have renewable energy certificates (RECs) or Power Purchase Agreements (PPAs) — data we don't have. Location-based is the safe default.

**What I'd ask the PM:** "Does this client have any PPAs or renewable energy contracts? If so, we need the market-based approach and additional documentation."

---

## Travel: Why JSON file upload over live Concur API

**Chose:** JSON file upload simulating a Concur/Navan batch export

**Reasoning:**
- Concur's API requires OAuth 2.0 with company-admin-level provisioning. The client's IT team needs to create an API app, provision credentials, and whitelist our callback URL. This is a 2–3 week IT engagement.
- Navan's export format is close to what we simulate: a flat list of trip records with traveler ID, trip type, origin, destination, dates, amounts.
- In practice, the IT team runs a nightly export job and drops a file somewhere (email, SFTP, S3). File upload accurately simulates this.

**What I'd ask the PM:** "Is this a one-time data load for a historical reporting period, or does the client need ongoing ingestion? If ongoing, I'd want to set up a Concur App Center integration or scheduled API pull."

---

## Travel: Distance computation for flights

**Chose:** Haversine great-circle distance from IATA airport coordinates when `distance_km` is not provided.

**Why not use a flight distance API:** Adds an external dependency and rate limit concern. Haversine is accurate to within ~5% for most routes (it ignores Earth's oblate shape and actual flight paths). For emissions reporting, this precision is sufficient — the emission factor itself has higher uncertainty than the distance calculation.

**What we don't handle:** Connecting flights recorded as a single trip record. If a BLR→DXB→LHR trip is logged as BLR→LHR, the distance is computed as a great circle (7,167 km) rather than the actual routing (2,192 + 5,487 = 7,679 km). We flag if the computed distance differs significantly from a direct route.

---

## Travel: Hotel emission factor

**Chose:** 31 kg CO₂e per room-night (HCMI Hotel Carbon Methodology Initiative / IPCC AR6 blended average)

**What we don't handle:** Hotel category (budget vs luxury vs 5-star). A 5-star hotel's footprint can be 3× a budget property. We don't have this data from Concur exports.

**What I'd ask the PM:** "Should we use a flat factor or ask the client to provide hotel star ratings? For a first pass, flat is defensible."

---

## Anomaly detection thresholds

**SAP:** Flag if quantity > 100,000 litres in a single movement. This would represent roughly 100 tonnes of diesel in one transaction — plausible for a large industrial plant but worth a human check.

**Utility:** Flag if consumption > 500,000 kWh in a single billing period. This is ~500 MWh — appropriate for a large data center but anomalous for a typical office.

**Travel:** Flag if computed kg CO₂e > 50,000 for a single trip. This would require a ~250,000 km business-class flight — physically impossible.

**What I'd ask the PM:** "Do you want configurable thresholds per client? A cement plant has very different normal ranges than a software company."

---

## Multi-tenancy: Queryset filtering vs Row-Level Security

**Chose:** Queryset-level filtering in every Django view

**RLS rejected because:**
- Requires Postgres-specific setup and careful management in migrations
- Invisible to the ORM — a developer writing a new queryset can accidentally bypass it
- Harder to test in SQLite (local dev)

**Risk of queryset approach:** A developer writing a new view must remember to filter by tenant. We mitigate this with a `get_tenant()` helper that raises if called without a tenant — making the omission visible at runtime.

---

## What subset of each source we handle

**SAP:** Fuel and indirect procurement only. We do not handle:
- Fixed assets (movement type 122/162)
- Intercompany transfers (movement type 301/303)
- Production order confirmations (movement type 131) — these are output, not input
- Vendor invoices (FI module) — different extraction path entirely

**Utility:** Electricity consumption only. We do not handle:
- Gas meters (different emission factor logic, would need Scope 1 treatment)
- Water consumption (not a GHG Protocol scope)
- Demand charges (kW peak) — we store these in metadata but don't compute emissions from them

**Travel:** Flights, hotels, rail, taxis/car rental. We do not handle:
- Meal expenses (Scope 3 Cat 1 — purchased goods)
- Entertainment expenses
- Conference registrations
- Per-diem payments
