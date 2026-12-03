"""Position de la station : locator Maidenhead <-> latitude / longitude, saisie libre.

2.22.1 — l'application n'a plus de position par défaut cachée : tant que l'opérateur n'a pas indiqué où il est
(ou la zone qu'il doit couvrir), les prévisions « chez vous » ne sont pas calculées et l'écran le dit.
"""

import re


def maidenhead(lat, lon, chars=6):
    """Locator Maidenhead (4, 6 ou 8 caractères) d'une position."""
    lon = min(179.999999, max(-180.0, float(lon))) + 180.0
    lat = min(89.999999, max(-90.0, float(lat))) + 90.0
    s = chr(ord("A") + int(lon // 20)) + chr(ord("A") + int(lat // 10))
    s += str(int((lon % 20) // 2)) + str(int(lat % 10))
    if chars >= 6:
        s += chr(ord("a") + int((lon % 2) * 12)) + chr(ord("a") + int((lat % 1) * 24))
    if chars >= 8:
        s += str(int(((lon % 2) * 12 % 1) * 10)) + str(int(((lat % 1) * 24 % 1) * 10))
    return s


_LOC = re.compile(r"^[A-R]{2}(\d{2}([A-X]{2}(\d{2})?)?)?$")


def is_locator(text):
    return bool(_LOC.match((text or "").strip().upper())) and len((text or "").strip()) >= 4


def locator_to_latlon(loc):
    """Centre du carré désigné par un locator de 4, 6 ou 8 caractères ; ValueError sinon."""
    t = (loc or "").strip().upper()
    if not is_locator(t):
        raise ValueError("Locator attendu : 2 lettres, 2 chiffres, puis éventuellement 2 lettres (ex. JN33 ou JN33AN)")
    lon = (ord(t[0]) - 65) * 20.0 - 180.0
    lat = (ord(t[1]) - 65) * 10.0 - 90.0
    lon += int(t[2]) * 2.0
    lat += int(t[3]) * 1.0
    w_lon, w_lat = 2.0, 1.0
    if len(t) >= 6:
        lon += (ord(t[4]) - 65) * (2.0 / 24)
        lat += (ord(t[5]) - 65) * (1.0 / 24)
        w_lon, w_lat = 2.0 / 24, 1.0 / 24
    if len(t) >= 8:
        lon += int(t[6]) * (2.0 / 240)
        lat += int(t[7]) * (1.0 / 240)
        w_lon, w_lat = 2.0 / 240, 1.0 / 240
    return round(lat + w_lat / 2, 4), round(lon + w_lon / 2, 4)


def parse_position(lat_text="", lon_text="", locator=""):
    """Saisie de l'opérateur -> (lat, lon) ou None si rien n'est saisi ; ValueError si la saisie est fausse.

    Le locator l'emporte s'il est rempli. Latitude / longitude : décimales avec point ou virgule, longitude
    négative à l'ouest (ou suffixe O / W).
    """
    loc = (locator or "").strip()
    if loc:
        return locator_to_latlon(loc)
    a, b = (lat_text or "").strip(), (lon_text or "").strip()
    if not a and not b:
        return None
    if not a or not b:
        raise ValueError("Indiquez la latitude ET la longitude (ou seulement un locator)")

    def num(s, pos, neg):
        s = s.upper().replace("°", "").replace(",", ".").strip()
        sign = 1.0
        if s and s[-1] in pos + neg:
            sign = -1.0 if s[-1] in neg else 1.0
            s = s[:-1].strip()
        return sign * float(s)

    try:
        lat, lon = num(a, "N", "S"), num(b, "E", "OW")
    except ValueError:
        raise ValueError("Latitude et longitude doivent être des nombres (ex. 48,39 et -4,49)") from None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("Latitude entre -90 et 90, longitude entre -180 et 180")
    return round(lat, 4), round(lon, 4)


UNSET_TEXT = ("Position de la station non renseignée : le temps « chez vous » n'est pas calculé. "
              "Indiquez-la une fois dans Réglages › Plan de réception (locator ou latitude / longitude, "
              "et le rayon de la zone à couvrir).")
