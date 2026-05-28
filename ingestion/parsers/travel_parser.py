"""
Corporate Travel Parser — Flights, Hotels, Ground Transport
===========================================================
Handles JSON exports from platforms like Concur, Navan, TripActions, or similar.

Why JSON file upload over live API:
  - Real Concur API requires OAuth 2.0 + company admin provisioning — not available day-1
  - In practice, IT exports a JSON/CSV batch nightly and drops it somewhere
  - Navan's export schema (trip reports) is close to what we simulate here
  - File upload simulates the extraction step an IT team would actually run

Key challenges handled here:
  - Distance not always given — we compute from airport codes (haversine formula)
  - Different trip types have different emission factors (short vs long haul)
  - Hotel stays: emission factor per room-night, not per km
  - Same trip ID may have multiple legs (outbound + return) — we handle each leg separately
  - Currency amounts are irrelevant for emissions but preserved for analyst context
  - Carbon class matters for flights (business class ≈ 3x economy) — we capture it
"""

import json
import logging
import math
from datetime import datetime, date
from typing import Optional

logger = logging.getLogger(__name__)

# Airport coordinates for distance computation (subset — real deployment uses a full DB)
# (lat, lon) in decimal degrees
AIRPORT_COORDS = {
    'BLR': (13.1986, 77.7066), 'DEL': (28.5562, 77.1000), 'BOM': (19.0896, 72.8656),
    'MAA': (12.9900, 80.1693), 'HYD': (17.2403, 78.4294), 'CCU': (22.6547, 88.4467),
    'LHR': (51.4700, -0.4543), 'LGW': (51.1537, -0.1821), 'MAN': (53.3537, -2.2750),
    'CDG': (49.0097, 2.5478), 'FRA': (50.0379, 8.5622), 'AMS': (52.3086, 4.7639),
    'JFK': (40.6413, -73.7781), 'LAX': (33.9425, -118.4081), 'ORD': (41.9742, -87.9073),
    'SFO': (37.6213, -122.3790), 'IAH': (29.9902, -95.3368), 'DFW': (32.8998, -97.0403),
    'DXB': (25.2532, 55.3657), 'SIN': (1.3644, 103.9915), 'HKG': (22.3080, 113.9185),
    'NRT': (35.7720, 140.3929), 'SYD': (33.9399, 151.1753), 'MEL': (-37.6690, 144.8410),
}

TRIP_TYPE_MAP = {
    'flight': 'FLIGHT', 'air': 'FLIGHT', 'airline': 'FLIGHT', 'airfare': 'FLIGHT',
    'hotel': 'HOTEL', 'accommodation': 'HOTEL', 'lodging': 'HOTEL',
    'train': 'RAIL', 'rail': 'RAIL', 'railway': 'RAIL',
    'car': 'CAR_RENTAL', 'car rental': 'CAR_RENTAL', 'rental car': 'CAR_RENTAL',
    'taxi': 'TAXI', 'cab': 'TAXI', 'rideshare': 'TAXI', 'uber': 'TAXI', 'lyft': 'TAXI',
    'ground': 'TAXI', 'ground transport': 'TAXI',
}

# Cabin class multipliers (relative to economy)
CABIN_MULTIPLIERS = {
    'economy': 1.0, 'eco': 1.0, 'y': 1.0,
    'premium economy': 1.6, 'premium_economy': 1.6, 'w': 1.6,
    'business': 2.9, 'biz': 2.9, 'j': 2.9, 'c': 2.9,
    'first': 4.0, 'f': 4.0, 'first class': 4.0,
}


def haversine_km(coord1: tuple, coord2: tuple) -> float:
    """Great-circle distance between two (lat, lon) pairs in km."""
    R = 6371.0
    lat1, lon1 = math.radians(coord1[0]), math.radians(coord1[1])
    lat2, lon2 = math.radians(coord2[0]), math.radians(coord2[1])
    dlat, dlon = lat2 - lat1, lon2 - lon1
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return R * 2 * math.asin(math.sqrt(a))


def get_flight_distance(origin: str, destination: str) -> Optional[float]:
    """Compute flight distance from IATA codes. Returns km or None."""
    o = origin.upper().strip()
    d = destination.upper().strip()
    if o in AIRPORT_COORDS and d in AIRPORT_COORDS:
        return round(haversine_km(AIRPORT_COORDS[o], AIRPORT_COORDS[d]), 1)
    return None


def get_flight_ef(distance_km: float) -> tuple[float, str]:
    """Return emission factor (kg CO2e/km/passenger) by flight distance."""
    from django.conf import settings
    if distance_km < 1000:
        return settings.EMISSION_FACTORS['FLIGHT_SHORT'], 'IPCC AR6 short-haul (<1000km)'
    else:
        return settings.EMISSION_FACTORS['FLIGHT_LONG'], 'IPCC AR6 long-haul (>1000km)'


def parse_date(raw) -> Optional[date]:
    if not raw:
        return None
    if isinstance(raw, date):
        return raw
    raw = str(raw).strip()
    for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%m/%d/%Y', '%Y-%m-%dT%H:%M:%S', '%Y-%m-%dT%H:%M:%SZ'):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def normalize_trip_type(raw: str) -> str:
    clean = raw.lower().strip()
    for k, v in TRIP_TYPE_MAP.items():
        if k in clean:
            return v
    return 'UNKNOWN'


def parse_travel_json(file_content: str, filename: str = '') -> dict:
    """
    Parse a Concur/Navan-style JSON export.
    Expected structure: a list of trip records (or a dict with a 'trips' key).
    Each record has traveler info, trip type, origin/destination, dates, amounts.
    """
    records = []
    errors = []
    warnings = []

    try:
        data = json.loads(file_content)
    except json.JSONDecodeError as e:
        return {'records': [], 'errors': [f"Invalid JSON: {e}"], 'warnings': [], 'stats': {}}

    # Handle both list and dict with trips key
    if isinstance(data, dict):
        trips = data.get('trips') or data.get('records') or data.get('data') or []
        if not trips:
            # Maybe it's a single trip
            trips = [data]
    elif isinstance(data, list):
        trips = data
    else:
        return {'records': [], 'errors': ['JSON must be a list of trips or a dict with a "trips" key'],
                'warnings': [], 'stats': {}}

    for idx, trip in enumerate(trips):
        try:
            if not isinstance(trip, dict):
                errors.append(f"Item {idx}: Expected object, got {type(trip).__name__}")
                continue

            trip_id = str(trip.get('trip_id') or trip.get('id') or trip.get('expense_id') or f"row_{idx+1}")
            traveler_id = str(trip.get('traveler_id') or trip.get('employee_id') or trip.get('user_id') or '')
            trip_type_raw = str(trip.get('trip_type') or trip.get('type') or trip.get('category') or 'unknown')
            trip_type = normalize_trip_type(trip_type_raw)

            start_date = parse_date(trip.get('start_date') or trip.get('departure_date') or trip.get('date'))
            end_date = parse_date(trip.get('end_date') or trip.get('return_date') or trip.get('check_out'))
            origin = str(trip.get('origin') or trip.get('from') or trip.get('departure_airport') or '').upper()
            destination = str(trip.get('destination') or trip.get('to') or trip.get('arrival_airport') or '').upper()
            vendor = str(trip.get('vendor') or trip.get('carrier') or trip.get('hotel_name') or trip.get('airline') or '')
            amount = trip.get('amount') or trip.get('cost') or trip.get('total_amount')
            currency = str(trip.get('currency') or 'USD')
            cabin_class = str(trip.get('cabin_class') or trip.get('class') or 'economy').lower()
            nights = trip.get('nights') or trip.get('hotel_nights')
            distance_km_given = trip.get('distance_km') or trip.get('distance')

            from django.conf import settings

            ef = None
            ef_source = ''
            kg_co2e = None
            normalized_quantity = None
            normalized_unit = ''
            is_anomalous = False
            anomaly_reasons = []

            if trip_type == 'FLIGHT':
                # Distance: use given, else compute from IATA codes
                dist = None
                if distance_km_given:
                    try:
                        dist = float(distance_km_given)
                    except (ValueError, TypeError):
                        pass
                if dist is None and origin and destination:
                    dist = get_flight_distance(origin, destination)
                    if dist is None:
                        is_anomalous = True
                        anomaly_reasons.append(
                            f"Could not find airport coords for {origin} or {destination} — distance unknown"
                        )
                if dist is not None:
                    cabin_mult = CABIN_MULTIPLIERS.get(cabin_class, 1.0)
                    ef, ef_source = get_flight_ef(dist)
                    ef_adjusted = ef * cabin_mult
                    kg_co2e = round(dist * ef_adjusted, 4)
                    if cabin_mult != 1.0:
                        ef_source += f" × {cabin_mult} {cabin_class} cabin multiplier"
                    normalized_quantity = dist
                    normalized_unit = 'km'
                else:
                    is_anomalous = True
                    anomaly_reasons.append("Flight distance unknown — cannot compute emissions")

            elif trip_type == 'HOTEL':
                n = None
                if nights:
                    try:
                        n = float(nights)
                    except (ValueError, TypeError):
                        pass
                if n is None and start_date and end_date:
                    n = (end_date - start_date).days
                if n and n > 0:
                    ef = settings.EMISSION_FACTORS['HOTEL_NIGHT']
                    ef_source = 'IPCC AR6 / HCMI hotel carbon benchmark'
                    kg_co2e = round(n * ef, 4)
                    normalized_quantity = n
                    normalized_unit = 'nights'
                else:
                    is_anomalous = True
                    anomaly_reasons.append("Hotel nights unknown — cannot compute emissions")

            elif trip_type == 'RAIL':
                dist = float(distance_km_given) if distance_km_given else None
                if dist:
                    ef = settings.EMISSION_FACTORS['RAIL']
                    ef_source = 'IPCC AR6 Annex II Table A.III.3'
                    kg_co2e = round(dist * ef, 4)
                    normalized_quantity = dist
                    normalized_unit = 'km'
                else:
                    is_anomalous = True
                    anomaly_reasons.append("Rail distance not provided")

            elif trip_type in ('TAXI', 'CAR_RENTAL'):
                dist = float(distance_km_given) if distance_km_given else None
                if dist:
                    ef_key = 'TAXI' if trip_type == 'TAXI' else 'CAR_RENTAL'
                    ef = settings.EMISSION_FACTORS[ef_key]
                    ef_source = 'IPCC AR6 / BEIS 2024 transport factors'
                    kg_co2e = round(dist * ef, 4)
                    normalized_quantity = dist
                    normalized_unit = 'km'
                else:
                    warnings.append(f"Trip {trip_id}: No distance for ground transport — emissions not computed")

            else:
                is_anomalous = True
                anomaly_reasons.append(f"Unknown trip type: {trip_type_raw}")

            # Anomaly: implausibly large emission
            if kg_co2e and kg_co2e > 50_000:
                is_anomalous = True
                anomaly_reasons.append(f"Very high emissions {kg_co2e} kg CO2e — verify data")

            records.append({
                'scope': '3',
                'category': 'S3-C6',
                'source_row_id': trip_id,
                'raw_quantity': float(distance_km_given) if distance_km_given else (
                    float(nights) if nights and trip_type == 'HOTEL' else None),
                'raw_unit': 'km' if trip_type != 'HOTEL' else 'nights',
                'raw_date_start': start_date,
                'raw_date_end': end_date,
                'raw_description': f"{trip_type} — {origin}→{destination}" if origin else f"{trip_type} — {vendor}",
                'raw_supplier': vendor,
                'raw_location': f"{origin}→{destination}" if origin and destination else destination or origin,
                'raw_metadata': {
                    'trip_id': trip_id,
                    'traveler_id': traveler_id,
                    'trip_type': trip_type,
                    'origin_iata': origin,
                    'destination_iata': destination,
                    'cabin_class': cabin_class,
                    'vendor': vendor,
                    'amount': amount,
                    'currency': currency,
                    'nights': nights,
                    'distance_km_given': distance_km_given,
                    'distance_km_computed': normalized_quantity if trip_type == 'FLIGHT' else None,
                },
                'normalized_quantity': normalized_quantity,
                'normalized_unit': normalized_unit,
                'emission_factor': ef,
                'emission_factor_source': ef_source,
                'kg_co2e': kg_co2e,
                'is_anomalous': is_anomalous,
                'anomaly_reason': '; '.join(anomaly_reasons),
            })

        except Exception as e:
            errors.append(f"Trip {idx}: Unexpected error — {str(e)}")

    return {
        'records': records,
        'errors': errors,
        'warnings': warnings,
        'stats': {
            'rows_parsed': len(records),
            'errors': len(errors),
            'warnings': len(warnings),
            'anomalous': sum(1 for r in records if r['is_anomalous']),
            'flights': sum(1 for r in records if r['raw_metadata'].get('trip_type') == 'FLIGHT'),
            'hotels': sum(1 for r in records if r['raw_metadata'].get('trip_type') == 'HOTEL'),
            'ground': sum(1 for r in records if r['raw_metadata'].get('trip_type') in ('TAXI', 'CAR_RENTAL', 'RAIL')),
            'total_kg_co2e': round(sum(r['kg_co2e'] or 0 for r in records), 2),
        }
    }
