"""Short plain-text answers for SMS and USSD (fit in ~160 characters where possible)."""


def lookup_text(result: dict) -> str:
    r = result["result"]
    if r == "rate_limited":
        return result["message"]
    if r == "unconfirmed":
        return (f"NOT CONFIRMED. Do not pay or hand over documents. "
                f"Call control room {result['control_room_phone']}.")
    head = "CONFIRMED" if result["status"] == "active" else f"WARNING: officer is {result['status_label'].upper()}"
    card = f"Card valid to {result['card_expires']}" if result["card_valid"] else "Card NOT valid"
    return (f"{head}: {result['rank']} {result['name']}, {result['service_number']}, "
            f"{result['station']}. {card}. Station line {result['station_phone']}.")


def report_status_text(report) -> str:
    if report is None:
        return "No report found with that reference."
    msg = f"{report.reference}: {report.get_status_display()}."
    if report.public_update:
        msg += f" {report.public_update}"
    return msg
