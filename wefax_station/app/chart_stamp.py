"""Cartouche des cartes, zone d'analyse et profil ADRASEC, sans interface (2.16.0).

Repris de app/archives.py, app/georef_tool.py et app/menus.py : la logique (archivage des cartes, bulletins)
en a besoin quelle que soit l'interface. Le repérage interactif de la carte reste dans app/georef_tool.py.
"""

import json
import os
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from wefax_station.core.stations import is_rtty_frequency
from wefax_station.ui.logo import default_app_logo
from wefax_station.version import SOFTWARE_BRAND
from wefax_station.weather.georef import GeorefStore, km_label

_FONT_CACHE = {}


def _footer_font(size):
    """2.10.0 — police du cartouche chargée une fois par taille (avant : relue sur disque à chaque
    rafraîchissement de l'image, plusieurs fois par seconde pendant une réception)."""
    font = _FONT_CACHE.get(size)
    if font is None:
        try:
            font = ImageFont.truetype(str(Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "arial.ttf"), size)
        except OSError:
            font = ImageFont.load_default()
        _FONT_CACHE[size] = font
    return font


class ChartStampMixin:
    # ------------------------------------------------------------------ cartouche des cartes archivées
    def _footer_logo(self):
        key = id(self.custom_logo_pil) if self.custom_logo_pil is not None else "défaut"
        cached = getattr(self, "_footer_logo_cache", None)
        if cached is not None and cached[0] == key:
            return cached[1]
        src = self.custom_logo_pil if self.custom_logo_pil is not None else default_app_logo()
        logo = src.copy().convert("RGBA")
        logo.thumbnail((58, 58))
        self._footer_logo_cache = (key, logo)
        return logo

    def signed_chart(self, array, stamp, reason):
        """Service : image de la carte avec son cartouche (station, heure, opérateur)."""
        return self._signed(array, stamp, reason)

    def _signed(self, array, stamp, reason):
        arb = getattr(self, "hybrid_arbiter", None)
        saved_id = self.radio.active_station_id
        saved_freq = self.radio.actual_freq_khz
        try:
            if arb is not None and is_rtty_frequency(saved_freq):
                self.radio.active_station_id = arb.wefax_return_station
                self.radio.actual_freq_khz = arb.wefax_return_freq_khz
            return self._render_signed_chart(array, stamp, reason)
        finally:
            self.radio.active_station_id = saved_id
            self.radio.actual_freq_khz = saved_freq

    def _render_signed_chart(self, array, stamp, reason):
        image = Image.fromarray(np.asarray(array, dtype=np.uint8)).convert("RGB")
        result = Image.new("RGB", (image.width, image.height + 92), (12, 23, 43))
        result.paste(image, (0, 0))
        d = ImageDraw.Draw(result)
        fontsize = max(11, min(18, int(image.width / 110)))
        font = _footer_font(fontsize)
        logo = self._footer_logo()
        result.paste(logo, (12, image.height + 16), logo)
        x = 80
        station = self.radio.active_station_id
        frequency = self.radio.actual_freq_khz
        if reason == "Correction manuelle" and getattr(self, "current_metadata_path", None):
            try:
                source = json.loads(Path(self.current_metadata_path).read_text(encoding="utf-8"))
                station = source.get("station", station)
                frequency = float(source.get("carrier_khz", frequency))
                if source.get("utc_reception_fin"):
                    stamp = datetime.fromisoformat(source["utc_reception_fin"].replace("Z", "+00:00"))
            except (OSError, ValueError, TypeError):
                pass
        texts = [
            SOFTWARE_BRAND
            + (
                " · Opérateur : " + self.operator_callsign_var.get().strip()
                if self.operator_callsign_var.get().strip()
                else ""
            ),
            f"{station} · {frequency:.1f} kHz · Réception : {stamp.strftime('%Y-%m-%d %H:%M UTC')}",
            "Validité météo : cartouche de la carte · " + reason,
        ]
        for i, text in enumerate(texts):
            d.text((x, image.height + 9 + i * 26), text, font=font, fill=(176, 194, 212))
        return np.asarray(result).copy()

    # ------------------------------------------------------------------ zone d'analyse
    def _georef_store(self):
        st = getattr(self, "_georef_store_obj", None)
        if st is None:
            ws = getattr(self, "portable_ws", None)
            base = (
                ws.root_dir / "configuration"
                if ws is not None
                else __import__("pathlib").Path(self.archive_dir)
            )
            st = GeorefStore(base / "reperage_cartes.json")
            self._georef_store_obj = st
        return st

    def _chart_family(self):
        return str(getattr(self.radio, "active_station_family", "DWD") or "DWD")

    def analysis_zone(self):
        """Zone utilisée par toutes les analyses : dict(lat, lon, radius, label, source)."""
        geo = self._georef_store().active(self._chart_family())
        if getattr(self, "weather_roi_box", None) is None:
            try:
                self.refresh_roi()
            except Exception:
                pass
        box = getattr(self, "weather_roi_box", None)
        if geo is not None and box is not None:
            lat, lon, r = geo.zone_from_box(box)
            r = max(30.0, r)
            return {
                "lat": lat,
                "lon": lon,
                "radius": r,
                "label": f"zone de votre case ({km_label(lat, lon, r)})",
                "source": f"case repérée sur « {geo.name} »",
            }
        arb = getattr(self, "hybrid_arbiter", None)
        plan = arb.plan if arb is not None else {}
        lat, lon = plan.get("qth", (43.58, 7.02))
        r = float(plan.get("radius_km", 500))
        zone = self.zone_var.get() if hasattr(self, "zone_var") else "votre position"
        return {
            "lat": float(lat),
            "lon": float(lon),
            "radius": r,
            "label": f"{zone} ({km_label(float(lat), float(lon), r)})",
            "source": "position déclarée (carte non repérée : Réception › Repérer la carte)",
        }

    # ------------------------------------------------------------------ profil ADRASEC
    def is_adrasec(self) -> bool:
        var = getattr(self, "adrasec_var", None)
        try:
            return bool(var.get()) if var is not None else False
        except Exception:
            return False

    def report_label(self) -> str:
        """Nom du rapport en un clic selon le profil de l'opérateur."""
        return "Rapport ADRASEC" if self.is_adrasec() else "Rapport météo"
