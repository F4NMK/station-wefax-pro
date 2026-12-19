"""Secteurs ADRASEC : département, zone tracée ou fichier GeoJSON, un ou plusieurs (2.29.0).

Audit du 19/12/2026 : le bulletin ADRASEC décrivait un cercle de 500 km autour de la station, alors que
l'ADRASEC répond pour un département (ou une zone fixée par la préfecture) et que la mer à 450 km n'a pas le
même poids que le littoral du département.

Un secteur est un ensemble de polygones (latitude, longitude). Il peut réunir plusieurs départements et des
zones tracées. Classe `Sector` : elle se comporte comme une position (lat, lon) — son centre — partout où le
logiciel attend une position, et `distance_km()` (weather/plain_language.py) mesure jusqu'à son bord (0 à
l'intérieur) au lieu de mesurer jusqu'au centre. La « marge » (km) remplace alors le rayon : une prévision à
moins de marge km du bord du secteur le concerne.

Sources :
* départements de métropole et de Corse : IGN Admin Express COG (édition 2018), via
  github.com/gregoiredavid/france-geojson, Licence ouverte Etalab ; contours simplifiés à ≈ 1 km
  (wefax_station/assets/departements.json) ;
* zone tracée : liste de sommets « lat, lon ; lat, lon ; … » saisie dans Réglages › Plan de réception, ou
  fichier GeoJSON (Polygon / MultiPolygon, coordonnées lon, lat) dessiné par exemple sur geojson.io ou uMap.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

_DEPTS = None
EARTH_KM = 6371.0


def departements():
    """{code: {"nom", "anneaux": [[[lat, lon], …], …]}} (chargé une fois)."""
    global _DEPTS
    if _DEPTS is None:
        p = Path(__file__).resolve().parent.parent / "assets" / "departements.json"
        try:
            _DEPTS = json.loads(p.read_text(encoding="utf-8")).get("departements", {})
        except (OSError, ValueError):
            _DEPTS = {}
    return _DEPTS


def find_departement(text):
    """Code d'un département d'après son numéro (« 06 », « 6 », « 2A ») ou son nom (« Alpes-Maritimes »)."""
    t = str(text or "").strip()
    d = departements()
    if not t:
        return None
    code = t.upper().zfill(2) if t.isdigit() else t.upper()
    if code in d:
        return code
    low = _fold(t)
    for c, v in d.items():
        if _fold(v["nom"]) == low:
            return c
    return None


def _fold(s):
    import unicodedata

    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode("ascii")
    return s.lower().replace("-", " ").replace("'", " ").strip()


# ------------------------------------------------------------------ géométrie
def _xy(lat, lon, lat0):
    """Projection locale (km) autour de la latitude lat0 : suffisante à l'échelle d'un département."""
    return (math.radians(lon) * EARTH_KM * math.cos(math.radians(lat0)), math.radians(lat) * EARTH_KM)


def point_in_ring(lat, lon, ring):
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        yi, xi = ring[i]
        yj, xj = ring[j]
        if (yi > lat) != (yj > lat):
            x_cross = xi + (lat - yi) * (xj - xi) / ((yj - yi) or 1e-12)
            if lon < x_cross:
                inside = not inside
        j = i
    return inside


def _seg_dist_km(p, a, b, lat0):
    px, py = _xy(p[0], p[1], lat0)
    ax, ay = _xy(a[0], a[1], lat0)
    bx, by = _xy(b[0], b[1], lat0)
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 <= 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


class Sector(tuple):
    """Secteur ADRASEC : tuple (lat, lon) du centre, plus ses polygones et son nom."""

    def __new__(cls, rings, name="", parts=()):
        rings = [[(float(a), float(b)) for a, b in r] for r in rings if len(r) >= 3]
        if not rings:
            raise ValueError("secteur vide")
        pts = [p for r in rings for p in r]
        lat = sum(p[0] for p in pts) / len(pts)
        lon = sum(p[1] for p in pts) / len(pts)
        self = super().__new__(cls, (round(lat, 4), round(lon, 4)))
        self.rings = rings
        self.name = name or "secteur"
        self.parts = list(parts) or [self.name]
        self.bbox = (min(p[0] for p in pts), max(p[0] for p in pts), min(p[1] for p in pts), max(p[1] for p in pts))
        return self

    def contains(self, lat, lon):
        la0, la1, lo0, lo1 = self.bbox
        if not (la0 <= lat <= la1 and lo0 <= lon <= lo1):
            return False
        return any(point_in_ring(lat, lon, r) for r in self.rings)

    def distance_to(self, p):
        """Distance (km) du point au secteur : 0 à l'intérieur, sinon jusqu'au bord le plus proche."""
        lat, lon = float(p[0]), float(p[1])
        if self.contains(lat, lon):
            return 0.0
        best = float("inf")
        for r in self.rings:
            for i in range(len(r)):
                best = min(best, _seg_dist_km((lat, lon), r[i - 1], r[i], (lat + r[i][0]) / 2.0))
        return best

    def extent_km(self):
        """Rayon équivalent : plus grande distance du centre à un sommet (pour ce qui ne sait faire qu'un cercle)."""
        from wefax_station.weather.plain_language import distance_km

        return max(distance_km(tuple(self), p) for r in self.rings for p in r)

    def label(self, margin_km=None):
        txt = " + ".join(self.parts)
        return txt + (f" (+ {int(margin_km)} km)" if margin_km else "")


# ------------------------------------------------------------------ construction
def parse_vertices(text):
    """« 43.5, 6.9 ; 43.9, 7.6 ; … » (lat, lon en degrés décimaux) -> [[lat, lon], …]."""
    out = []
    for chunk in str(text or "").replace("\n", ";").split(";"):
        chunk = chunk.strip()
        if not chunk:
            continue
        a, b = [float(x) for x in chunk.replace(" ", "").split(",")[:2]]
        if not (-90 <= a <= 90 and -180 <= b <= 180):
            raise ValueError(f"sommet hors limites : {chunk}")
        out.append([a, b])
    if len(out) < 3:
        raise ValueError("au moins trois sommets « lat, lon » séparés par des points-virgules")
    return out


def rings_from_geojson(data):
    """Anneaux extérieurs (lat, lon) d'un GeoJSON (FeatureCollection, Feature, Polygon, MultiPolygon)."""
    if isinstance(data, (str, Path)):
        data = json.loads(Path(data).read_text(encoding="utf-8"))
    geoms = []
    t = data.get("type")
    if t == "FeatureCollection":
        geoms = [f.get("geometry") or {} for f in data.get("features", [])]
    elif t == "Feature":
        geoms = [data.get("geometry") or {}]
    else:
        geoms = [data]
    rings = []
    for g in geoms:
        if g.get("type") == "Polygon":
            polys = [g["coordinates"]]
        elif g.get("type") == "MultiPolygon":
            polys = g["coordinates"]
        else:
            continue
        for poly in polys:
            if poly and len(poly[0]) >= 4:
                rings.append([[float(y), float(x)] for x, y, *_ in poly[0]])
    if not rings:
        raise ValueError("aucun polygone dans le fichier GeoJSON")
    return rings


def build_sector(spec):
    """Secteur d'après la configuration du plan : liste de {"type": "departement"|"zone", …}. None si vide."""
    rings, parts = [], []
    for item in spec or ():
        kind = item.get("type")
        if kind == "departement":
            code = find_departement(item.get("code"))
            d = departements().get(code) if code else None
            if d:
                rings += d["anneaux"]
                parts.append(f"{d['nom']} ({code})")
        elif kind == "zone" and item.get("anneaux"):
            rings += item["anneaux"]
            parts.append(str(item.get("nom") or "zone tracée"))
    if not rings:
        return None
    return Sector(rings, name=" + ".join(parts), parts=parts)


def sectors_by_part(spec):
    """Un Sector par élément de la configuration (bulletin : une ligne par secteur)."""
    out = []
    for item in spec or ():
        s = build_sector([item])
        if s is not None:
            out.append(s)
    return out
