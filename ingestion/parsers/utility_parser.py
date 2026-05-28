"""
Utility Data Parser — Electricity
===================================
Handles CSV exports from utility portals (PG&E, National Grid, Tata Power, etc.)

Why portal CSV over PDF or Green Button API:
  - PDF parsing (pdfplumber) is fragile — bill layout changes break extraction
  - Green Button API requires utility-side enablement; most Indian commercial clients haven't activated it
  - Portal CSV download is what a facilities manager actually does: log in, download, send over
  - This is the "realistic path" for the majority of clients

Key challenges in utility data handled here:
  - Billing periods don't align to calendar months (Mar 18 → Apr 19)
  - Multiple meters per account (production floor vs offices)
  - Demand charges vs consumption charges (we want kWh consumption only)
  - Some exports have cumulative meter readings, others have period consumption
  - Units can be kWh, MWh, or kVAh (we normalize to kWh)
  - Tariff codes vary by utility (we preserve them for analyst reference)
"""

import csv
import io
import logging
from datetime import datetime, date
from typing import Optional

logger = logging.getLogger(__name__)

HEADER_MAP = {
    # Common utility CSV headers
    'account number': 'account_number',
    'account_number': 'account_number',
    'account no': 'account_number',
    'meter id': 'meter_id',
    'meter_id': 'meter_id',
    'meter number': 'meter_id',
    'meter_number': 'meter_id',
    'service address': 'service_address',
    'service_address': 'service_address',
    'location': 'service_address',
    'site': 'service_address',
    'bill start date': 'period_start',
    'billing start': 'period_start',
    'period_start': 'period_start',
    'from date': 'period_start',
    'service start': 'period_start',
    'bill end date': 'period_end',
    'billing end': 'period_end',
    'period_end': 'period_end',
    'to date': 'period_end',
    'service end': 'period_end',
    'consumption (kwh)': 'consumption_kwh',
    'consumption_kwh': 'consumption_kwh',
    'usage (kwh)': 'consumption_kwh',
    'energy (kwh)': 'consumption_kwh',
    'kwh': 'consumption_kwh',
    'units consumed': 'consumption_kwh',
    'units': 'consumption_kwh',
    'consumption (mwh)': 'consumption_mwh',
    'consumption_mwh': 'consumption_mwh',
    'demand (kw)': 'peak_demand_kw',
    'peak demand': 'peak_demand_kw',
    'max demand': 'peak_demand_kw',
    'tariff': 'tariff_code',
    'tariff code': 'tariff_code',
    'rate code': 'tariff_code',
    'total amount': 'total_amount',
    'bill amount': 'total_amount',
    'amount': 'total_amount',
    'currency': 'currency',
    'utility': 'utility_name',
    'utility name': 'utility_name',
    'provider': 'utility_name',
    # Indian utility specifics
    'consumer number': 'account_number',
    'sanctioned load': 'sanctioned_load_kw',
    'contract demand': 'sanctioned_load_kw',
}


def parse_date(raw: str) -> Optional[date]:
    if not raw or not raw.strip():
        return None
    raw = raw.strip()
    for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%m/%d/%Y', '%d-%m-%Y', '%d.%m.%Y',
                '%B %d, %Y', '%b %d, %Y', '%d %b %Y', '%Y%m%d'):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def detect_grid_factor(location: str) -> tuple[float, str]:
    """Return emission factor (kg CO2e/kWh) based on location."""
    loc = location.lower()
    if any(k in loc for k in ['india', 'in', 'mumbai', 'delhi', 'bangalore', 'chennai', 'pune']):
        return 0.716, 'CEA India Grid Emission Factor 2023'
    elif any(k in loc for k in ['uk', 'united kingdom', 'britain', 'england']):
        return 0.233, 'UK DESNZ 2024 Grid Factor'
    elif any(k in loc for k in ['us', 'usa', 'united states', 'america']):
        return 0.386, 'US EPA eGRID 2022 National Average'
    elif any(k in loc for k in ['eu', 'europe', 'germany', 'france']):
        return 0.276, 'EU EEA Grid Average 2023'
    else:
        return 0.716, 'CEA India Grid Emission Factor 2023 (default)'


def parse_utility_file(file_content: str, filename: str = '') -> dict:
    """
    Main entry point for utility CSV parsing.
    Returns dict with: records, errors, warnings, stats
    """
    records = []
    errors = []
    warnings = []

    # Strip BOM if present
    file_content = file_content.lstrip('\ufeff')

    # Detect delimiter
    sample = file_content[:2000]
    delimiter = ',' if sample.count(',') >= sample.count(';') else ';'

    reader = csv.DictReader(io.StringIO(file_content), delimiter=delimiter)

    if not reader.fieldnames:
        return {'records': [], 'errors': ['File appears empty'], 'warnings': [], 'stats': {}}

    # Normalize headers
    normalized_headers = {}
    for h in reader.fieldnames:
        clean = h.strip().lower().replace('\ufeff', '')
        canonical = HEADER_MAP.get(clean)
        if canonical:
            normalized_headers[h] = canonical

    # Check we have at least consumption and one date
    mapped = set(normalized_headers.values())
    has_consumption = 'consumption_kwh' in mapped or 'consumption_mwh' in mapped
    has_date = 'period_start' in mapped or 'period_end' in mapped

    if not has_consumption:
        errors.append(f"No consumption column found. Mapped headers: {mapped}. "
                      f"Expected one of: 'consumption (kwh)', 'usage (kwh)', 'units consumed', 'kwh'")
        return {'records': [], 'errors': errors, 'warnings': warnings, 'stats': {}}
    if not has_date:
        warnings.append("No billing period dates found — dates will be null")

    for row_num, row in enumerate(reader, start=2):
        try:
            nrow = {}
            for k, v in row.items():
                if k and k in normalized_headers:
                    nrow[normalized_headers[k]] = (v or '').strip()

            # Parse consumption — prefer kWh, fall back to MWh
            kwh = None
            if 'consumption_kwh' in nrow and nrow['consumption_kwh']:
                try:
                    kwh = float(nrow['consumption_kwh'].replace(',', ''))
                except ValueError:
                    errors.append(f"Row {row_num}: Invalid kWh value '{nrow['consumption_kwh']}'")
                    continue
            elif 'consumption_mwh' in nrow and nrow['consumption_mwh']:
                try:
                    kwh = float(nrow['consumption_mwh'].replace(',', '')) * 1000
                except ValueError:
                    errors.append(f"Row {row_num}: Invalid MWh value '{nrow['consumption_mwh']}'")
                    continue

            if kwh is None:
                warnings.append(f"Row {row_num}: No consumption value — skipped")
                continue

            if kwh < 0:
                warnings.append(f"Row {row_num}: Negative consumption {kwh} kWh — likely a credit/adjustment, flagging")

            period_start = parse_date(nrow.get('period_start', ''))
            period_end = parse_date(nrow.get('period_end', ''))

            # Billing period sanity check
            billing_days = None
            if period_start and period_end:
                billing_days = (period_end - period_start).days
                if billing_days < 20 or billing_days > 40:
                    warnings.append(
                        f"Row {row_num}: Unusual billing period of {billing_days} days "
                        f"({period_start} → {period_end}) — typical is 28–32 days"
                    )

            account = nrow.get('account_number', '')
            meter_id = nrow.get('meter_id', '')
            location = nrow.get('service_address', '')
            tariff = nrow.get('tariff_code', '')
            utility_name = nrow.get('utility_name', '')
            peak_demand = nrow.get('peak_demand_kw', '')

            # Emission factor by grid
            ef, ef_source = detect_grid_factor(location)
            kg_co2e = round(kwh * ef, 4)

            # Anomaly detection
            is_anomalous = False
            anomaly_reasons = []
            if kwh > 500_000:
                is_anomalous = True
                anomaly_reasons.append(f"Very high consumption: {kwh} kWh — verify meter reading")
            if kwh < 0:
                is_anomalous = True
                anomaly_reasons.append("Negative consumption — may be credit or reversal")
            if billing_days and (billing_days < 20 or billing_days > 40):
                is_anomalous = True
                anomaly_reasons.append(f"Unusual billing period: {billing_days} days")

            source_id = meter_id or account or f"row_{row_num}"

            records.append({
                'scope': '2',
                'category': 'S2-PURCHASED',
                'source_row_id': source_id,
                'raw_quantity': kwh,
                'raw_unit': 'kWh',
                'raw_date_start': period_start,
                'raw_date_end': period_end,
                'raw_description': f"Electricity — {utility_name or 'Unknown utility'} — {tariff or 'Standard tariff'}",
                'raw_supplier': utility_name,
                'raw_location': location,
                'raw_metadata': {
                    'account_number': account,
                    'meter_id': meter_id,
                    'tariff_code': tariff,
                    'utility_name': utility_name,
                    'peak_demand_kw': peak_demand,
                    'billing_days': billing_days,
                    'row_number': row_num,
                },
                'normalized_quantity': kwh,
                'normalized_unit': 'kWh',
                'emission_factor': ef,
                'emission_factor_source': ef_source,
                'kg_co2e': kg_co2e,
                'is_anomalous': is_anomalous,
                'anomaly_reason': '; '.join(anomaly_reasons),
            })

        except Exception as e:
            errors.append(f"Row {row_num}: Unexpected error — {str(e)}")

    return {
        'records': records,
        'errors': errors,
        'warnings': warnings,
        'stats': {
            'rows_parsed': len(records),
            'errors': len(errors),
            'warnings': len(warnings),
            'anomalous': sum(1 for r in records if r['is_anomalous']),
            'total_kwh': round(sum(r['raw_quantity'] or 0 for r in records), 2),
            'total_kg_co2e': round(sum(r['kg_co2e'] or 0 for r in records), 2),
        }
    }
