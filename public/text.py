"""Short plain-text answers for SMS and USSD.

SMS replies are fitted to ONE message (160 GSM-7 characters, or 70 if the text needs
Unicode): each extra part costs money and can arrive out of order. USSD screens are
limited to USSD_LIMIT characters.
"""
from .sms import fits_one_sms, single_sms_limit, truncate

USSD_LIMIT = 182


def _initials(name: str) -> str:
    """'Ada Chioma Example' -> 'A.C. Example' (keeps the surname whole)."""
    parts = name.split()
    if len(parts) < 2:
        return name
    return "".join(p[0] + "." for p in parts[:-1]) + " " + parts[-1]


def lookup_text(result: dict, sms: bool = False) -> str:
    r = result["result"]
    if r == "rate_limited":
        return result["message"]
    if r == "unconfirmed":
        full = (f"NOT CONFIRMED. Do not pay or hand over documents. "
                f"Call control room {result['control_room_phone']}.")
        if not sms or fits_one_sms(full):
            return full
        return f"NOT CONFIRMED. Do not pay. Call {result['control_room_phone']}."
    active = result["status"] == "active"
    if not active:
        head = f"WARNING: officer is {result['status_label'].upper()}"
    elif result["card_valid"]:
        head = "CONFIRMED"
    else:
        head = "WARNING: ID card NOT valid"
    if result["card_valid"]:
        card = f"Card valid to {result['card_expires']}"
    else:
        card = "Card NOT valid" if not active else "Do not rely on the card: call the station"
    full = (f"{head}: {result['rank']} {result['name']}, {result['service_number']}, "
            f"{result['station']}. {card}. Station line {result['station_phone']}.")
    if not sms or fits_one_sms(full):
        return full
    # Shorten step by step. The verdict, service number and station phone always stay.
    if not active:
        head = result["status_label"].upper()
    else:
        head = "CONFIRMED" if result["card_valid"] else "WARNING: CARD NOT VALID"
    card = "Card OK" if result["card_valid"] else ("Card NOT valid" if not active else "Call stn to check")
    name, station = result["name"], result["station"]
    for name in (name, _initials(name), name.split()[-1] if name.split() else name):
        text = (f"{head}: {result['rank']} {name}, {result['service_number']}, {station}. "
                f"{card}. Stn {result['station_phone']}")
        if fits_one_sms(text):
            return text
    tail = f". {card}. Stn {result['station_phone']}"
    room = single_sms_limit(text) - len(tail)
    return truncate(f"{head}: {result['rank']} {name}, {result['service_number']}, {station}", room) + tail


def report_status_text(report) -> str:
    if report is None:
        return "No report found with that reference."
    msg = f"{report.reference}: {report.get_status_display()}."
    if report.public_update:
        msg += f" {report.public_update}"
    return msg


def fit_sms(text: str) -> str:
    return text if fits_one_sms(text) else truncate(text, single_sms_limit(text))


def fit_ussd(text: str) -> str:
    return truncate(text, USSD_LIMIT)
