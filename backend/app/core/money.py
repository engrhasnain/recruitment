"""Exact money arithmetic for timesheets and invoices. Floats never decide a total."""
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def money(units, rate):
    """units x rate, rounded to the cent, half up."""
    return (Decimal(str(units)) * Decimal(str(rate))).quantize(CENT, ROUND_HALF_UP)


def total(lines):
    return sum((money(u, r) for u, r in lines), Decimal("0.00"))
