"""A coarse region for "recent logins" (design SEC-15, Q-S5). Pure, offline.

The phone sends a 5-character geohash, never a city (ADR-0052 §2). The bank turns it into
a Brazilian state (UF) by the nearest state capital, with this fixed table: no external
geocoding, and only the state is kept (never the geohash or a coordinate). Outside Brazil,
or with no fix, there is no region.
"""

import math

from bank_sim.domain.app_signals import GEOHASH_ALPHABET

#: State capitals (public geographic facts): UF, state name, latitude, longitude.
CAPITALS: tuple[tuple[str, str, float, float], ...] = (
    ("AC", "Acre", -9.97, -67.81),
    ("AL", "Alagoas", -9.67, -35.74),
    ("AP", "Amapá", 0.03, -51.07),
    ("AM", "Amazonas", -3.12, -60.02),
    ("BA", "Bahia", -12.97, -38.50),
    ("CE", "Ceará", -3.73, -38.52),
    ("DF", "Distrito Federal", -15.79, -47.88),
    ("ES", "Espírito Santo", -20.32, -40.34),
    ("GO", "Goiás", -16.69, -49.26),
    ("MA", "Maranhão", -2.53, -44.30),
    ("MT", "Mato Grosso", -15.60, -56.10),
    ("MS", "Mato Grosso do Sul", -20.47, -54.62),
    ("MG", "Minas Gerais", -19.92, -43.94),
    ("PA", "Pará", -1.46, -48.49),
    ("PB", "Paraíba", -7.12, -34.86),
    ("PR", "Paraná", -25.43, -49.27),
    ("PE", "Pernambuco", -8.05, -34.88),
    ("PI", "Piauí", -5.09, -42.80),
    ("RJ", "Rio de Janeiro", -22.91, -43.17),
    ("RN", "Rio Grande do Norte", -5.79, -35.21),
    ("RS", "Rio Grande do Sul", -30.03, -51.23),
    ("RO", "Rondônia", -8.76, -63.90),
    ("RR", "Roraima", 2.82, -60.67),
    ("SC", "Santa Catarina", -27.60, -48.55),
    ("SP", "São Paulo", -23.55, -46.63),
    ("SE", "Sergipe", -10.91, -37.07),
    ("TO", "Tocantins", -10.18, -48.33),
)
#: Farther than this from every capital: no region (outside Brazil, or the sea).
MAX_DISTANCE_KM = 600.0


def geohash_center(geohash: str) -> tuple[float, float]:
    lat_low, lat_high, lon_low, lon_high = -90.0, 90.0, -180.0, 180.0
    even = True
    for char in geohash:
        index = GEOHASH_ALPHABET.index(char)
        for shift in range(4, -1, -1):
            bit = (index >> shift) & 1
            if even:
                mid = (lon_low + lon_high) / 2
                lon_low, lon_high = (mid, lon_high) if bit else (lon_low, mid)
            else:
                mid = (lat_low + lat_high) / 2
                lat_low, lat_high = (mid, lat_high) if bit else (lat_low, mid)
            even = not even
    return (lat_low + lat_high) / 2, (lon_low + lon_high) / 2


def _km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(a))


def region_for(geohash: str | None) -> str | None:
    """The state's name for a geohash, or ``None``."""
    if geohash is None:
        return None
    lat, lon = geohash_center(geohash)
    distance, name = min((_km(lat, lon, c[2], c[3]), c[1]) for c in CAPITALS)
    return name if distance <= MAX_DISTANCE_KM else None
