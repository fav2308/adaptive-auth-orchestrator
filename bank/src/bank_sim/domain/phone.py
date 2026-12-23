"""Phone numbers shown to the customer: masked, never in full."""


def mask_phone(e164: str) -> str | None:
    """``+5511555000001`` -> ``(11) •••••-0001`` (the area code and the last 4 digits only).

    ``None`` for anything that is not a Brazilian (+55) number with an area code.
    """
    if not e164.startswith("+55") or not e164[1:].isdigit():
        return None
    national = e164[3:]
    if len(national) not in (10, 11):
        return None
    area, local = national[:2], national[2:]
    return f"({area}) {'•' * (len(local) - 4)}-{local[-4:]}"
