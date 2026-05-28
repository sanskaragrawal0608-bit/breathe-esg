# SOURCES.md — Research Notes on Each Data Source

---

## Source 1: SAP — Fuel & Procurement

### What I researched

SAP's Materials Management (MM) module records every goods movement as a "material document." The relevant transactions for emissions data are:

- **MB51** — Material Document List. This is the go-to report for extracting consumption history. Analysts run it filtered by movement type (261, 201) and material group (fuels).
- **ME2M** — Purchase Orders by Material. Useful for procurement-based Scope 3 Cat 1 data but not what we target here.
- **MB52** — Warehouse stocks — shows what's sitting in inventory, not what was consumed.

The flat file export from MB51 via SE16 or SM35 produces a delimited file. The column headers depend on the user's SAP language setting:

**German locale (common in European subsidiaries):**
```
Buchungsdatum | Werk | Material | Materialbezeichnung | Bewegungsart | Menge | Mengeneinheit
```

**English locale:**
```
Posting Date | Plant | Material | Material Description | Movement Type | Quantity | Unit of Measure
```

Real SAP exports also include: `Cost Center`, `Order`, `Vendor/Supplier`, `Purchase Order Number`, `Amount in Local Currency`, `Currency`. Some exports include a BOM (byte order mark) at the start of the file.

### What our sample data looks like and why

```
Buchungsdatum,Werk,Material,Materialbezeichnung,Bewegungsart,Menge,Mengeneinheit,Kostenstelle,Lieferant
20240115,2000,MAT-10045,Diesel HSD,261,8500,L,CC-MFGFLOOR,IndianOil Corp
```

- **German headers** because the client's SAP is configured in German (Mumbai plant, but SAP installed by German consulting firm — extremely common in Indian manufacturing).
- **Date format `YYYYMMDD`** — SAP's internal date format, appears when user locale doesn't override it.
- **Plant code `2000`** — SAP plants are 4-character codes. We maintain a lookup table.
- **Movement type `261`** — goods issue to production order (consumption).
- **`HSD`** — High Speed Diesel, the Indian term for automotive/industrial diesel.
- **IndianOil Corp** — India's largest fuel supplier.
- **One anomalous row:** plant IN02, 750,000 litres — intentionally unrealistic to test anomaly detection.
- **One unknown material:** `MAT-99999, Unknown Material XYZ, UNKNOWN_UNIT` — tests graceful handling of unmapped materials.

### What would break in a real deployment

1. **Material master not available.** We detect fuel type from `material_description`. In a real SAP, the description might be `"BF-DIESEL-V1-INDST"` — an internal code only meaningful with the client's material master (a separate SAP table). Real deployment needs the material master export alongside MB51.

2. **Plant codes without a lookup.** Our `PLANT_LOOKUP` covers 9 plants. A real client might have 200. We'd need to import the full plant master (transaction MM60 or table T001W).

3. **Currency and value fields.** We currently ignore cost data. A procurement-based Scope 3 Cat 1 calculation needs spend data in a normalized currency. Currency conversion at historical rates adds another dimension of complexity.

4. **Delta loads.** MB51 can be run for a date range, but if the same PO has corrections posted later (movement type 102 — goods receipt reversal), a full reload is needed to catch them. Real deployment needs a reconciliation step.

---

## Source 2: Utility Portal CSV — Electricity

### What I researched

Major utilities that serve commercial customers offer CSV downloads from their online portals:

- **US:** PG&E (Pacific Gas & Electric) offers Green Button Download (XML or CSV). National Grid (UK/US) offers account-level CSV exports. ComEd (Chicago) offers interval data.
- **India:** BESCOM (Bangalore), MSEDCL (Maharashtra), DHBVN (Haryana) all offer bill history downloads from their consumer portals. BESCOM's export includes: Consumer Number, Billing Cycle, Units Consumed, Sanctioned Load, Bill Amount.
- **UK:** British Gas, EDF, E.ON all offer CSV exports from business account portals.

Key insight: **billing periods do not align to calendar months.** A BESCOM bill runs from the meter reading date to the next reading date — typically 28–35 days but not always the 1st to the last of a month. This makes month-by-month rollups imprecise.

Some portals offer both **consumption (kWh)** and **demand (kW peak)**. We only use consumption for emissions. Demand charges are preserved in `raw_metadata`.

### What our sample data looks like and why

```
Account Number,Meter ID,Service Address,Bill Start Date,Bill End Date,Consumption (kWh),Peak Demand (kW),Tariff Code,Utility Name,Total Amount,Currency
ACC-BLR-001,MTR-001,Whitefield Bangalore India,2024-01-01,2024-01-31,48200,185,HT-2A,BESCOM,385600,INR
ACC-MUM-001,MTR-003,Andheri Mumbai India,2024-01-18,2024-02-19,67400,310,HT-3,MSEDCL,539200,INR
```

- **Two accounts in Bangalore (Whitefield and Electronic City)** — realistic for a company with two office buildings in the same city.
- **Mumbai account with billing period Jan 18 → Feb 19** — deliberately cross-month to test the period-alignment issue.
- **Tariff code HT-2A** — BESCOM's High Tension tariff for industrial consumers above 100 kVA. HT-3 is MSEDCL's equivalent.
- **One anomalous row:** Delhi account with 890,000 kWh — realistic for a large data center but flagged for review.
- **INR amounts** — realistic for Indian client, not converted.

### What would break in a real deployment

1. **Multi-tariff bills.** Some utilities split a single billing period into multiple rate blocks (peak, off-peak, weekend). The portal exports one row per block. Our parser sums them by meter ID and period — but this assumption could double-count if the client's export already has a "total" row.

2. **Renewable energy certificates.** If the client has RECs or a PPA, the location-based factor overstates their Scope 2. We don't capture REC data.

3. **Meter replacements.** If a meter is replaced mid-year, the portal might show two meter IDs for the same location with overlapping dates. Our `source_row_id` is the meter ID — a replacement would appear as two separate meters rather than continuous data.

4. **Currency and unit variants.** Some Indian utilities export in units (1 unit = 1 kWh) while others export directly in kWh. Some write "48,200" with a comma as thousands separator; others write "48200". We handle both, but edge cases remain.

---

## Source 3: Corporate Travel — Concur/Navan JSON

### What I researched

**Concur (SAP Concur):** The most widely deployed corporate travel platform. The Concur API (v3.0 and v4.0) exposes:
- `/expense/reports` — expense report headers
- `/expense/reportdetails/{reportId}` — line items including trip segments

A typical expense line item has: `ExpenseTypeCode`, `TransactionDate`, `TransactionAmount`, `VendorDescription`, `Custom fields` (which is where companies put trip class, origin/destination).

**Navan (formerly TripActions):** Newer platform with a cleaner API. Their trip export includes: `trip_id`, `traveler_email`, `booking_type` (FLIGHT/HOTEL/CAR/RAIL), `origin_airport`, `destination_airport`, `departure_date`, `return_date`, `cabin_class`, `vendor`, `total_cost`.

**Key finding:** Neither Concur nor Navan consistently provides `distance_km` in their standard exports. Concur has a `Miles` field on mileage reimbursement claims but not on flight bookings. Navan's flight records have airport codes but not distances. This is why our parser computes distance from IATA codes using haversine.

### What our sample data looks like and why

```json
[
  {
    "trip_id": "TRP-002",
    "traveler_id": "EMP-102",
    "trip_type": "flight",
    "origin": "BOM",
    "destination": "LHR",
    "cabin_class": "business",
    "vendor": "British Airways",
    "amount": 185000,
    "currency": "INR"
  }
]
```

- **BOM→LHR business class** — Mumbai to London Heathrow, a common route for Indian manufacturing companies with UK operations. Business class multiplier (2.9×) makes this the highest single-trip emitter in the dataset.
- **BLR→DEL economy** — domestic India flight, very common.
- **Hotel with nights computed from dates** — `start_date: 2024-01-15, end_date: 2024-01-18` → 3 nights. Tests the nights-from-dates fallback.
- **Taxi with explicit distance** — ground transport often has distance from the ride platform.
- **Train with distance but no airport codes** — tests the rail path.
- **No `distance_km` on flights** — forces the haversine computation path.

### What would break in a real deployment

1. **Concur's custom fields.** Many companies store origin/destination in custom fields (`OrgUnit4`, `Custom1`) rather than standard fields. Without the client's Concur field mapping document, we can't reliably find airport codes.

2. **Multi-leg trips.** A BLR→DXB→LHR itinerary in Concur might be one expense report line with `BLR` as origin and `LHR` as destination, or it might be two lines (BLR→DXB and DXB→LHR). The haversine of BLR→LHR underestimates the actual routing by ~7%. No way to detect this without flight number lookup.

3. **Personal car mileage.** Some Concur expenses are employee mileage reimbursements for personal car use. These have `miles` or `km` but no origin/destination. We'd need to add a `PERSONAL_CAR` trip type with a different emission factor.

4. **Currency conversion for spend tracking.** We preserve `amount` and `currency` but don't convert. If the PM wants spend-weighted emission intensity (kg CO₂e / $ spent on travel), we'd need historical FX rates.

5. **Airport code completeness.** Our `AIRPORT_COORDS` dictionary covers ~30 airports. A client with global travel will hit airports we don't have (TLV, GRU, KUL, etc.). We flag these as anomalous and set distance to null — the analyst must fill in manually.
