"""Commandes CAT Yaesu (réception uniquement).

Deux familles :
* CAT « ASCII » (commandes texte terminées par « ; ») : FT-991/991A, FT-891, FT-710, FTDX10, FTDX101D/MP,
  FT-450D, FT-950, FT-2000, FTDX3000/5000. Fréquence VFO-A « FA » sur 9 chiffres en Hz, mode « MD0 »
  (C = DATA-USB), AGC « GT0 » (1 = FAST), réducteur de bruit « NR0 », notch automatique « BC0 »,
  préampli « PA0 » (0 = IPO, 1 = AMP1, 2 = AMP2), atténuateur « RA0 », S-mètre « SM0 » (0..255),
  identification « ID ».
* CAT « historique » à trames binaires de 5 octets : FT-817/818, FT-857, FT-897. Fréquence en BCD au pas
  de 10 Hz + code 0x01 ; mode + code 0x07 (0x01 = USB, 0x0A = DIG) ; lecture fréquence/mode : code 0x03 ;
  état réception (S-mètre 0..15) : code 0xE7.

Aucune commande d'émission n'est jamais envoyée (pas de TX, pas de PTT, pas de tuner).

Lignes série (2.35.0) : DTR et RTS restent basses, car sur une interface réglée « émission par RTS / DTR » les lever
ferait émettre. Seule exception : le port « Enhanced » (CAT) des Yaesu, où RTS n'est levée que si le poste ne répond
pas (menu CAT RTS = ENABLE, réglage d'usine). Le port « Standard » (PTT, manipulation) n'est jamais ouvert.

Réglages à faire une fois dans le menu du poste (non accessibles en CAT sur tous les modèles) :
* FT-991A / FT-891 / FT-710 / FTDX10 / FTDX101 : « DATA MODE » = OTHERS (ou PSK selon le modèle) avec
  sortie audio vers USB ; niveau de sortie USB AF vers le PC ≈ 50 % ;
* FT-817 / 818 / 857 / 897 : « DIG MODE » = USER-U, interface audio externe (le poste n'a pas de carte son).
"""

YAESU_MODELS = {
    "0241": "FT-450",
    "0244": "FT-450D",
    "0251": "FT-2000",
    "0252": "FT-2000",
    "0135": "FT-891",
    "0310": "FT-950",
    "0362": "FTDX5000",
    "0460": "FTDX3000",
    "0462": "FTDX3000",
    "0583": "FTDX1200",
    "0570": "FT-991",
    "0650": "FT-891",
    "0670": "FT-991A",
    "0681": "FTDX101D",
    "0682": "FTDX101MP",
    "0761": "FTDX10",
    "0800": "FT-710",
    "0840": "FTX-1",
}

# 2.35.0 — largeur du filtre FI. En DATA, ces postes démarrent à 500 Hz (manuels FT-891 et FT-991A : « RTTY/DATA :
# 500 Hz par défaut ») alors que le WEFAX occupe 1 450 à 2 350 Hz : sans cette commande, la carte est illisible.
# Numéro de largeur la plus grande utile, par modèle (NA00 = filtre étroit coupé). Sources : manuels CAT FT-991A et
# FTDX10, tables Hamlib pour les autres. Modèle absent (FT-450, FTX-1…) : rien n'est envoyé, la bande passante
# mesurée sur le bruit avertit l'opérateur.
YAESU_WIDTH = {
    "FT-991": ("NA00;", "SH017;"),  # 3 000 Hz
    "FT-991A": ("NA00;", "SH017;"),
    "FT-891": ("NA00;", "SH0117;"),
    "FTDX10": ("NA00;", "SH0018;"),
    "FT-710": ("NA00;", "SH0018;"),
    "FTDX101D": ("NA00;", "SH0018;"),
    "FTDX101MP": ("NA00;", "SH0018;"),
    "FT-950": ("NA00;", "SH013;"),  # 2 400 Hz, maximum en DATA
    "FT-2000": ("NA00;", "SH031;"),
    "FTDX1200": ("NA00;", "SH016;"),
    "FTDX3000": ("NA00;", "SH016;"),
    "FTDX5000": ("NA00;", "SH016;"),
}

ASCII_RX_PROFILE = (
    ("DATA-USB", "MD0C;"),
    ("AGC FAST", "GT01;"),
    ("NR OFF", "NR00;"),
    ("Notch auto OFF", "BC00;"),
)

LEGACY_MODES = {"USB": 0x01, "DIG": 0x0A, "FM": 0x08}  # 2.30.0 — FM : veille APRS (FT-817/818/857/897)
TX_FORBIDDEN_ASCII = ("TX", "MX", "AC", "KY", "KS", "PS0", "VX", "BI")  # émission, MOX, tuner, manipulateur,
#                                                                      arrêt, VOX, break-in
# 2.21.2 — liste blanche : seules les commandes de réception utilisées par le programme partent vers le poste
# (fréquence, mode, AGC, NR, notch auto, préampli, atténuateur, S-mètre, identification, état). Aucune écriture
# de menu (EX), aucune commande d'émission, même par erreur de programmation.
RX_ALLOWED_ASCII = ("FA", "MD", "GT", "NR", "BC", "PA", "RA", "SM", "ID", "IF", "SH", "NA")  # SH, NA : 2.35.0


def ascii_freq_cmd(freq_hz, digits=9):
    """2.35.0 — 9 chiffres sur les postes récents, 8 sur FT-450, FT-950, FT-2000, FTDX1200/3000/5000 : le nombre est
    celui de la réponse du poste (voir ascii_freq_digits). À 9 chiffres, un poste à 8 refusait le changement."""
    return f"FA{int(freq_hz):0{int(digits)}d};"


def ascii_freq_digits(resp):
    """Nombre de chiffres de la réponse « FA…; » du poste (8 ou 9), 9 par défaut."""
    r = (resp or "").strip()
    i = r.find("FA")
    n = len(r[i + 2 :].split(";")[0]) if i >= 0 else 0
    return n if n in (8, 9) else 9


def ascii_is_safe(cmd):
    c = cmd.strip().upper()
    if any(c.startswith(p) for p in TX_FORBIDDEN_ASCII):
        return False
    return any(c.startswith(p) for p in RX_ALLOWED_ASCII)


def parse_ascii_freq(resp):
    """« FA014070000; » -> 14070000 (Hz) ou None."""
    r = (resp or "").strip()
    i = r.find("FA")
    if i < 0:
        return None
    digits = "".join(ch for ch in r[i + 2 :].split(";")[0] if ch.isdigit())
    return int(digits) if len(digits) >= 8 else None


def parse_ascii_id(resp):
    r = (resp or "").strip()
    i = r.find("ID")
    if i < 0:
        return None
    code = r[i + 2 : i + 6]
    return YAESU_MODELS.get(code, f"Yaesu ID {code}" if code.isdigit() else None)


def legacy_freq_frame(freq_hz):
    s = f"{int(round(freq_hz / 10.0)):08d}"
    return bytes([int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16), int(s[6:8], 16), 0x01])


def legacy_mode_frame(mode="DIG"):
    return bytes([LEGACY_MODES[mode], 0x00, 0x00, 0x00, 0x07])


LEGACY_READ_FREQ = bytes([0x00, 0x00, 0x00, 0x00, 0x03])
LEGACY_READ_RX = bytes([0x00, 0x00, 0x00, 0x00, 0xE7])
# 2.21.2 — liste blanche des trames 5 octets : fréquence (01), mode (07), lecture fréquence/mode (03), état
# réception (E7). Tout le reste est refusé : PTT (08/88), marche/arrêt (0F/8F), et surtout l'écriture
# d'EEPROM (BC) qui peut dérégler un FT-817.
LEGACY_ALLOWED = (0x01, 0x07, 0x03, 0xE7)


def legacy_is_safe(frame):
    return bool(frame) and len(frame) == 5 and frame[4] in LEGACY_ALLOWED


def parse_legacy_freq(reply):
    """5 octets (4 BCD + mode) -> fréquence en Hz, ou None si la réponse n'est pas du BCD valide."""
    if not reply or len(reply) < 5:
        return None
    b = reply[:4]
    if any((x & 15) > 9 or (x >> 4) > 9 for x in b):
        return None
    hz = int("".join(f"{x:02x}" for x in b)) * 10
    return hz if 100_000 <= hz <= 470_000_000 else None


def legacy_smeter_label(byte):
    """Octet d'état réception FT-817/857/897 : bits 0-3 = S-mètre (0..15, 9 = S9)."""
    v = int(byte) & 0x0F
    return v, (f"S{v}" if v <= 9 else f"S9+{(v - 9) * 10}dB")
