"""Pièce jointe Winlink : carte réduite en noir et blanc (PNG 1 bit) sous une taille donnée (2.29.0).

Audit du 19/12/2026 : les copies « _winlink.png » des cartes pesaient 65 à 447 ko (médiane ≈ 113 ko) ; le
guide de l'application juge déraisonnable par radio un fichier de plus de 100 ko, et une liaison VARA HF gratuite
transmet de l'ordre de 1 à 3 ko par minute. Une carte WEFAX est un dessin au trait : en noir et blanc sur un bit
par pixel, elle tient en 25 ko à 1 000 pixels de large (contre 85 ko en JPEG de qualité 30). La carte jointe au
bulletin ADRASEC est réduite en largeur jusqu'à tenir sous la limite : 12 ko en HF (liaison la plus lente), 30 ko pour une
passerelle VHF en paquet 1200 bauds (2.31.2 ; l'inverse avant). Les points isolés (bruit) sont retirés avant le passage en noir et blanc.
"""

import io
from pathlib import Path

import cv2

WIDTHS = (1200, 1000, 900, 800, 700, 600, 520, 440, 380)


def compact_attachment(src, dst, max_bytes, widths=WIDTHS, threshold=150):
    """Écrit dst (PNG 1 bit) sous max_bytes ; renvoie sa taille en octets, ou 0 si impossible."""
    from PIL import Image

    img = cv2.imread(str(src), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return 0
    img = cv2.medianBlur(img, 3)
    h, w = img.shape[:2]
    for width in widths:
        small = img if width >= w else cv2.resize(img, (width, max(1, int(round(h * width / w)))),
                                                  interpolation=cv2.INTER_AREA)
        bw = Image.fromarray(((small > threshold) * 255).astype("uint8")).convert("1")
        bio = io.BytesIO()
        bw.save(bio, format="PNG", optimize=True)
        data = bio.getvalue()
        if len(data) <= max_bytes:
            Path(dst).write_bytes(data)
            return len(data)
    return 0
