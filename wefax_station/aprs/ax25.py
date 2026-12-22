"""Trames AX.25 (APRS) : désembrouillage NRZI, drapeaux HDLC, bits de bourrage, contrôle CRC, adresses.

Chaque trame est vérifiée par son CRC-16 (CCITT, polynôme 0x8408, comme le prévoit AX.25) : une trame abîmée
est rejetée, jamais « devinée ». C'est ce qui rend la réception APRS sûre même dans le bruit.
"""

FLAG = 0x7E


def crc16_x25(data):
    """CRC-16/X.25 (init 0xFFFF, polynôme réfléchi 0x8408, complément final), tel que transmis par AX.25."""
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8408 if crc & 1 else crc >> 1
    return crc ^ 0xFFFF


def _address(field):
    call = "".join(chr(b >> 1) for b in field[:6]).strip()
    ssid = (field[6] >> 1) & 0x0F
    return f"{call}-{ssid}" if ssid else call


def parse_frame(frame):
    """Trame complète (FCS compris) -> dict (source, destination, chemin, info) ou None si invalide."""
    if len(frame) < 18:
        return None
    body, fcs = frame[:-2], frame[-2] | (frame[-1] << 8)
    if crc16_x25(body) != fcs:
        return None
    addrs, i = [], 0
    while i + 7 <= len(body):
        addrs.append(body[i:i + 7])
        last = body[i + 6] & 1
        i += 7
        if last:
            break
    else:
        return None
    if len(addrs) < 2 or i + 2 > len(body):
        return None
    control, pid = body[i], body[i + 1]
    if control != 0x03 or pid != 0xF0:  # trame UI, sans couche 3 : le format APRS
        return None
    raw = bytes(body[i + 2:])
    try:
        info = raw.decode("utf-8")  # 2.37.0 — accents des messages et commentaires (avant : perdus)
    except UnicodeDecodeError:
        info = raw.decode("latin-1")
    return {
        "destination": _address(addrs[0]),
        "source": _address(addrs[1]),
        "path": [_address(a) for a in addrs[2:]],
        "info": info,
    }


class HdlcDeframer:
    """Reçoit des bits bruts (après décision, avant NRZI) et rend les trames AX.25 valides."""

    MAX_BYTES = 330

    def __init__(self):
        self.prev = 0
        self.ones = 0
        self.byte = 0
        self.nbits = 0
        self.buf = None  # None : hors trame
        self.frames_ok = 0
        self.frames_bad = 0

    def push_bits(self, raw_bits):
        out = []
        for raw in raw_bits:
            bit = 1 if raw == self.prev else 0  # NRZI : pas de changement de tonalité = 1
            self.prev = raw
            if bit:
                self.ones += 1
                if self.ones > 6:  # 7 « 1 » de suite : abandon de trame
                    self.buf, self.ones = None, 0
                    continue
            else:
                if self.ones == 6:  # drapeau 01111110 : fin de trame précédente, début de la suivante
                    if self.buf is not None and len(self.buf) >= 18:
                        res = parse_frame(bytes(self.buf))
                        if res is not None:
                            self.frames_ok += 1
                            out.append(res)
                        else:
                            self.frames_bad += 1
                    self.buf, self.byte, self.nbits, self.ones = [], 0, 0, 0
                    continue
                if self.ones == 5:  # bit de bourrage
                    self.ones = 0
                    continue
                self.ones = 0
            if self.buf is None:
                continue
            self.byte |= bit << self.nbits  # octets transmis bit de poids faible d'abord
            self.nbits += 1
            if self.nbits == 8:
                self.buf.append(self.byte)
                self.byte, self.nbits = 0, 0
                if len(self.buf) > self.MAX_BYTES:
                    self.buf = None
        return out


def encode_frame(source, destination, info, path=()):
    """Trame UI AX.25 (octets, FCS compris) : sert aux essais (signal simulé)."""

    def addr(call, last):
        name, _, ssid = call.partition("-")
        b = [ord(c) << 1 for c in name.upper().ljust(6)[:6]]
        b.append(0x60 | ((int(ssid or 0) & 0x0F) << 1) | (1 if last else 0))
        return b

    calls = [destination, source] + list(path)
    body = []
    for k, c in enumerate(calls):
        body += addr(c, k == len(calls) - 1)
    body += [0x03, 0xF0] + list(info.encode("utf-8"))
    fcs = crc16_x25(body)
    return bytes(body + [fcs & 0xFF, fcs >> 8])


def frame_to_raw_bits(frame, preamble_flags=30, tail_flags=4):
    """Bits « tonalité » (après NRZI) d'une trame avec drapeaux et bourrage : pour le signal simulé."""
    bits = []
    for _ in range(preamble_flags):
        bits += [(FLAG >> i) & 1 for i in range(8)]
    ones = 0
    for byte in frame:
        for i in range(8):
            b = (byte >> i) & 1
            bits.append(b)
            if b:
                ones += 1
                if ones == 5:
                    bits.append(0)
                    ones = 0
            else:
                ones = 0
    for _ in range(tail_flags):
        bits += [(FLAG >> i) & 1 for i in range(8)]
    raw, level = [], 1
    for b in bits:
        if b == 0:
            level ^= 1
        raw.append(level)
    return raw
