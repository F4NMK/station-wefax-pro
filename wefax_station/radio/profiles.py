"""Profil de réception unique pour les modes WEFAX, RTTY et NAVTEX (postes Icom en CI-V ; Yaesu : radio/yaesu.py).

Les trois modes sont des signaux à enveloppe constante (FM sur sous-porteuse audio / FSK), écoutés
en BLU supérieure avec un décalage de cadran de −1,9 kHz : la fréquence publiée tombe à 1900 Hz audio.

| Réglage          | Valeur            | Raison                                                                 |
|------------------|-------------------|------------------------------------------------------------------------|
| Mode             | USB-D (DATA)      | Audio USB direct, micro coupé, pas de traitement BF de modulation      |
| Filtre FI        | FIL, 3,0 kHz      | Contient 1500–2300 Hz (WEFAX) et les tonalités FSK avec leurs flancs ; |
|                  |                   | la sélectivité fine est faite par les filtres adaptés logiciels        |
| PBT              | centré            | Bande passante reproductible                                           |
| AGC, cartes      | MID (2.40.0)      | Voir CHART_AGC : le creux de fading reste visible dans le niveau, les  |
|                  |                   | pixels douteux sont reconnus et réparés ; meilleur aussi par orage     |
| AGC, bulletins   | FAST              | RTTY / NAVTEX : un peu moins d'erreurs en fading (banc)                |
| NR               | OFF               | Le réducteur de bruit altère phase et fréquence instantanée            |
| Notch auto       | OFF               | Le notch automatique supprimerait la porteuse blanche 2300 Hz ou une   |
|                  |                   | tonalité FSK qu'il prend pour un sifflement                            |
| Notch manuel     | OFF               | idem                                                                   |
| NB               | conservé          | Choix de l'opérateur selon le QRN local ; le logiciel a son propre     |
|                  |                   | suppresseur d'impulsions (WEFAX) et des filtres adaptés (RTTY/NAVTEX)  |
| Préampli / ATT   | protection        | Seule la surcharge (OVF) est corrigée automatiquement                  |

Filtre plus étroit pour RTTY/NAVTEX : non appliqué automatiquement. Sur les Icom (IC-705, IC-7300…), en USB-D, la position
du centre d'un filtre étroit dans la bande audio n'est pas garantie à 1900 Hz ; un filtre mal centré
supprimerait une tonalité. La bande passante réellement obtenue est mesurée sur le bruit à chaque
changement de fréquence (dsp/passband.py) et journalisée.
"""

USB_DIAL_OFFSET_KHZ = -1.90
AUDIO_CENTER_HZ = 1900.0

RX_PROFILE = {
    "mode": "USB-D",
    "if_width_hz": 3000,
    "agc": "MID (cartes) / FAST (bulletins)",
    "nr": False,
    "auto_notch": False,
    "manual_notch": False,
    "nb": "conservé",
}

# Bande audio utile par mode (Hz) : sert au contrôle de la bande passante mesurée.
REQUIRED_AUDIO_BAND = {
    "WEFAX": (1450.0, 2350.0),
    "RTTY": (1900.0 - 225.0 - 60.0, 1900.0 + 225.0 + 60.0),
    "RTTY_LF": (1900.0 - 42.5 - 60.0, 1900.0 + 42.5 + 60.0),
    "NAVTEX": (1900.0 - 85.0 - 120.0, 1900.0 + 85.0 + 120.0),
}

# Commandes CI-V (Icom) du profil, toutes en lecture/écriture de réglages de RÉCEPTION uniquement.
CIV_RX_PROFILE = [
    ("NR OFF", [0x16, 0x40, 0x00]),
    ("Notch auto OFF", [0x16, 0x41, 0x00]),
    ("Notch manuel OFF", [0x16, 0x48, 0x00]),
]

# 2.40.0 — AGC selon l'émission (question de F4NMK du 27/12 : « lorsqu'il y a du fading, AGC à medium ? »).
# Le démodulateur juge chaque pixel d'après le niveau reçu. Une AGC rapide remonte le gain dans le creux : le bruit y
# prend le niveau du signal et passe pour bon. Simulation (AGC à retour exponentiel, constantes 0,3 s et 2 s, réglages
# d'usine Icom en BLU ; corrélation carte restaurée / émise, 4 tirages) :
#                         FAST     MID                       FAST     MID
#   fading moyen 10 dB   0,773 → 0,789     orage 15 dB       0,921 → 0,954
#   fading moyen 15 dB   0,826 → 0,831     orage + fading    0,774 → 0,813
#   fading fort 12 dB    0,677 → 0,682     signal stable     0,954 → 0,953
# Bulletins RTTY, erreurs : fading fort à 6 dB 10,6 % en FAST contre 12,8 % en MID. Le réglage « AGC pendant les
# cartes » permet de revenir à FAST pour comparer sur l'air ; la fiche de chaque carte garde l'AGC employée.
AGC_CODES = {"FAST": 1, "MID": 2, "SLOW": 3}  # Icom 16 12 0x ; Yaesu GT0x;
CHART_AGC = "MID"
TEXT_AGC = "FAST"


def agc_for(freq_khz, chart_agc=CHART_AGC):
    """AGC voulue sur une fréquence : FAST sur les fréquences de bulletins (RTTY, NAVTEX), sinon celle des cartes."""
    from wefax_station.core.stations import RTTY_WEATHER_STATIONS

    if any(abs(float(s["freq"]) - float(freq_khz)) < 0.8 for s in RTTY_WEATHER_STATIONS):
        return TEXT_AGC
    return chart_agc if chart_agc in AGC_CODES else CHART_AGC


# 2.21.2 — modèles Icom reconnus d'après leur adresse CI-V par défaut (réglable dans le menu du poste :
# une adresse modifiée donne « Icom (CI-V 0xXX) »). Tous partagent les commandes utilisées ici : fréquence
# 03/05, mode 04/06, mode DATA 1A 06 (sauf les plus anciens, qui répondent « NG » sans conséquence : on
# reste alors en USB, l'audio arrive par la prise arrière ou l'USB), AGC 16 12, préampli 16 02, ATT 11,
# S-mètre 15 02. Écran de spectre (27 xx) : IC-705, IC-7300, IC-7610, IC-9700, IC-905 notamment ; sans lui,
# la veille spectrale est simplement inactive (les scans par mesure audio restent disponibles).
ICOM_MODELS = {
    0xA4: "IC-705",
    0x94: "IC-7300",
    0xB6: "IC-7300MK2",
    0xB2: "IC-7760",
    0x98: "IC-7610",
    0xA2: "IC-9700",
    0xAC: "IC-905",
    0x88: "IC-7100",
    0x8E: "IC-7851",
    0x7A: "IC-7600",
    0x80: "IC-7410",
    0x7C: "IC-9100",
    0x76: "IC-7200",
    0x74: "IC-7700",
    0x6A: "IC-7800",
    0x70: "IC-7000",
    0x96: "IC-R8600",
    0x5A: "IC-R75",
}


def icom_model_name(addr):
    """Nom du modèle Icom pour une adresse CI-V (« Icom (CI-V 0x5C) » si l'adresse n'est pas celle d'usine)."""
    try:
        a = int(addr)
    except (TypeError, ValueError):
        return "Icom"
    return ICOM_MODELS.get(a, f"Icom (CI-V 0x{a:02X})")


# 2.30.0 — bandes reçues par modèle (veille APRS en VHF) : "HF+VHF", "HF", "VHF" (sans HF). Sources : fiches
# techniques des constructeurs. Un modèle absent de la table est « inconnu » : la veille VHF n'est alors
# proposée que si l'opérateur confirme lui-même que son poste reçoit le 144 MHz.
BANDS_BY_MODEL = {
    "IC-705": "HF+VHF", "IC-7100": "HF+VHF", "IC-9100": "HF+VHF", "IC-7000": "HF+VHF", "IC-R8600": "HF+VHF",
    "IC-7300": "HF", "IC-7300MK2": "HF", "IC-7760": "HF", "FTDX1200": "HF", "FTX-1": "HF+VHF",
    "IC-7610": "HF", "IC-7851": "HF", "IC-7600": "HF", "IC-7410": "HF", "IC-7200": "HF",
    "IC-7700": "HF", "IC-7800": "HF", "IC-R75": "HF",
    "IC-9700": "VHF", "IC-905": "VHF",
    "FT-991": "HF+VHF", "FT-991A": "HF+VHF", "FT-817/818/857/897": "HF+VHF",
    "FT-450": "HF", "FT-450D": "HF", "FT-2000": "HF", "FT-950": "HF", "FTDX5000": "HF", "FTDX3000": "HF",
    "FT-891": "HF", "FTDX101D": "HF", "FTDX101MP": "HF", "FTDX10": "HF", "FT-710": "HF",
}


def model_bands(model_name):
    """"HF+VHF", "HF", "VHF" ou "" (inconnu) pour un nom de modèle tel que le contrôleur le donne."""
    return BANDS_BY_MODEL.get(str(model_name or "").strip(), "")
