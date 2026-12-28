"""Postes simulés au niveau du port série (tests sans matériel) : Yaesu CAT ASCII et Yaesu CAT 5 octets."""

import time

from wefax_station.radio.yaesu import YAESU_MODELS


class FakeYaesuAscii:
    """Répond comme un FT-991A (ou autre modèle ASCII) : FA, MD0, GT0, NR0, BC0, PA0, RA0, SM0, ID."""

    def __init__(self, model_id="0670", baud=38400):
        self.model_id = model_id
        self.baud = baud
        self.freq = 14070000
        self.state = {"MD0": "2", "GT0": "3", "NR0": "1", "BC0": "1", "PA0": "0", "RA0": "0"}
        self.out = bytearray()
        self.log = []
        self.tx_seen = False

    def handle(self, data, baud):
        if baud != self.baud:
            return  # mauvais débit : le poste ne comprend rien
        for cmd in data.decode("ascii", errors="ignore").split(";"):
            cmd = cmd.strip()
            if not cmd:
                continue
            self.log.append(cmd)
            if cmd.startswith("TX") or cmd.startswith("MX"):
                self.tx_seen = True
            if cmd == "FA":
                self.out += f"FA{self.freq:09d};".encode()
            elif cmd.startswith("FA") and len(cmd) > 2:
                self.freq = int(cmd[2:])
            elif cmd == "ID":
                self.out += f"ID{self.model_id};".encode()
            elif cmd == "SM0":
                self.out += b"SM0120;"
            elif cmd[:3] in self.state:
                if len(cmd) == 3:
                    self.out += f"{cmd}{self.state[cmd]};".encode()
                else:
                    self.state[cmd[:3]] = cmd[3:]


class FakeYaesuLegacy:
    """Répond comme un FT-817 : lecture fréquence/mode (0x03), réglage fréquence (0x01), mode (0x07), RX (0xE7)."""

    def __init__(self, baud=9600):
        self.baud = baud
        self.freq_10hz = 1407000
        self.mode = 0x01
        self.out = bytearray()
        self.frames = []

    def handle(self, data, baud):
        if baud != self.baud:
            return
        for i in range(0, len(data) - 4, 5):
            f = bytes(data[i : i + 5])
            self.frames.append(f)
            op = f[4]
            if op == 0x03:
                s = f"{self.freq_10hz:08d}"
                self.out += bytes([int(s[k : k + 2], 16) for k in (0, 2, 4, 6)] + [self.mode])
            elif op == 0x01:
                self.freq_10hz = int("".join(f"{b:02x}" for b in f[:4]))
            elif op == 0x07:
                self.mode = f[0]
            elif op == 0xE7:
                self.out += bytes([0x07])


class FakeIcom705:
    """Répond comme un IC-705 en CI-V (adresse A4) : fréquence 0x03/0x05, mode 0x04/0x06, S-mètre 0x15 02,
    OVF 0x15 07, P.AMP 0x16 02, ATT 0x11, gain RF 0x14 02 (BCD 0000–0255) ; FB pour les autres réglages.
    Les commandes d'émission (0x1C sauf lecture et arrêt de l'accordeur, 0x17) sont notées dans `tx_seen` : un test doit vérifier qu'il reste
    faux. `vfo_hz` peut être modifié par le test pour simuler l'opérateur qui tourne le bouton."""

    def __init__(self, addr=0xA4, baud=19200, vfo_hz=10098900):
        self.addr = addr
        self.baud = baud
        self.vfo_hz = int(vfo_hz)
        self.mode = 0x01
        self.data_mode = 0
        self.smeter = 0x0095
        self.preamp = 1
        self.att = 0
        self.rf_gain = 255
        self.out = bytearray()
        self.frames = []
        self.tx_seen = False
        self.tuner = 0

    @staticmethod
    def _bcd_le(value, nbytes):
        s = f"{int(value):0{2 * nbytes}d}"
        return [int(s[i - 2 : i], 16) for i in range(len(s), 0, -2)]

    @staticmethod
    def _from_bcd_le(data):
        hz, mult = 0, 1
        for b in data:
            hz += (b & 0x0F) * mult
            mult *= 10
            hz += ((b >> 4) & 0x0F) * mult
            mult *= 10
        return hz

    def _reply(self, payload):
        self.out += bytes([0xFE, 0xFE, 0xE0, self.addr] + list(payload) + [0xFD])

    def handle(self, data, baud):
        if baud != self.baud:
            return
        for raw in bytes(data).split(b"\xfd"):
            p = raw.find(b"\xfe\xfe")
            if p < 0 or len(raw) < p + 5:
                continue
            f = list(raw[p + 2 :])
            if f[0] != self.addr:
                continue
            cmd = f[2:]
            self.frames.append(cmd)
            c = cmd[0]
            if cmd == [0x1C, 0x01]:  # 2.48.0 — lecture de l'accordeur
                self._reply([0x1C, 0x01, self.tuner])
            elif cmd == [0x1C, 0x01, 0x00]:
                self.tuner = 0
                self._reply([0xFB])
            elif c in (0x1C, 0x17):
                self.tx_seen = True
                self._reply([0xFB])
            elif c == 0x03:
                self._reply([0x03] + self._bcd_le(self.vfo_hz, 5))
            elif c == 0x05:
                self.vfo_hz = self._from_bcd_le(cmd[1:6])
                self._reply([0xFB])
            elif c == 0x04:
                self._reply([0x04, self.mode, 0x01])
            elif c == 0x06:
                self.mode = cmd[1] if len(cmd) > 1 else self.mode
                self._reply([0xFB])
            elif c == 0x15 and len(cmd) >= 2 and cmd[1] == 0x02:
                self._reply([0x15, 0x02] + [int(f"{self.smeter:04d}"[:2], 16), int(f"{self.smeter:04d}"[2:], 16)])
            elif c == 0x15 and len(cmd) >= 2 and cmd[1] == 0x07:
                self._reply([0x15, 0x07, 0x00])
            elif c == 0x16 and len(cmd) == 2 and cmd[1] == 0x02:
                self._reply([0x16, 0x02, self.preamp])
            elif c == 0x16 and len(cmd) >= 3 and cmd[1] == 0x02:
                self.preamp = cmd[2]
                self._reply([0xFB])
            elif c == 0x11 and len(cmd) == 1:
                self._reply([0x11, self.att])
            elif c == 0x11:
                self.att = cmd[1]
                self._reply([0xFB])
            elif c == 0x1A and len(cmd) == 2 and cmd[1] == 0x06:
                self._reply([0x1A, 0x06, self.data_mode, 0x01])
            elif c == 0x1A and len(cmd) >= 3 and cmd[1] == 0x06:
                self.data_mode = cmd[2]
                self._reply([0xFB])
            elif c == 0x14 and len(cmd) == 2 and cmd[1] == 0x02:
                s = f"{self.rf_gain:04d}"
                self._reply([0x14, 0x02, int(s[:2], 16), int(s[2:], 16)])
            elif c == 0x14 and len(cmd) >= 4 and cmd[1] == 0x02:
                self.rf_gain = int(f"{cmd[2]:02x}{cmd[3]:02x}")
                self._reply([0xFB])
            else:
                self._reply([0xFB])


# 2.35.0 — simulateurs plus stricts : chaque modèle refuse ce que le vrai refuse (« NG » ou « ?; »), pour ne plus
# déclarer compatible un poste que le programme ne saurait pas commander. D'après les manuels CAT / CI-V et Hamlib.
class FakeIcom(FakeIcom705):
    """Icom quelconque : adresse, atténuateurs admis, nombre de préamplis, commandes absentes. Écho USB en option."""

    MODELS = {  # nom : (adresse, vitesse, atténuateurs, préamplis, commandes refusées)
        "IC-705": (0xA4, 19200, (0x20,), 2, ()),
        "IC-7300": (0x94, 19200, (0x20,), 2, ()),
        "IC-7300MK2": (0xB6, 115200, (0x20,), 2, ()),
        "IC-7610": (0x98, 115200, tuple(int(str(x), 16) for x in range(3, 46, 3)), 2, ()),
        "IC-7600": (0x7A, 19200, (0x06, 0x12, 0x18), 2, ((0x15, 0x07),)),
        "IC-7100": (0x88, 19200, (0x12,), 2, ((0x15, 0x07),)),
        "IC-9100": (0x7C, 19200, (0x20,), 2, ((0x15, 0x07),)),
        "IC-7200": (0x76, 19200, (0x20,), 1, ((0x15, 0x07), (0x1A, 0x06))),
    }

    def __init__(self, model, echo=False):
        self.addr_model = self.MODELS[model]
        super().__init__(addr=self.addr_model[0], baud=self.addr_model[1], vfo_hz=14070000)
        self.model, self.echo = model, echo
        self.regs = {(0x16, 0x12): [2], (0x16, 0x22): [0], (0x16, 0x40): [1], (0x16, 0x41): [1], (0x16, 0x48): [0],
                     (0x1A, 0x03): [0x14], (0x14, 0x07): [0, 0x90], (0x14, 0x08): [1, 0x28], (0x14, 0x01): [0, 0]}
        self.fil = 2
        self.menu_writes = []

    def handle(self, data, baud):
        if baud != self.baud:
            return
        for raw in bytes(data).split(b"\xfd"):
            p = raw.find(b"\xfe\xfe")
            if p < 0 or len(raw) < p + 5:
                continue
            f = list(raw[p + 2 :])
            if self.echo:
                self.out += raw[p:] + b"\xfd"
            if f[0] not in (self.addr, 0):
                continue
            cmd = f[2:]
            key = tuple(cmd[:2])
            if key in self.addr_model[4]:
                self._reply([0xFA])
            elif key == (0x19, 0):
                self._reply([0x19, 0, self.addr_model[0]])
            elif f[0] == 0:
                continue
            elif cmd[0] == 0x27:
                self._reply([0xFA])
            elif key == (0x1A, 0x05):
                if self.model == "IC-705" and len(cmd) == 4:
                    self._reply(cmd + ([0x01, 0x28] if cmd[3] == 0x10 else [0]))
                elif len(cmd) > 4:
                    self.menu_writes.append(cmd)
                    self._reply([0xFB])
                else:
                    self._reply([0xFA])
            elif key in self.regs:
                if len(cmd) == 2:
                    self._reply(cmd + self.regs[key])
                else:
                    self.regs[key] = cmd[2:]
                    self._reply([0xFB])
            elif cmd[0] == 0x04:
                self._reply([0x04, self.mode, self.fil])
            elif cmd[0] == 0x06:
                self.mode, self.fil = cmd[1], (cmd[2] if len(cmd) > 2 else self.fil)
                self._reply([0xFB])
            elif key == (0x1A, 0x06):
                if len(cmd) == 2:
                    self._reply([0x1A, 0x06, self.data_mode, self.fil])
                else:
                    self.data_mode, self.fil = cmd[2], cmd[3]
                    self._reply([0xFB])
            elif cmd[0] == 0x11 and len(cmd) > 1 and cmd[1] and cmd[1] not in self.addr_model[2]:
                self._reply([0xFA])
            elif key == (0x16, 0x02) and len(cmd) > 2 and cmd[2] > self.addr_model[3]:
                self._reply([0xFA])
            else:
                super().handle(bytes([0xFE, 0xFE] + f + [0xFD]), baud)


class FakeYaesu(FakeYaesuAscii):
    """Yaesu ASCII : nombre de chiffres de FA, format SH, préamplis, RTS exigé ou non ; « ?; » pour tout refus."""

    MODELS = {  # nom : (identifiant, chiffres FA, début SH, chiffres après SH0, largeur attendue, préamplis)
        "FT-991A": ("0670", 9, "SH0", 2, "17", 2),
        "FT-891": ("0650", 9, "SH0", 3, "117", 1),
        "FTDX10": ("0761", 9, "SH0", 3, "018", 2),
        "FT-710": ("0800", 9, "SH0", 3, "018", 2),
        "FTDX101D": ("0681", 9, "SH0", 3, "018", 2),
        "FT-950": ("0310", 8, "SH0", 2, "13", 2),
        "FTDX3000": ("0460", 8, "SH0", 2, "16", 2),
        "FT-450": ("0241", 8, "SH0", 2, None, 1),
    }

    def __init__(self, model, baud=38400, needs_rts=False):
        mid, self.digits, _sh, self.sh_len, self.sh_ok, self.pre = self.MODELS[model]
        super().__init__(mid, baud)
        self.model, self.needs_rts, self.rejected = model, needs_rts, []
        self.width, self.narrow = "0" * self.sh_len, "1"

    def handle(self, data, baud):
        if baud != self.baud:
            return
        for cmd in data.decode("ascii", errors="ignore").split(";"):
            if not cmd or not cmd.isalnum() or not cmd.isascii():
                continue  # octets CI-V de la recherche automatique : ignorés
            ok = True
            if cmd.startswith("FA") and len(cmd) > 2:
                ok = len(cmd) == 2 + self.digits
                if ok:
                    self.freq = int(cmd[2:])
            elif cmd == "FA":
                self.out += f"FA{self.freq:0{self.digits}d};".encode()
            elif cmd.startswith("SH0"):
                if len(cmd) == 3:
                    self.out += f"SH0{self.width};".encode()
                else:
                    ok = len(cmd) == 3 + self.sh_len
                    self.width = cmd[3:] if ok else self.width
            elif cmd.startswith("NA0") and len(cmd) == 4:
                self.narrow = cmd[3]
            elif cmd.startswith("PA0") and len(cmd) == 4 and int(cmd[3]) > self.pre:
                ok = False
            elif cmd[:3] in self.state or cmd in ("ID", "SM0") or cmd[:2] in ("TX", "MX"):
                super().handle((cmd + ";").encode(), baud)
            else:
                ok = False
            if not ok:
                self.rejected.append(cmd)
                self.out += b"?;"


class FakeYaesuLegacyAck(FakeYaesuLegacy):
    """FT-817 : un octet d'accusé après chaque réglage, comme le vrai."""

    def handle(self, data, baud):
        super().handle(data, baud)
        if baud == self.baud and len(data) == 5 and data[4] in (0x01, 0x07):
            self.out += b"\x00"


class FakePttPort:
    """Port « Standard » d'un Yaesu : ne répond à rien ; RTS ou DTR levée = émission."""

    ptt_lines = True

    def __init__(self):
        self.out, self.tx_seen, self.opened = bytearray(), False, 0

    def handle(self, data, baud):
        pass


class FakeSerial:
    """Remplace serial.Serial : relie un port nommé à un poste simulé."""

    RIGS = {}
    BUSY = set()  # 2.22.4 — ports tenus par un « autre programme » : ouverture refusée comme sous Windows

    def __init__(self, port=None, baudrate=9600, timeout=0.25, write_timeout=0.25, **kw):
        if port in self.BUSY:
            raise PermissionError(13, "Accès refusé.", None, 5)
        if port not in self.RIGS:
            raise OSError(f"port {port} introuvable")
        self.rig = self.RIGS[port]
        self.baudrate = baudrate
        self.is_open = True
        if hasattr(self.rig, "opened"):
            self.rig.opened += 1
        self.dtr = self.rts = False

    def __setattr__(self, name, value):
        # 2.35.0 — ligne levée sur un poste réglé « émission par DTR / RTS » : vue comme une émission
        object.__setattr__(self, name, value)
        if name in ("dtr", "rts") and value and name in getattr(self.rig, "ptt_by", ("dtr", "rts") if getattr(
                self.rig, "ptt_lines", False) else ()):
            self.rig.tx_seen = True

    @property
    def in_waiting(self):
        return len(self.rig.out)

    def reset_input_buffer(self):
        self.rig.out.clear()

    def write(self, data):
        if getattr(self.rig, "needs_rts", False) and not self.rts:
            return len(data)  # Yaesu, menu CAT RTS = ENABLE : muet tant que RTS est basse
        if getattr(self.rig, "needs_dtr", False) and not self.dtr:
            return len(data)
        self.rig.handle(bytes(data), self.baudrate)
        return len(data)

    def flush(self):
        pass

    def read(self, n=1):
        if not self.rig.out:
            time.sleep(0.002)  # 2.24.0 — comme un vrai port : une lecture à vide attend (pas de boucle à vide)
        d = bytes(self.rig.out[:n])
        del self.rig.out[:n]
        return d

    def read_until(self, term=b";"):
        i = self.rig.out.find(term)
        if i < 0:
            return self.read(len(self.rig.out))
        return self.read(i + len(term))

    def close(self):
        self.is_open = False


class FakePortInfo:
    def __init__(self, device, description, vid=None):
        self.device = device
        self.description = description
        self.manufacturer = "Silicon Labs"
        self.vid = vid


def model_name(model_id):
    return YAESU_MODELS.get(model_id, model_id)
