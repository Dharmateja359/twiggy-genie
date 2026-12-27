"""Distance / ETA helpers.

ETA = max(prep_minutes in the order) + ceil(haversine_km / km_per_hour * 60).

Origin for the distance: the profile's saved lat/lng when present, otherwise a
deterministic city-centre estimate: the mean coordinate of that city's
restaurants in the catalogue (falls back to a static table of well-known city
centres if the catalogue has no restaurants there yet).
"""
from __future__ import annotations

import math

EARTH_RADIUS_KM = 6371.0088

# Static fallback (approximate city centres). The catalogue centroid is preferred.
STATIC_CITY_CENTRES: dict[str, tuple[float, float]] = {
    "bengaluru": (12.9716, 77.5946),
    "bangalore": (12.9716, 77.5946),
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "new delhi": (28.6139, 77.2090),
    "hyderabad": (17.3850, 78.4867),
    "chennai": (13.0827, 80.2707),
    "pune": (18.5204, 73.8567),
    "kolkata": (22.5726, 88.3639),
    "ahmedabad": (23.0225, 72.5714),
    "jaipur": (26.9124, 75.7873),
}


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dl = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def travel_minutes(km: float, kmph: float) -> int:
    if kmph <= 0:
        raise ValueError("delivery speed must be positive")
    return math.ceil(round(km / kmph * 60, 9))


def eta_minutes(max_prep: int, km: float, kmph: float) -> int:
    return int(max_prep) + travel_minutes(km, kmph)
