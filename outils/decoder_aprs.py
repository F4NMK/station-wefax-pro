#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Décodage hors ligne des stations météo APRS (VHF 144,800 MHz, AFSK 1 200 Bd) dans un enregistrement WAV.

Le module APRS n'est pas encore branché sur la réception en direct : cet outil permet de l'essayer sur un
enregistrement de la sortie audio d'un récepteur FM (squelch ouvert, 8 kHz ou plus).

Usage :
  python outils/decoder_aprs.py ENREGISTREMENT.wav [--qth 43.57 7.03] [--toutes]

Affiche une ligne par station météo entendue (vent, température, pression, humidité, pluie) ; --toutes
affiche aussi les trames APRS valides qui ne sont pas des relevés météo.
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wefax_station.aprs.afsk import AfskDemodulator  # noqa: E402
from wefax_station.aprs.wx import parse_weather, summary_fr  # noqa: E402
from wefax_station.storage.recorder import read_wav  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description="Stations météo APRS dans un enregistrement WAV")
    ap.add_argument("wav")
    ap.add_argument("--qth", nargs=2, type=float, metavar=("LAT", "LON"), help="position pour les distances")
    ap.add_argument("--toutes", action="store_true", help="afficher aussi les trames non météo")
    a = ap.parse_args(argv)
    x, fs, _meta = read_wav(a.wav)
    if fs < 8000:
        print(f"Fréquence d'échantillonnage trop basse ({fs} Hz) : 8 000 Hz au minimum.")
        return 2
    dem = AfskDemodulator(fs)
    n_wx = n_all = 0
    blk = 4096
    for i in range(0, len(x), blk):
        for fr in dem.process(x[i:i + blk]):
            n_all += 1
            t = (i + blk) / fs
            rep = parse_weather(fr)
            if rep:
                n_wx += 1
                print(f"{t:8.1f} s  {summary_fr(rep, tuple(a.qth) if a.qth else None)}")
            elif a.toutes:
                print(f"{t:8.1f} s  {fr['source']}>{fr['destination']}: {fr['info'][:70]}")
    print(f"\n{n_all} trame(s) APRS valide(s), dont {n_wx} relevé(s) météo, en {len(x) / fs:.0f} s d'audio.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
