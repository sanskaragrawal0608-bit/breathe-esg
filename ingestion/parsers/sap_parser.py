"""
SAP Ingestion Parser
====================
Handles SAP flat-file exports (MB51 material document list / ME2M purchase orders).

Why flat file over OData/IDoc:
  - OData requires SAP Gateway module + activation — most mid-market clients haven't done this
  - IDoc XML is for EDI partners, not analytics pipelines
  - Flat file export (SM35 / AL11 download) is what a sustainability lead actually emails you
  - We handle both comma and pipe-delimited, with German OR English column headers

Realistic SAP export characteristics handled here:
  - German column headers (Menge = Quantity, Werk = Plant, Bewegungsart = Movement type)
  - Dates in YYYYMMDD format (SAP internal) or DD.MM.YYYY (German locale)
  - Plant codes that need lookup (1000 = Hamburg, 2000 = Mumbai, etc.)
  - Quantities in non-SI units (US gallons, MMBtu, short tons)
  - Material numbers (18-digit) rather than human-readable descriptions
  - Procurement vs consumption movements (we only want consumption: Bwart 201, 261, 551)
"""

import csv
import io
import logging
from datetime import datetime, date
from typing import Optional

logger = logging.getLogger(__name__)

# SAP column header aliases — German → English normalized key
HEADER_MAP = {
    # German → canonical
    'menge': 'quantity',
    'mengeneinheit': 'unit',
    'werk': 'plant',
    'buchungsdatum': 'posting_date',
    'material': 'material_number',
    'materialbezeichnung': 'material_description',
    'bewegungsart': 'movement_type',
    'kostenstelle': 'cost_center',
    'lieferant': 'supplier',
    'bestellnummer': 'po_number',
    'belegdatum': 'document_date',
    'wert_in_lokw': 'value_local_currency',
    'waehrung': 'currency',
    # English variants
    'quantity': 'quantity',
    'unit': 'unit',
    'base unit of measure': 'unit',
    'plant': 'plant',
    'posting date': 'posting_date',
    'document date': 'document_date',
    'material': 'material_number',
    'material description': 'material_description',
    'movement type': 'movement_type',
    'cost center': 'cost_center',
    'vendor': 'supplier',
    'purchase order': 'po_number',
    'amount in lc': 'value_local_currency',
    'currency': 'currency',
}

# Plant code lookup — in real deployment this comes from SAP Plant master
PLANT_LOOKUP = {
    '1000': 'Hamburg, Germany',
    '1100': 'Berlin, Germany',
    '2000': 'Mumbai, India',
    '2100': 'Delhi, India',
    '3000': 'Chicago, USA',
    '3100': 'Houston, USA',
    'IN01': 'Bangalore, India',
    'IN02': 'Pune, India',
    'US01': 'New York, USA',
}

# Material number → fuel type mapping (simplified; real deployment uses material group)
MATERIAL_TO_FUEL = {
    'DIESEL': ['diesel', 'hsd', 'high speed diesel', 'gas oil'],
    'PETROL': ['petrol', 'gasoline', 'mogas', 'unleaded'],
    'NATURAL_GAS': ['natural gas', 'cng', 'lng', 'methane', 'erdgas'],
    'LPG': ['lpg', 'propane', 'butane', 'autogas'],
}

# Unit normalization to litres (for liquid fuels) or kg (for gas)
UNIT_TO_LITRES = {
    'l': 1.0, 'lt': 1.0, 'ltr': 1.0, 'litre': 1.0, 'liter': 1.0,
    'l (litre)': 1.0,
    'gal': 3.78541, 'gallon': 3.78541, 'us gal': 3.78541,
    'uk gal': 4.54609, 'imp gal': 4.54609,
    'ml': 0.001,
    'm3': 1000.0, 'cbm': 1000.0,
    'kg': 1.0,  # for gas, we use kg directly
    'ton': 1000.0, 'tonne': 1000.0, 'mt': 1000.0,
}

# Consumption movement types (we skip goods receipts, transfers, etc.)
CONSUMPTION_MOVEMENTS = {'201', '261', '551', '601', '201 ', '261 '}


def parse_sap_date(raw: str) -> Optional[date]:
    """Try multiple SAP date formats."""
    if not raw or not raw.strip():
        return None
    raw = raw.strip()
    for fmt in ('%Y%m%d', '%d.%m.%Y', '%Y-%m-%d', '%m/%d/%Y', '%d/%m/%Y'):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def detect_fuel_type(material_desc: str, material_num: str) -> Optional[str]:
    """Map material description to a known fuel type."""
    text = (material_desc + ' ' + material_num).lower()
    for fuel_type, keywords in MATERIAL_TO_FUEL.items():
        if any(kw in text for kw in keywords):
            return fuel_type
    return None


def normalize_unit(quantity: float, unit: str) -> tuple[float, str]:
    """Convert quantity to canonical unit (litres for liquid fuel, kg for gas)."""
    unit_clean = unit.lower().strip()
    factor = UNIT_TO_LITRES.get(unit_clean)
    if factor is None:
        # Try partial match
        for k, v in UNIT_TO_LITRES.items():
            if unit_clean.startswith(k) or k.startswith(unit_clean):
                factor = v
                break
    if factor is None:
        return quantity, unit  # Cannot normalize — flag downstream
    return round(quantity * factor, 4), 'L'


def parse_sap_file(file_content: str, filename: str = '') -> dict:
    """
    Main entry point. Accepts file content as string.
    Returns dict with: records (list), errors (list), warnings (list), stats (dict)
    """
    records = []
    errors = []
    warnings = []

    # Detect delimiter
    sample = file_content[:2000]
    delimiter = '|' if sample.count('|') > sample.count(',') else ','
    if '\t' in sample and sample.count('\t') > sample.count(delimiter):
        delimiter = '\t'

    reader = csv.DictReader(io.StringIO(file_content), delimiter=delimiter)

    if not reader.fieldnames:
        return {'records': [], 'errors': ['File appears empty or has no header row'], 'warnings': [], 'stats': {}}

    # Normalize headers
    normalized_headers = {}
    for h in reader.fieldnames:
        clean = h.strip().lower().replace('\ufeff', '')  # strip BOM
        canonical = HEADER_MAP.get(clean)
        if canonical:
            normalized_headers[h] = canonical

    missing_required = {'quantity', 'unit', 'posting_date'} - set(normalized_headers.values())
    if missing_required:
        errors.append(f"Missing required columns (after header normalization): {missing_required}. "
                      f"Detected headers: {list(reader.fieldnames)}")
        return {'records': [], 'errors': errors, 'warnings': warnings, 'stats': {}}

    for row_num, row in enumerate(reader, start=2):
        try:
            # Re-key row using normalized headers
            nrow = {}
            for original_key, value in row.items():
                if original_key and original_key in normalized_headers:
                    nrow[normalized_headers[original_key]] = (value or '').strip()

            # Skip non-consumption movements
            movement = nrow.get('movement_type', '').strip()
            if movement and movement not in CONSUMPTION_MOVEMENTS:
                continue

            # Parse quantity
            qty_raw = nrow.get('quantity', '').replace(',', '.')
            try:
                qty = float(qty_raw)
            except (ValueError, TypeError):
                errors.append(f"Row {row_num}: Invalid quantity '{qty_raw}'")
                continue

            if qty <= 0:
                warnings.append(f"Row {row_num}: Non-positive quantity {qty} — skipped")
                continue

            unit_raw = nrow.get('unit', '').strip()
            posting_date = parse_sap_date(nrow.get('posting_date', ''))
            if not posting_date:
                warnings.append(f"Row {row_num}: Could not parse date '{nrow.get('posting_date')}' — using None")

            material_desc = nrow.get('material_description', '')
            material_num = nrow.get('material_number', '')
            plant_code = nrow.get('plant', '')
            plant_name = PLANT_LOOKUP.get(plant_code, plant_code or 'Unknown plant')
            po_number = nrow.get('po_number', '') or nrow.get('cost_center', '')
            supplier = nrow.get('supplier', '')

            # Fuel type detection
            fuel_type = detect_fuel_type(material_desc, material_num)
            if not fuel_type:
                warnings.append(f"Row {row_num}: Could not identify fuel type from "
                                 f"material '{material_desc}' / '{material_num}' — flagging")

            # Unit normalization
            norm_qty, norm_unit = normalize_unit(qty, unit_raw)
            unit_normalized = norm_unit != unit_raw or norm_qty != qty

            # Compute emission factor
            from django.conf import settings
            ef = None
            ef_source = ''
            kg_co2e = None
            if fuel_type and fuel_type in settings.EMISSION_FACTORS:
                ef = settings.EMISSION_FACTORS[fuel_type]
                ef_source = 'IPCC AR6 WG3 Table 11.2'
                kg_co2e = round(norm_qty * ef, 4)

            # Anomaly detection
            is_anomalous = False
            anomaly_reasons = []
            if qty > 100_000:
                is_anomalous = True
                anomaly_reasons.append(f"Unusually large quantity: {qty} {unit_raw}")
            if not fuel_type:
                is_anomalous = True
                anomaly_reasons.append("Could not identify fuel type")
            if not unit_normalized and unit_raw.lower() not in UNIT_TO_LITRES:
                is_anomalous = True
                anomaly_reasons.append(f"Unrecognized unit: {unit_raw}")

            records.append({
                'scope': '1',
                'category': 'S1-STATIONARY',
                'source_row_id': po_number or f"row_{row_num}",
                'raw_quantity': qty,
                'raw_unit': unit_raw,
                'raw_date_start': posting_date,
                'raw_date_end': posting_date,
                'raw_description': material_desc or material_num,
                'raw_supplier': supplier,
                'raw_location': plant_name,
                'raw_metadata': {
                    'plant_code': plant_code,
                    'plant_name': plant_name,
                    'material_number': material_num,
                    'material_description': material_desc,
                    'movement_type': movement,
                    'cost_center': nrow.get('cost_center', ''),
                    'fuel_type_detected': fuel_type,
                    'row_number': row_num,
                },
                'normalized_quantity': norm_qty,
                'normalized_unit': norm_unit,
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
            'total_kg_co2e': round(sum(r['kg_co2e'] or 0 for r in records), 2),
        }
    }
