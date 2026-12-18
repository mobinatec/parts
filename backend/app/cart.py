"""Shared cart-availability policy for catalog display and order creation."""


def cart_available(part) -> bool:
    """Treat a disabled flag as intentional only when an admin supplied a reason.

    Older product rows may contain cart_enabled=False from legacy/default data.
    Admin UI requires a customer-facing reason for every intentional opt-out.
    """
    if bool(getattr(part, "cart_enabled", True)):
        return True
    return not bool(str(getattr(part, "cart_disabled_reason", "") or "").strip())
