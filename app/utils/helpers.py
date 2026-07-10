"""Pure helper functions — document numbering and GST math."""
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

TWO = Decimal("0.01")


def money(value: Decimal | float | int) -> Decimal:
    return Decimal(str(value)).quantize(TWO, rounding=ROUND_HALF_UP)


def gen_number(prefix: str, seq: int) -> str:
    """e.g. INV-20260708-0001"""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
    return f"{prefix}-{stamp}-{seq:04d}"


def line_total(rate: Decimal, qty: Decimal, discount_pct: Decimal) -> Decimal:
    gross = Decimal(str(rate)) * Decimal(str(qty))
    disc = gross * Decimal(str(discount_pct)) / Decimal("100")
    return money(gross - disc)


def split_gst(taxable: Decimal, gst_rate: Decimal, inter_state: bool) -> dict:
    """Return cgst/sgst/igst for a taxable value.

    Intra-state splits GST into equal CGST + SGST; inter-state uses IGST.
    """
    tax = money(Decimal(str(taxable)) * Decimal(str(gst_rate)) / Decimal("100"))
    if inter_state:
        return {"cgst": money(0), "sgst": money(0), "igst": tax}
    half = money(tax / 2)
    return {"cgst": half, "sgst": money(tax - half), "igst": money(0)}
