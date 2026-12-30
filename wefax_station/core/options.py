"""Réglages de l'opérateur lus par la logique, sans interface (2.15.14).

La logique lit les réglages par `.get()` et les modifie par `.set(valeur)` : `fft_notch_var`, `tensor_var`,
`adapt_bin_var`, `qrn_blanker_var`, `apply_usb_offset`, `zone_var`, `winlink_copy_var`, `sharpness_var`, indicatif, profil ADRASEC… (liste exacte :
LOGIC_OPTIONS, vérifiée par l'autotest). Sous Tkinter, ce sont des variables Tk (cases à cocher liées). Une autre interface
(Qt) ou un essai sans écran fournit des objets `Option` : même usage, avec des observateurs pour mettre les
widgets à jour.
"""


class Option:
    """Valeur observable : get(), set(v), on_change(fonction(v))."""

    def __init__(self, value=None):
        self._value = value
        self._observers = []

    def get(self):
        return self._value

    def set(self, value):
        changed = value != self._value
        self._value = value
        if changed:
            for fn in list(self._observers):
                fn(value)

    def on_change(self, fn):
        self._observers.append(fn)
        return fn


# Réglages lus par la logique et leur valeur par défaut (celle de l'interface Tkinter au démarrage)
LOGIC_OPTIONS = {
    "fft_notch_var": True,
    "tensor_var": True,
    "adapt_bin_var": False,
    "calm_bands_var": False,
    "qrn_blanker_var": True,
    "apply_usb_offset": True,
    "zone_var": "",
    "winlink_copy_var": "OFF",
    "sharpness_var": "AUTO",
    "chart_agc_var": "MID",
    "dept_overlay_var": False,
    "operator_callsign_var": "",
    "adrasec_var": False,
    "prevent_sleep": True,
    "qsy_policy": "Confirmation",
    "auto_record_var": False,
    "chart_audio_var": False,  # 2.52.0 — son de chaque carte gardé en WAV : seulement si l'opérateur le demande
}


def default_options():
    """Jeu complet d'options pour une interface sans Tkinter : {nom: Option(valeur par défaut)}."""
    return {name: Option(value) for name, value in LOGIC_OPTIONS.items()}
