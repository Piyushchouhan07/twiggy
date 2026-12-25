from __future__ import annotations

import math

CITY_CENTERS: dict[str, tuple[float, float]] = {
    "Bengaluru": (12.96801, 77.58710),
    "Chennai": (13.06893, 80.27467),
    "Delhi": (28.62248, 77.21457),
    "Hyderabad": (17.38923, 78.48036),
    "Mumbai": (19.05897, 72.87822),
    "Pune": (18.51159, 73.87447),
}

DEFAULT_CITY_ADDRESSES: dict[str, str] = {
    "Bengaluru": "100 Feet Road, Indiranagar, Bengaluru 560038",
    "Chennai": "T. Nagar, Anna Salai, Chennai 600017",
    "Delhi": "Connaught Place, Inner Circle, New Delhi 110001",
    "Hyderabad": "Road No. 12, Banjara Hills, Hyderabad 500034",
    "Mumbai": "Linking Road, Bandra West, Mumbai 400050",
    "Pune": "Lane 6, Koregaon Park, Pune 411001",
}

CITY_ALIASES: dict[str, str] = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "chennai": "Chennai",
    "madras": "Chennai",
    "delhi": "Delhi",
    "new delhi": "Delhi",
    "ncr": "Delhi",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "pune": "Pune",
}


def normalize_city(city: str | None) -> str:
    if not city:
        return "Bengaluru"
    key = city.strip().lower()
    return CITY_ALIASES.get(key, city.strip().title())


def city_coords(city: str | None) -> tuple[float, float]:
    normalized = normalize_city(city)
    return CITY_CENTERS.get(normalized, CITY_CENTERS["Bengaluru"])


def default_address_for_city(city: str | None) -> str:
    normalized = normalize_city(city)
    return DEFAULT_CITY_ADDRESSES.get(normalized, f"Central Hub, {normalized}")


def address_coords(address: str | None, city: str | None) -> tuple[float, float]:
    """
    Lightweight locality lookup within supported cities (no external geocoding API).
    Falls back to the city center when a specific locality is not matched.
    """
    normalized = normalize_city(city)
    addr = (address or "").lower()
    localities: dict[str, dict[str, tuple[float, float]]] = {
        "Bengaluru": {
            "indiranagar": (12.9784, 77.6408),
            "koramangala": (12.9352, 77.6245),
            "whitefield": (12.9698, 77.7500),
            "jayanagar": (12.9308, 77.5838),
            "mg road": (12.9756, 77.6066),
        },
        "Mumbai": {
            "bandra": (19.0596, 72.8295),
            "andheri": (19.1136, 72.8697),
            "colaba": (18.9067, 72.8147),
            "powai": (19.1176, 72.9060),
        },
        "Delhi": {
            "connaught": (28.6315, 77.2167),
            "hauz khas": (28.5494, 77.2001),
            "saket": (28.5245, 77.2066),
            "dwarka": (28.5921, 77.0460),
        },
        "Hyderabad": {
            "banjara": (17.4156, 78.4347),
            "jubilee": (17.4326, 78.4071),
            "madhapur": (17.4486, 78.3908),
            "gachibowli": (17.4401, 78.3489),
        },
        "Chennai": {
            "t. nagar": (13.0418, 80.2341),
            "t nagar": (13.0418, 80.2341),
            "adyar": (13.0012, 80.2565),
            "anna nagar": (13.0850, 80.2101),
            "velachery": (12.9815, 80.2180),
        },
        "Pune": {
            "koregaon": (18.5362, 73.8940),
            "hinjewadi": (18.5913, 73.7389),
            "kothrud": (18.5074, 73.8077),
            "viman nagar": (18.5679, 73.9143),
        },
    }
    for kw, coords in localities.get(normalized, {}).items():
        if kw in addr:
            return coords
    return city_coords(normalized)


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Straight-line (great-circle) Haversine distance in km; not road-routing distance."""
    r = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def travel_minutes(distance_km: float) -> int:
    # Straight-line distance-based travel time estimate (~3.2 min/km + 3 min pickup buffer); no road-routing API
    return max(4, round(distance_km * 3.2 + 3))


def estimate_eta(prep_minutes: int, user_lat: float, user_lng: float, rest_lat: float, rest_lng: float) -> tuple[float, int]:
    dist = round(haversine_km(user_lat, user_lng, rest_lat, rest_lng), 2)
    # Cross-city orders shouldn't pretend to be 15 mins; cap display realistically
    eta = prep_minutes + travel_minutes(dist)
    return dist, eta
