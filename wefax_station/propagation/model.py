"""Modèle de propagation HF par réflexion sur la couche F2, pour un trajet émetteur → opérateur (2.26.0).

But : dire, sans mesure, quelles fréquences d'un émetteur passent à une heure donnée, à partir de la
position de l'opérateur, de la date et de l'heure (hauteur du soleil au milieu du trajet), du cycle solaire
et de l'agitation géomagnétique. Les mesures (ionosondes, réceptions) corrigent ensuite cette estimation
(voir advisor.py). Modèle volontairement simple, réglé pour l'Europe aux latitudes moyennes :

* foF2 (fréquence critique de la couche F2) au milieu du trajet : niveau de nuit et niveau de midi fonction
  du nombre de taches solaires R, avec l'anomalie d'hiver des latitudes moyennes (midi plus haut l'hiver,
  nuits plus basses), passage de l'un à l'autre selon la hauteur du soleil (l'ionosphère suit le soleil
  avec environ 1 h de retard). Ordres de grandeur, R ≈ 70, décembre, 48° N : fin de nuit 3,2 MHz, midi 7,4 MHz
  (ionosondes de Dourbes et Juliusruh le 11/12/2026 à 13 h UTC : 7,35 et 7,75 MHz).
* MUF du trajet = foF2 × sécante de l'angle d'incidence sur la couche (géométrie sphérique, un bond, couche
  à 260 km le jour, 320 km la nuit). FOT (fréquence optimale) = 0,85 × MUF.
* absorption dans la couche D (formule de George et Bradley, celle des prévisions de l'UIT) : forte le jour
  sur les fréquences basses (3,8 MHz à midi sur 1 200 km : ≈ 20 dB), nulle la nuit.
* orage géomagnétique (Kp ≥ 5) : foF2 abaissé.

Score d'une fréquence (dB, relatif : sert à comparer les fréquences entre elles) : − absorption
+ 10·log10(probabilité que la fréquence soit sous la MUF du jour, la MUF réelle variant d'environ ±15 % d'un jour
à l'autre autour de la médiane) + terme de bruit (plus de bruit radioélectrique aux basses fréquences).
Aucune dépendance à l'interface ; tout est en fonctions pures.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

R_E = 6371.0
FH_MHZ = 1.3  # gyrofréquence électronique (absorption)
H_D_KM = 100.0

# Émetteurs (positions approchées des centres d'émission ; quelques km n'ont aucun effet sur le résultat)
SITES = {
    "DWD": (53.67, 9.81, "Pinneberg"),
    "DWD_RTTY": (53.67, 9.81, "Pinneberg"),
    "GYA": (51.63, -0.42, "Northwood"),
    "ATH": (37.97, 23.73, "Athènes"),
}


# ----------------------------------------------------------------------------- soleil
def solar_declination_deg(when):
    when = when.astimezone(timezone.utc)
    g = 2.0 * math.pi / 365.0 * (when.timetuple().tm_yday - 1 + (when.hour - 12.0) / 24.0)
    return math.degrees(0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
                        + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))


def solar_zenith_deg(lat, lon, when):
    """Distance zénithale du soleil (degrés), algorithme de la NOAA (précision ≈ 0,1°, largement suffisante)."""
    when = when.astimezone(timezone.utc)
    doy = when.timetuple().tm_yday
    hour = when.hour + when.minute / 60.0 + when.second / 3600.0
    g = 2.0 * math.pi / 365.0 * (doy - 1 + (hour - 12.0) / 24.0)
    eqt = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g) - 0.014615 * math.cos(2 * g)
                    - 0.040849 * math.sin(2 * g))
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
            + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    tst = hour * 60.0 + eqt + 4.0 * lon
    ha = math.radians(tst / 4.0 - 180.0)
    la = math.radians(lat)
    c = math.sin(la) * math.sin(decl) + math.cos(la) * math.cos(decl) * math.cos(ha)
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


# ----------------------------------------------------------------------------- géométrie
def great_circle(lat1, lon1, lat2, lon2):
    """(distance en km, latitude et longitude du milieu du trajet)."""
    p1, l1, p2, l2 = map(math.radians, (lat1, lon1, lat2, lon2))
    d = 2 * math.asin(math.sqrt(math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin((l2 - l1) / 2) ** 2))
    bx = math.cos(p2) * math.cos(l2 - l1)
    by = math.cos(p2) * math.sin(l2 - l1)
    pm = math.atan2(math.sin(p1) + math.sin(p2), math.sqrt((math.cos(p1) + bx) ** 2 + by ** 2))
    lm = l1 + math.atan2(by, math.cos(p1) + bx)
    return R_E * d, math.degrees(pm), (math.degrees(lm) + 540.0) % 360.0 - 180.0


def hops(distance_km):
    """Nombre de bonds F2 (un bond porte jusqu'à ≈ 3 500 km)."""
    return max(1, int(math.ceil(distance_km / 3500.0)))


def elevation_deg(distance_km, h_km):
    """Angle de départ (au-dessus de l'horizon) pour un bond de longueur distance_km sur une couche à h_km."""
    th = distance_km / (2.0 * R_E)
    return math.degrees(math.atan2(math.cos(th) - R_E / (R_E + h_km), math.sin(th)))


def sec_incidence(distance_km, h_km, h_cross=None):
    """Sécante de l'angle d'incidence, pour un bond de distance_km réfléchi par une couche à h_km, à la
    traversée de l'altitude h_cross (par défaut la couche elle-même ; 100 km pour l'absorption en couche D)."""
    el = math.radians(max(1.0, elevation_deg(distance_km, h_km)))
    s = R_E * math.cos(el) / (R_E + (h_km if h_cross is None else h_cross))
    return 1.0 / math.sqrt(max(1e-6, 1.0 - s * s))


# ----------------------------------------------------------------------------- ionosphère
def season_factor(when, lat):
    """+1 au cœur de l'hiver local, −1 au cœur de l'été (hémisphère nord : solstice du 21/12)."""
    doy = when.timetuple().tm_yday
    w = math.cos(2.0 * math.pi * (doy - 355) / 365.25)
    return w if lat >= 0 else -w


NIGHT_DECAY_H = 3.0  # après le coucher du soleil, la couche F2 se vide en quelques heures, pas d'un coup


def day_weight(lat, lon, when):
    """0 la nuit, 1 en plein jour. Montée avec ≈ 1 h de retard sur le soleil ; descente lente le soir
    (constante de 3 h) : la fréquence critique reste haute en début de nuit (DDK3 7 880 kHz reçu chez F4NMK
    à 18:00 et 19:15 UTC le 11/12, plus à 22:00)."""
    best = 0.0
    for k in range(0, 19):  # 0 à 6 h en arrière, par pas de 20 min
        dt = k / 3.0
        w = _instant_weight(lat, lon, when - timedelta(hours=dt))
        best = max(best, w * math.exp(-dt / NIGHT_DECAY_H) if dt > 1.0 else w)
        if best >= 0.999:
            break
    return best


def _instant_weight(lat, lon, when):
    t = when - timedelta(minutes=60)
    z = solar_zenith_deg(lat, lon, t)
    # 0 quand le soleil est à 98° du zénith (il éclaire la couche F avant le sol), 1 à son passage au
    # méridien du jour (le niveau de midi tient déjà compte de la saison)
    z_noon = abs(lat - solar_declination_deg(t))
    c = math.cos(math.radians(min(z, 98.0)))
    c0 = math.cos(math.radians(98.0))
    cmax = math.cos(math.radians(min(z_noon, 97.0)))
    return max(0.0, min(1.0, ((c - c0) / max(1e-3, cmax - c0)) ** 0.7))


def fof2_mhz(lat, lon, when, ssn, kp=2.0):
    """foF2 médian estimé (MHz) au point (lat, lon), à l'instant `when`."""
    r = max(0.0, min(220.0, float(ssn)))
    wf = season_factor(when, lat)
    k = 0.5 * (1.0 + wf)  # 1 en hiver, 0 en été
    noon = k * (4.3 + 0.045 * r) + (1.0 - k) * (4.9 + 0.026 * r)
    night = k * (2.3 + 0.014 * r) + (1.0 - k) * (3.0 + 0.017 * r)
    # latitudes plus basses : foF2 plus élevé (crête équatoriale lointaine, soleil plus haut)
    lat_corr = 1.0 + 0.008 * max(-15.0, min(15.0, 48.0 - abs(lat)))
    f = (night + (noon - night) * day_weight(lat, lon, when)) * lat_corr
    if kp >= 5.0:  # orage géomagnétique : phase négative, surtout la nuit
        f *= 1.0 - 0.05 * min(4.0, kp - 4.0)
    return f


def layer_height_km(lat, lon, when):
    return 320.0 - 60.0 * day_weight(lat, lon, when)


def d_absorption_db(freq_mhz, zenith_deg, ssn, sec_i):
    """Absorption non déviante dans la couche D (George et Bradley), pour un bond (montée + descente)."""
    if zenith_deg >= 102.0:
        return 0.0
    i = (1.0 + 0.0037 * max(0.0, ssn)) * max(0.0, math.cos(math.radians(0.881 * zenith_deg))) ** 1.3
    return 677.2 * sec_i * i / ((freq_mhz + FH_MHZ) ** 1.98 + 10.2)


def path_forecast(tx, rx, freq_mhz, when, ssn, kp=2.0, fof2_ratio=1.0):
    """Prévision d'une fréquence sur le trajet tx → rx (tuples lat, lon). Renvoie un dict :
    distance_km, muf, fot, fof2, absorption_db, p_open (probabilité que la fréquence passe), score_db, verdict."""
    dist, mlat, mlon = great_circle(tx[0], tx[1], rx[0], rx[1])
    n = hops(dist)
    hop = dist / n
    fo = fof2_mhz(mlat, mlon, when, ssn, kp) * float(fof2_ratio)
    h = layer_height_km(mlat, mlon, when)
    muf = fo * sec_incidence(hop, h)
    fot = 0.85 * muf
    # absorption : couche D traversée deux fois par bond, sous l'éclairement du milieu du trajet
    z = solar_zenith_deg(mlat, mlon, when)
    absorb = n * d_absorption_db(freq_mhz, z, ssn, sec_incidence(hop, h, H_D_KM))
    # LUF « pratique » : fréquence sous laquelle l'absorption dépasse 10 dB (affichage)
    lo, hi = 0.5, 40.0
    sec_d = sec_incidence(hop, h, H_D_KM)
    if n * d_absorption_db(lo, z, ssn, sec_d) <= 10.0:
        luf = 0.0
    else:
        for _ in range(30):
            mid = 0.5 * (lo + hi)
            if n * d_absorption_db(mid, z, ssn, sec_d) > 10.0:
                lo = mid
            else:
                hi = mid
        luf = hi
    # MUF du jour réel : médiane ± ≈ 15 % (écart-type), loi logistique équivalente
    s = 0.15 * muf / 1.7
    x = (muf - freq_mhz) / max(0.05, s)
    p_open = 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, x))))
    # bruit radioélectrique (artificiel et atmosphérique) plus fort aux basses fréquences : à propagation égale,
    # la fréquence haute donne une meilleure carte (UIT-R P.372 : ≈ −28 dB/décade, en partie compensés par la
    # perte de trajet qui croît avec la fréquence ; ≈ 12 dB/décade retenus)
    noise = 12.0 * math.log10(freq_mhz / 10.0)
    score = -absorb + 10.0 * math.log10(max(1e-3, p_open)) + noise
    if p_open < 0.2:
        verdict = "fermée (au-dessus de la MUF)"
    elif absorb > 15.0:
        verdict = "très absorbée (jour)"
    elif p_open < 0.6:
        verdict = "incertaine (près de la MUF)"
    elif absorb > 8.0:
        verdict = "absorbée"
    else:
        verdict = "ouverte"
    return {
        "distance_km": dist, "muf": muf, "fot": fot, "fof2": fo, "absorption_db": absorb, "noise_db": noise, "luf": luf,
        "p_open": p_open, "score_db": score, "verdict": verdict, "hops": n, "zenith_mid": z,
    }


def utc_now():
    return datetime.now(timezone.utc)
