"""Messages APRS (spécification APRS 1.01, chap. 14) : lecture seule.

Format : « :DESTINATAIRE: texte{n° » — destinataire sur 9 caractères complétés par des espaces, texte de 67
caractères au plus, numéro facultatif de 1 à 5 caractères. Un message numéroté attend un accusé (« ackN° ») du
destinataire ; ce logiciel n'émet jamais, il n'en envoie donc pas.

Les messages venus d'Internet sont remis sur l'air par les passerelles dans une trame « tierce »
(« }SOURCE>DEST,CHEMIN:info ») : l'expéditeur est celui de la trame intérieure, pas la passerelle.
"""

import re

_NUM = re.compile(r"^(.*)\{([A-Za-z0-9]{1,5})(?:\}[A-Za-z0-9]{0,5})?$", re.S)
_ACK = re.compile(r"^(ack|rej)([A-Za-z0-9]{1,5})(?:\}.*)?$")
_THIRD = re.compile(r"^\}([A-Za-z0-9]{1,9}(?:-[A-Za-z0-9]{1,2})?)>([^:]*):(.*)$", re.S)
_TELEMETRY = ("PARM.", "UNIT.", "EQNS.", "BITS.")


def unwrap(frame):
    """Trame intérieure d'une trame tierce (passerelle), sinon la trame telle quelle."""
    m = _THIRD.match(frame.get("info") or "")
    if not m:
        return frame
    path = m.group(2).split(",")
    return {"source": m.group(1), "destination": path[0], "path": path[1:], "info": m.group(3),
            "gateway": frame.get("source")}


def parse_message(frame):
    """Trame APRS -> dict (source, to, text, number, kind, gateway), ou None si ce n'est pas un message.

    kind : « message », « bulletin » (à tous : BLN…, NWS…), « accusé », « refus » ou « télémesure ».
    """
    fr = unwrap(frame)
    info = fr.get("info") or ""
    if len(info) < 11 or info[0] != ":" or info[10] != ":":
        return None
    to, body = info[1:10].strip(), info[11:].rstrip("\r\n")
    if not to:
        return None
    out = {"source": fr.get("source") or "?", "to": to, "text": body, "number": "", "kind": "message",
           "gateway": fr.get("gateway") or ""}
    ack = _ACK.match(body)
    if ack:
        out.update(kind="accusé" if ack.group(1) == "ack" else "refus", number=ack.group(2), text="")
        return out
    if body.startswith(_TELEMETRY):
        out["kind"] = "télémesure"
        return out
    if to.upper().startswith(("BLN", "NWS")):
        out["kind"] = "bulletin"
        return out
    m = _NUM.match(body)
    if m:
        out.update(text=m.group(1), number=m.group(2))
    return out


def base_call(call):
    """Indicatif sans SSID (F4XYZ-7 -> F4XYZ)."""
    return str(call or "").strip().upper().split("-", 1)[0]
