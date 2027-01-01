"""Deterministic price-rule selection for Stator's multi-channel commerce.

All persisted prices are integer minor units. This module is intentionally
pure so checkout and admin preview can share exactly the same resolver.
"""
from dataclasses import dataclass
from datetime import datetime
from typing import Iterable


class PriceResolutionError(ValueError):
    pass


@dataclass(frozen=True)
class PriceContext:
    part_id: int
    buyer_segment: str
    buyer_organization_id: int | None
    seller_organization_id: int | None
    channel: str
    sale_mode: str
    quantity: int
    currency: str = "IRR"
    at: datetime | None = None


def _matches(rule: dict, context: PriceContext) -> bool:
    if not rule.get("is_active", True):
        return False
    if int(rule["part_id"]) != context.part_id:
        return False
    if rule.get("buyer_segment", "ANY") not in {"ANY", context.buyer_segment}:
        return False
    if rule.get("buyer_organization_id") not in (None, context.buyer_organization_id):
        return False
    if rule.get("seller_organization_id") not in (None, context.seller_organization_id):
        return False
    if rule.get("channel", "ANY") not in {"ANY", context.channel}:
        return False
    if rule.get("sale_mode", "ANY") not in {"ANY", context.sale_mode}:
        return False
    if str(rule.get("currency", context.currency)).upper() != context.currency.upper():
        return False
    if context.quantity < int(rule.get("min_quantity", 1)):
        return False
    maximum = rule.get("max_quantity")
    if maximum is not None and context.quantity > int(maximum):
        return False
    at = context.at or datetime.utcnow()
    start, end = rule.get("effective_from"), rule.get("effective_to")
    if start is not None and at < start:
        return False
    if end is not None and at >= end:
        return False
    return True


def _specificity(rule: dict) -> tuple:
    # Contract/customer and seller-specific rules outrank general lists.
    return (
        1 if rule.get("buyer_organization_id") is not None else 0,
        1 if rule.get("seller_organization_id") is not None else 0,
        1 if rule.get("buyer_segment", "ANY") != "ANY" else 0,
        1 if rule.get("channel", "ANY") != "ANY" else 0,
        1 if rule.get("sale_mode", "ANY") != "ANY" else 0,
        int(rule.get("min_quantity", 1)),
        int(rule.get("priority", 0)),
    )


def resolve_price_rule(rules: Iterable[dict], context: PriceContext) -> dict:
    candidates = [rule for rule in rules if _matches(rule, context)]
    if not candidates:
        raise PriceResolutionError("No effective price rule matches this buyer, seller and channel")
    ranked = sorted(candidates, key=_specificity, reverse=True)
    best_rank = _specificity(ranked[0])
    tied = [rule for rule in ranked if _specificity(rule) == best_rank]
    if len(tied) != 1:
        ids = sorted(int(rule["id"]) for rule in tied)
        raise PriceResolutionError(f"Ambiguous price rules at equal specificity: {ids}")
    selected = tied[0]
    price = int(selected["unit_price_minor"])
    if price < 0:
        raise PriceResolutionError("Price cannot be negative")
    return {
        "rule_id": int(selected["id"]),
        "price_list_id": int(selected["price_list_id"]),
        "price_list_version": int(selected.get("price_list_version", 1)),
        "unit_price_minor": price,
        "currency": context.currency.upper(),
        "contract_reference": selected.get("contract_reference") or "",
    }
