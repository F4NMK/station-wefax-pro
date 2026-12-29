"""Bulletin ADRASEC : rubriques propres au secteur de l'opérateur (2.29.0).

Audit du 19/12/2026 : le bulletin ADRASEC n'était qu'un bulletin marin autour d'un cercle de 500 km. Ce module
ajoute, sans interface :

* la vigilance officielle recopiée par l'opérateur (jamais calculée par le logiciel) ;
* une ligne par secteur quand plusieurs secteurs sont délimités (départements, zones tracées) ;
* « À TERRE » : station météo de l'opérateur, observations saisies, champs « terre » du dernier GRIB reçu par
  Winlink (rafales, pluie, instabilité orageuse) ;
* une synthèse par échéance : 0-6 h (situation et prévision 3-6 h), 6-24 h et 1 à 3 jours (prévisions par
  points reçues), chacune avec sa source ;
* le message Winlink prêt à envoyer (texte court, taille estimée en HF et en VHF).

Les faits reçus et les estimations restent séparés, comme dans le reste du bulletin.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from wefax_station.weather.plain_language import LEVELS, _ORDER, interpret, worst_level

VIG_LEVEL = {"Verte": "VERT", "Jaune": "JAUNE", "Orange": "ORANGE", "Rouge": "ROUGE"}


def vigilance_lines(vig):
    if not vig:
        return []
    col = vig.get("couleur", "")
    txt = f"VIGILANCE OFFICIELLE EN COURS (recopiée par l'opérateur) : {col.upper()}"
    if vig.get("phenomenes"):
        txt += f" — {vig['phenomenes']}"
    if vig.get("source"):
        txt += f" ({vig['source']})"
    L = [txt]
    if vig.get("fin_txt"):
        L.append(f"   Valable jusqu'au {vig['fin_txt']} ; après, elle n'est plus reprise dans les bulletins.")
    return L + ["   Seule la vigilance officielle fait foi ; les niveaux ci-dessous sont des repères calculés.", ""]


def sector_lines(points, areas, sectors, margin_km):
    """Une ligne par secteur : niveau le plus élevé des prévisions à moins de margin_km de son bord."""
    if len(sectors) < 2:
        return []
    L = ["PAR SECTEUR (prévisions reçues à moins de %d km du bord de chaque secteur)" % int(margin_km)]
    for s in sectors:
        it = interpret(points, areas, qth=s, radius_km=margin_km)
        if not it["near"]:
            L.append(f" • {s.label()} : aucune prévision reçue à proximité")
            continue
        icon, title, _adv = LEVELS[it["level"]]
        worst = max(it["near"], key=lambda x: _ORDER.index(x["level"]))
        L.append(f" • {s.label()} : {icon} {title.lower()} — pire lieu : {worst['where']} ({worst['dist']:.0f} km)")
    return L + [""]


def _step_levels(near, t0, t1):
    from wefax_station.weather.plain_language import level_of

    lv = []
    for it in near:
        for dt, s in it.get("steps", ()):
            if t0 <= dt < t1:
                lv.append(level_of(s["bft_max"], s["sea_m"], s.get("gust_max")))
    return lv


def reference_items(it):
    """Lieux qui font le niveau du secteur, comme « EN BREF » (weather/plain_language.plain_report) : ceux de la
    côte du secteur (moins de LOCAL_KM) s'il y en a, sinon tous ceux du rayon. Renvoie (référence, plus loin).

    2.31.0 — le 19/12 à 14:01, la synthèse par échéance donnait « danger important » d'après le golfe du Lion et les
    Baléares (227 à 444 km) alors que « EN BREF » disait « prudence » pour la mer Ligure : deux niveaux pour un
    même bulletin."""
    from wefax_station.weather.plain_language import LOCAL_KM

    near = (it or {}).get("near") or []
    local_km = min(LOCAL_KM, (it or {}).get("radius") or LOCAL_KM)
    local = [x for x in near if x["dist"] <= local_km]
    return (local or near), ([x for x in near if x["dist"] > local_km] if local else [])


def horizon_lines(it, nowcast=None, now=None):
    """Synthèse par échéance d'après la prévision 3-6 h et les prévisions par points reçues (mêmes lieux que
    « EN BREF » ; le large est signalé à part quand il est plus sévère)."""
    now = now or datetime.now(timezone.utc)
    L = ["SYNTHÈSE PAR ÉCHÉANCE (repères calculés d'après les bulletins reçus)"]
    lvl0 = (nowcast or {}).get("level")
    rel = ((nowcast or {}).get("reliability") or {}).get("score")
    if lvl0:
        L.append(f" • 0 à 6 h : {LEVELS[lvl0][0]} {LEVELS[lvl0][1].lower()}"
                 + (f" — indice de fiabilité {rel:.0f} %" if isinstance(rel, (int, float)) else ""))
    else:
        L.append(" • 0 à 6 h : pas de prévision en vigueur pour le secteur")
    ref, offshore = reference_items(it)
    for label, a, b in (("6 à 24 h", 6, 24), ("1 à 3 jours", 24, 72)):
        t0, t1 = now + timedelta(hours=a), now + timedelta(hours=b)
        lv = _step_levels(ref, t0, t1)
        if lv:
            w = worst_level(lv)
            txt = f" • {label} : {LEVELS[w][0]} {LEVELS[w][1].lower()} ({len(lv)} échéance(s) de prévision)"
            lv_off = _step_levels(offshore, t0, t1)
            if lv_off and _ORDER.index(worst_level(lv_off)) > _ORDER.index(w):
                wo = worst_level(lv_off)
                far = sorted({x["where"] for x in offshore if x.get("steps") and any(
                    t0 <= dt < t1 for dt, _s in x["steps"])})
                txt += f" ; plus au large ({', '.join(far[:3])}) : {LEVELS[wo][0]} {LEVELS[wo][1].lower()}"
            L.append(txt)
        else:
            L.append(f" • {label} : aucune échéance reçue pour cette période")
    return L + [""]


def land_lines(station_line="", operator_obs=None, grib_rows=None, aprs_lines=(), now=None):
    """Rubrique « À TERRE » : mesures de l'opérateur, puis modèle GRIB (prévision brute)."""
    now = now or datetime.now(timezone.utc)
    L = ["À TERRE — mesures et prévision de modèle"]
    if station_line:
        L.append(" • " + station_line)
    if operator_obs and operator_obs.get("_source") != "station météo":
        keys = ("Pression hPa", "Tendance 3 h", "Température °C", "Vent", "Force du vent", "Ciel")
        bits = [f"{k} {operator_obs[k]}" for k in keys
                if operator_obs.get(k) and not str(operator_obs[k]).lower().startswith("non renseign")]
        if bits:
            L.append(f" • Observation de l'opérateur ({operator_obs.get('Date UTC', 'heure ?')}) : " + ", ".join(bits))
    for x in aprs_lines or ():
        L.append(" • " + x)
    rows = [r for r in (grib_rows or []) if now - timedelta(hours=3) <= r["valid"] <= now + timedelta(hours=48)]
    if rows:
        from wefax_station.weather.grib import cape_words

        g = max((r.get("gust_max_ms", 0.0) for r in rows), default=0.0)
        rain = max((r.get("rain_max_mmh", 0.0) for r in rows), default=0.0)
        cape = max((r.get("cape_max", 0.0) for r in rows), default=0.0)
        bits = []
        if g:
            when = max(rows, key=lambda r: r.get("gust_max_ms", 0.0))["valid"]
            bits.append(f"rafales jusqu'à {g * 3.6:.0f} km/h ({when:%d/%m %H} UTC)")
        if rain >= 0.5:
            when = max(rows, key=lambda r: r.get("rain_max_mmh", 0.0))["valid"]
            bits.append(f"pluie jusqu'à {rain:.0f} mm/h ({when:%d/%m %H} UTC)")
        if cape >= 500:
            bits.append(cape_words(cape))
        if bits:
            L.append(" • Modèle GFS (GRIB Winlink, 48 h, prévision brute) : " + " ; ".join(bits))
    if len(L) == 1:
        L.append(" • aucune mesure à terre ni GRIB « terre » disponible (Réglages › Opérateur : station météo, "
                 "observations ; Winlink : case « terre » de la demande GRIB)")
    return L + [""]


# ------------------------------------------------------------------ message Winlink
HF_BYTES_PER_MIN = 1500  # VARA HF gratuit, bonnes conditions (winlink/saildocs.transfer_minutes)
VHF_BYTES_PER_MIN = 4000  # paquet 1200 bauds par passerelle VHF, ordre de grandeur
# 2.31.2 — remarque F4NMK du 19/12 : la HF est la liaison la plus lente, sa pièce jointe doit être la plus légère.
# Avant : 30 ko en HF (≈ 19 min en VARA gratuit) et 12 ko en VHF (≈ 3 min). Maintenant ≈ 8 min de part et d'autre.
HF_ATTACH_MAX = 12 * 1024
VHF_ATTACH_MAX = 30 * 1024


def message_body(report_text, max_chars=2500):
    """Corps du message Winlink : l'essentiel seul (2.51.0) ; un texte sans cette partie est repris sans les rubriques
    techniques, coupé proprement."""
    all_lines = report_text.splitlines()
    if "DÉTAIL" in all_lines:
        report_text = "\n".join(x for x in all_lines[: all_lines.index("DÉTAIL")] if set(x.strip()) != {"="})
        report_text += "\nLe détail est dans le fichier complet du bulletin."
    keep = []
    for line in report_text.splitlines():
        if line.startswith(("Détail technique", "Textes originaux")):
            continue
        keep.append(line.rstrip())
    body = "\n".join(keep).strip()
    while "\n\n\n" in body:
        body = body.replace("\n\n\n", "\n\n")
    if len(body) > max_chars:
        cut = body.rfind("\n", 0, max_chars - 80)
        body = body[: cut if cut > 0 else max_chars - 80] + "\n[… suite dans le fichier complet du bulletin]"
    return body


def transfer_estimate(nbytes):
    """Minutes indicatives en HF (VARA gratuit) et en VHF (paquet 1200 bauds)."""
    return max(0.5, nbytes / HF_BYTES_PER_MIN), max(0.3, nbytes / VHF_BYTES_PER_MIN)
