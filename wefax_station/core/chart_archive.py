"""Archivage d'une carte terminée, sans interface (étape 5 de la séparation logique / interface, 2.15.6).

Deux morceaux, repris tels quels de app/reception.py (comportement identique) :

* `finalize_sheet_geometry(sheet, ...)` : nettoyage de la feuille avant restauration — lignes de phasage
  en tête, lignes vides en tête / queue, recadrage horizontal sur une bande blanche, bord droit replié à
  gauche du trait de cadre. Agit sur un `ChartSheet` et renvoie les messages du journal ;
* `write_chart_files(...)` : écriture atomique des fichiers d'une carte (carte signée, décodée et confiance
  dans « details », copie compacte Winlink, fiche JSON) ; renvoie les chemins écrits.

L'interface (Tkinter aujourd'hui, Qt demain) garde : le réglage de pente (curseur), la restauration,
la signature visuelle, l'affichage et les boîtes de dialogue.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from wefax_station.dsp.gap_realign import find_gap_shifts
from wefax_station.dsp.line_jump import find_jumps
from wefax_station.dsp.chart_restore import find_clipped_edge, find_frame_line, find_wrap_cut, phasing_band, trim_blank_rows
from wefax_station.storage import layout
from wefax_station.storage.atomic import (
    CONFIDENCE_LEVELS,
    atomic_card,
    atomic_compact_chart,
    atomic_json,
    atomic_png,
    atomic_png_levels,
)

LINE_PX = 1809


def realign_sheet(sheet):
    """2.55.0 — carte terminée : petits sauts de ligne (quelques ms de son perdues) restés dans la carte, retrouvés sur toute la
    hauteur et remis en place, son compris (la seconde passe en repart). Avant la mesure de la pente, qu'un saut fausse."""
    n = int(sheet.line)
    msgs = []
    sheet.settle_audio()
    if n < 120:
        return msgs
    for row, s in find_jumps(sheet.raw[:n], sheet.jump_detector.hints):
        sheet.shift_tail(row, s)
        sheet.jumps_fixed += 1
        msgs.append(f"🩹 Saut de ligne retrouvé à la relecture, ligne {row} : suite de la carte décalée de {s:+d} colonnes "
                    f"(≈ {abs(s) / LINE_PX * 500.0:.0f} ms de son), remise en place.")
    return msgs


def finalize_sheet_geometry(sheet, phase_locked_from_header=False, slant_px_per_line=0.0, dwd=False):
    """Nettoie la géométrie de la feuille (en place). Renvoie la liste des messages à journaliser."""
    msgs = []

    def conf_of(n):
        c = getattr(sheet, "conf", None)
        return c[:n] if c is not None else None

    n = int(sheet.line)
    conf = conf_of(n)
    # 1. lignes uniformes en tête / queue (porteuse de repos avant le START ou après le STOP manqué) ;
    #    une ligne contenant du dessin n'est jamais retirée.
    if n >= 200:
        # 2.14.5 — lignes de phasage tracées en tête (bande noire de 45 lignes, DDH3 du 28/11)
        ph, pulse = phasing_band(sheet.raw[:n])
        if ph > 0 and pulse is not None and not phase_locked_from_header:
            # 2.52.0 — début de ligne lu sur l'impulsion : la carte de 02:35 le 30/12 était coupée en son milieu
            sheet.raw[:n] = np.roll(sheet.raw[:n], -pulse, axis=1)
            sheet.roll_conf(-pulse, n)
            sheet.phase_offset_px = (sheet.phase_offset_px + pulse) % LINE_PX
            phase_locked_from_header = True
            msgs.append(f"📐 Début de ligne lu sur les lignes de phasage (décalage {pulse} px).")
        if ph > 0:
            sheet.crop(ph, n)
            msgs.append(f"✂️ {ph} lignes de phasage retirées en tête de carte.")
            n = int(sheet.line)
            conf = conf_of(n)
        top, bottom = trim_blank_rows(sheet.raw[:n], conf)
        if top > 0 or bottom < n:
            sheet.crop(top, bottom)
            msgs.append(f"✂️ Lignes vides retirées : {top} en tête, {n - bottom} en queue.")
            n = int(sheet.line)
            conf = conf_of(n)
    # 1 bis. 2.45.0 — suite d'une carte décalée par une perte de son (dsp/gap_realign.py)
    if n >= 240 and conf is not None:
        for row, s, how in find_gap_shifts(sheet.raw[:n], conf, dwd=dwd):
            sheet.shift_tail(row, s)
            msgs.append(f"🩹 Après la perte de son de la ligne {row}, la suite de la carte était décalée de {abs(s)} colonnes : "
                        f"remise en place (mesuré sur {'le dessin' if how == 'dessin' else 'la marge blanche'}).")
        conf = conf_of(n)
    # 2. recadrage horizontal final (carte sans phasage) sur toute la hauteur
    if n >= 200 and not phase_locked_from_header:
        cut, width, score = find_wrap_cut(sheet.raw[:n], conf)
        if cut is not None and score >= 60.0 and min(cut, LINE_PX - cut) > 10:
            sheet.raw[:n] = np.roll(sheet.raw[:n], -cut, axis=1)
            sheet.roll_conf(-cut, n)
            sheet.phase_offset_px = (sheet.phase_offset_px + cut) % LINE_PX
            msgs.append(
                f"📐 Recadrage final : coupe au milieu d'une bande blanche de {width} px "
                f"(décalage {cut} px, confiance {score:.0f} %)."
            )
    # 2 bis. 2.44.0 — image du DWD qui va jusqu'au bord : ses dernières colonnes étaient repliées à gauche
    if n >= 240:
        cut = find_clipped_edge(sheet.raw[:n])
        if cut is not None:
            sheet.raw[:n] = np.roll(sheet.raw[:n], -cut, axis=1)
            sheet.roll_conf(-cut, n)
            sheet.phase_offset_px = (sheet.phase_offset_px + cut) % LINE_PX
            msgs.append(f"📐 Bord droit replié à gauche ({cut} colonnes, encre coupée net) : image remise d'un seul tenant.")
    # 3. 2.9.7 — bord droit replié à gauche du trait de cadre (Northwood dessine jusque dans l'impulsion
    #    de phasage : 82 px de la carte GYA3 du 19/11 17:12 étaient à gauche du cadre). La marge blanche
    #    des cartes DWD n'est jamais concernée (aucun dessin à gauche).
    if n >= 400:
        k, fscore = find_frame_line(sheet.raw[:n], float(slant_px_per_line))
        if k is not None and fscore >= 70.0:
            cut = max(0, k - 2)
            sheet.raw[:n] = np.roll(sheet.raw[:n], -cut, axis=1)
            sheet.roll_conf(-cut, n)
            sheet.phase_offset_px = (sheet.phase_offset_px + cut) % LINE_PX
            msgs.append(
                f"📐 Bord droit replié à gauche du cadre ({cut} px) : carte remise d'un seul tenant "
                f"(trait de cadre net, confiance {fscore:.0f} %)."
            )
    return msgs


def write_chart_files(stem, raw, confidence, signed, map_height, compact_mode="OFF", meta=None, on_warning=None, llr=None):
    """Écrit les fichiers d'une carte. `stem` : chemin sans suffixe (…/cartes/20261129_133126_568925_DDK3).

    Renvoie (fichiers écrits, chemin de la copie compacte ou None). La fiche JSON reçoit les champs
    « files » et « copie_winlink » puis est écrite en dernier.
    """
    stem = Path(stem)
    n = len(raw)
    # 2.14.1 — « …_traitee.png » n'est plus écrit (recalculable depuis la décodée) ; confiance sur 4 niveaux ;
    # carte codée en palette (atomic_card). La décodée, source de tout retraitement, reste sans perte.
    outputs = [("_decodee.png", raw)]
    if confidence is not None and len(confidence) == n:
        # carte de confiance : blanc = pixel mesuré de façon fiable, noir = pixel reconstitué / absent
        outputs.append(("_confiance.png", confidence))
    if llr is not None and len(llr) == n:
        outputs.append(("_llr.png", llr))  # 2.52.0 — preuves du décodeur à deux dimensions, additionnées lors des rediffusions
    outputs.append(("_carte.png", signed))
    # 2.11.0 — seule la carte finale reste à côté de sa fiche ; les images techniques dans « details »
    det_dir = stem.parent / layout.DETAILS
    files = []
    for suffix, array in outputs:
        target = (det_dir / (stem.name + suffix)) if layout.is_tech_file(suffix) else Path(str(stem) + suffix)
        if target.parent != stem.parent:
            target.parent.mkdir(parents=True, exist_ok=True)
        if suffix == "_carte.png":
            files.append(Path(atomic_card(str(target), array, map_height=map_height)))
        elif suffix == "_confiance.png":
            files.append(Path(atomic_png_levels(str(target), array, CONFIDENCE_LEVELS)))
        else:
            files.append(Path(atomic_png(str(target), array)))
    # 2.14.1 — copie compacte pour Winlink / VARA HF, dans cartes/winlink/
    compact_path = None
    if compact_mode in ("FULL", "1200"):
        try:
            compact_path = atomic_compact_chart(
                stem.parent / layout.WINLINK / (stem.name + "_winlink.png"),
                signed,
                map_height=map_height,
                max_width=1200 if compact_mode == "1200" else None,
            )
        except Exception as exc:  # la carte de référence est déjà enregistrée
            if on_warning is not None:
                on_warning("⚠️ Copie compacte Winlink non écrite : " + repr(exc))
    if meta is not None:
        meta = dict(meta)
        meta["files"] = [str(Path(p).relative_to(stem.parent)).replace("\\", "/") for p in files]
        meta["copie_winlink"] = (
            str(Path(compact_path).relative_to(stem.parent)).replace("\\", "/") if compact_path else None
        )
        atomic_json(str(stem) + ".json", meta)
    return files, compact_path


def reliable_pixels_pct(confidence):
    """% de pixels fiables (confiance ≥ 128), ou None sans carte de confiance."""
    if confidence is None:
        return None
    return round(float(np.mean(np.asarray(confidence) >= 128)) * 100.0, 1)
