"""Le bruit gêne-t-il la réception ? (2.36.0) Un mot à côté du S/N, pour l'opérateur.

Repères tirés de 86 cartes de F4NMK (19 au 22/12/2026) : part de pixels fiables ≈ 88 % à 20 dB, 66 % à 10 dB, 55 % à
5 dB. Un S/N bas a deux causes : beaucoup de bruit, ou peu de signal. Le S-mètre les départage : haut alors que rien
ne sort du bruit, c'est le bruit qui est fort ; bas, c'est la propagation.
"""

LEVELS = (  # S/N minimal (dB), mot, couleur, effet
    (20.0, "bruit faible", "#22c55e", "carte nette"),
    (10.0, "bruit moyen", "#eab308", "carte lisible, mouchetée"),
    (5.0, "bruit fort", "#f59e0b", "carte difficile à lire"),
    (-99.0, "trop de bruit", "#ef4444", "réception correcte impossible"),
)
WEAK_SIGNAL_DBM = -85.0  # S-mètre sous S7 : ce n'est pas le bruit qui est fort, c'est le signal qui manque


def noise_verdict(snr_db, s_dbm=None):
    """(mot, couleur, effet) d'après le S/N en dB et le S-mètre en dBm (None si le poste n'en donne pas)."""
    if snr_db is None:
        return "", "#38bdf8", ""
    floor, word, color, effect = next(x for x in LEVELS if snr_db >= x[0])
    if floor < 10.0 and s_dbm is not None and s_dbm < WEAK_SIGNAL_DBM:
        word = "signal faible"
    return word, color, effect
