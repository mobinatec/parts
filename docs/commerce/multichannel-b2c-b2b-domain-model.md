# Stator multi-channel B2C/B2B commerce domain model

## Purpose and invariants

Stator is a multi-party commerce network, not a single storefront. The same account may hold multiple verified business roles. A buyer/seller role is resolved for each transaction from the acting organization and transaction context; it is never inferred solely from the user's global login role.

Every commercial transaction must persist an immutable snapshot of:
- buyer party and buyer role at purchase time;
- seller party and seller role;
- channel and transaction class;
- fulfillment source and warehouse;
- pricing rule, price-list/contract version and quantity tier;
- unit price, discounts, tax, shipping, currency and total;
- commission/fee allocation and settlement terms;
- source listing/RFQ/auction/tender identifiers where applicable.

A price displayed in a UI is indicative. The server resolves and revalidates price and availability during quote acceptance/checkout. A confirmed order never recalculates historical prices when a price list or contract changes.

## Parties and capabilities

| Party | Buyer capability | Seller capability | Other capability |
|---|---|---|---|
| Customer | Retail B2C | Only when explicitly onboarded as a business seller | End-user |
| Shopkeeper | B2B wholesale/professional; optionally B2C | Marketplace retail and B2B offers | Store/organization |
| Supplier | B2B procurement | Wholesale and negotiated supply | RFQ responder |
| Repair shop / technician | B2B professional procurement; may also buy retail where allowed | Parts and/or repair services if enabled | Workshop jobs, vehicle context |
| Marketer | Not implied | Not implied | Attributed referral and contract-based commission |
| Stator platform/store | May procure | Direct retail and B2B supply | Marketplace operator, payment orchestration, platform commission |

A user can belong to multiple organizations and have multiple memberships/roles. Organization verification, seller activation and permissions are separate from login identity.

## Transaction axes

Every order/quote line must distinguish these dimensions (do not collapse them into one role enum):

- `channel`: `STATOR_DIRECT`, `MARKETPLACE_STORE`, `SUPPLIER_DIRECT`, `WORKSHOP`, `RFQ`, `AUCTION`, `TENDER`.
- `buyer_segment`: `CUSTOMER_RETAIL`, `REPAIR_PROFESSIONAL`, `SHOPKEEPER`, `SUPPLIER`, or a versioned contract segment.
- `seller_type`: `STATOR`, `SUPPLIER`, `SHOPKEEPER`, `WORKSHOP`.
- `sale_mode`: `RETAIL`, `WHOLESALE`, `CONTRACT`, `NEGOTIATED`, `AUCTION`, `TENDER_AWARD`.
- `fulfillment_mode`: seller warehouse, Stator warehouse, drop-ship supplier, workshop pickup/delivery, or an explicitly supported split shipment.
- `transaction_origin`: storefront checkout, B2B portal, accepted quote, auction award, tender award, admin/manual order.

The supported route matrix is:

| Buyer | Seller | Retail | Wholesale / contract | RFQ / negotiation |
|---|---|---:|---:|---:|
| Customer | Supplier | Yes, if supplier exposes retail offer | No by default | Optional |
| Customer | Stator store | Yes | No by default | Optional |
| Customer | Shopkeeper | Yes, if offer is retail-enabled | No by default | Optional |
| Customer | Repair shop | Workshop service/parts checkout | No by default | Workshop quote |
| Shopkeeper | Supplier | Not default | Yes | Yes |
| Repair shop | Supplier | Not default | Yes | Yes |
| Repair shop | Shopkeeper | Not default | Yes, if seller enables B2B | Yes |
| Repair shop | Stator store | Not default | Yes | Yes |
| Shopkeeper | Stator store | Not default | Yes | Yes |
| Shopkeeper | Shopkeeper | If explicitly enabled | Yes, if both organizations eligible | Yes |
| Supplier | Supplier / Stator | Not default | Only via configured procurement/reseller contract | Yes |

The matrix is configuration-driven and permission-checked. Unsupported routes must fail closed, not silently fall back to retail price.

## Pricing engine

Replace the current single wholesale-price threshold and global last-write-wins policy as the long-term source of truth with versioned price lists and rules. Existing fields remain compatibility inputs during migration only.

A price list/rule is scoped by:
- seller organization and listing/product;
- buyer segment or named buyer/organization;
- channel and sale mode;
- currency and tax treatment;
- minimum/maximum quantity and tier;
- effective-from / effective-until;
- contract/version, geography or delivery condition where needed;
- priority and explicit stacking policy.

Recommended resolution sequence:
1. Validate seller listing, buyer organization status and route permission.
2. Find an active, applicable signed contract for the buyer/seller pair.
3. Resolve an explicitly assigned buyer-specific price list.
4. Resolve buyer-segment + channel price list.
5. Resolve quantity break/wholesale tier for that applicable list.
6. Apply only explicitly stackable promotions/coupons.
7. Add separately calculated shipping/tax/fees and commission allocation.
8. Persist the exact rule IDs, versions and calculated amounts on the quote/order line.

The resolver must reject ambiguous equal-priority rules. A more general rule must never override a more specific valid buyer contract. All money is integer minor units in ERP events/ledger and Decimal in commerce calculations; currency and rial/toman conversion must be explicit. No float arithmetic for settlement.

Example only: one SKU may have consumer retail 1,000,000 IRR, repair-shop price 900,000 IRR, shopkeeper price 850,000 IRR, and 20+ quantity tier 800,000 IRR. These are distinct rules, not fields that overwrite one another.

## RFQ and negotiated B2B buying

An RFQ is a buyer-owned request containing product/specification, quantity, delivery location/window, acceptable condition/brand, payment terms and quote expiry. It can be sent to selected or eligible suppliers and shopkeepers. Each seller submits a versioned quote with unit price, quantity availability, lead time, shipping, warranty, validity and terms. The buyer compares and accepts one quote or permitted split awards. Acceptance creates an order with a locked quote snapshot and idempotent source reference.

RFQ is not an auction: the buyer may choose based on price, delivery, warranty, rating and terms, with explicit approval/audit.

## Auctions

Auction is a seller-initiated, time-bounded sale campaign for a defined lot/quantity. It has reserve/minimum price, bid increment, start/end time, eligibility/deposit rules where configured, bid history, anti-sniping extension policy, cancellation rules and deterministic winner selection. The winning bid creates an award awaiting buyer/seller confirmation/payment; only then is an order created and stock reserved. Bid changes and winner calculation are auditable. No bid may be edited or deleted silently.

## Tenders

Tender is a buyer-initiated procurement process. The buyer publishes scope/specification, quantities, delivery schedule/location, compliance requirements, evaluation criteria, submission deadline and optional bid security. Suppliers submit sealed/versioned offers. The system enforces confidentiality until the deadline, then opens offers under configured roles, evaluates technical/commercial criteria, records award rationale and approvals, and converts the awarded lot/lines into purchase orders. A tender may be single- or multi-award and may allow partial quantities only when stated in its rules.

## Orders, inventory and finance ownership

Parts/Stator remains system of record for customer checkout, seller listings, offer/quote/auction/tender lifecycle, order commercial status and verified payment-provider results. ERP remains system of record for physical stock, reservations/movements, inventory valuation, accounting journals, partner receivables/payables, commissions accrued and seller/marketer settlements.

Every order line must map to exactly one seller, source listing and ERP item/warehouse route. Multi-seller baskets become seller-fulfillment suborders while preserving a parent checkout. A line cannot be paid/confirmed as fulfillable until its required ERP reservation is acknowledged when reservation mode is enabled. Direct-catalog and marketplace-offer lines must use the same reservation contract; no unsupported marketplace bypass.

Lifecycle:
- quote/order confirmation -> reserve stock per seller/warehouse;
- payment verified -> customer advance / gateway clearing journal;
- dispatch/fulfillment -> issue stock and allocate seller payable, platform commission and any marketer commission from immutable contract snapshots;
- cancellation before dispatch -> release reservation and reverse applicable pre-fulfillment accounting;
- return after dispatch -> inspection receipt; accepted return restocks only after approval and posts inventory/accounting reversal;
- settlement -> calculate from posted, unreserved payable by seller, contract version and deductions; approval reserves payable; payment recording requires bank/cash account and verified external transfer reference;
- reconciliation -> compare Parts order/payment/fulfillment facts with ERP journals, stock movements, seller payables and payouts; unresolved mismatches go to a review queue.

ERP does not claim to initiate a bank transfer without a connected bank execution integration. Marking a payout paid is evidence of an external transfer, not the transfer itself.

## Commission and marketer attribution

Commission is a separate contract allocation, not a hard-coded storefront percentage. Snapshot the platform fee, seller net, payment fee, shipping allocation, marketer/referral rate, bonus rules and responsible party on each order line. A marketer earns only when the attributable qualifying event occurs (configurable: paid, fulfilled, or return window closed); cancellations/refunds reverse or claw back the related accrual. No double commission across referral and seller channels. Settlement batches must show gross, deductions, reversals, net and source orders.

## ERP operating views

Finance:
- B2C receipts and refunds;
- B2B customer receivables, supplier payables and credit terms;
- seller payable by seller, channel, contract and currency;
- platform commission and marketer commissions;
- settlement requests, approvals, deductions, bank payout evidence and reconciliation;
- RFQ/auction/tender commitments versus actual orders.

Inventory:
- stock by owner/seller, SKU, warehouse and condition;
- reserved, available-to-promise, in-transit, damaged/inspection and returned quantities;
- purchase orders, partial receipts, supplier returns and cost layers;
- seller drop-ship and Stator-fulfilled stock kept distinct;
- reconciliation by source order/line and ERP movement.

## Required acceptance tests

1. A customer buying the same SKU from a supplier, Stator and a shopkeeper receives the correct seller-specific retail offer and separate seller payable.
2. A repair shop buying from a supplier, shopkeeper and Stator receives the correct B2B price list and terms for each route.
3. A shopkeeper buying from a supplier receives wholesale tier pricing and minimum-order validation.
4. Quantity break boundaries, buyer-specific contract precedence, expired rules, currency and coupon stacking are deterministic.
5. A single basket containing offers from multiple sellers creates correct seller suborders, independent reservations, commissions and settlements.
6. RFQ invitations, seller quotes, revisions, split award, acceptance and expiry are idempotent and auditable.
7. Auction bids, reserve price, close-time race, winner, payment expiry and fallback winner are deterministic and auditable.
8. Tender sealed submissions, deadline lock, evaluation, award approvals and purchase-order conversion enforce confidentiality and permissions.
9. Marketer attribution, commission accrual, cancellation, refund and clawback reconcile to ERP.
10. Stock reservation/fulfillment/return and finance journals reconcile per order line with no duplicate posting or legacy double-decrement.
11. Every route and price is rejected when the acting organization lacks verified membership/permission.
12. Existing B2C checkout and current listings remain backward-compatible during staged migration.

## Current implementation gap (baseline audit)

The current Parts code has:
- a single `User.role` field rather than first-class multi-organization memberships;
- `Part.wholesale_price` plus one `wholesale_min_qty`, not segment/channel price lists and quantity tiers;
- `PricingPolicy` with one policy per scope and a last-write-wins resolver;
- marketplace offers with one public `price`, no buyer-segment-specific price;
- RFQ/Quote limited to a part, quantity, supplier quote and basic buyer acceptance path; no tender/auction lifecycle;
- order lines that record seller store and commission but do not fully snapshot buyer segment, channel, pricing rule, contract version, marketer attribution and fulfillment source;
- ERP inventory reservation mode documented as feature-flagged and marketplace-offer lines explicitly unsupported;
- finance contract identifiers/configuration without complete contract-driven calculation across all buyer/seller/channel scenarios.

These are migration gaps, not features to be assumed operational. Production enablement must follow the acceptance tests and integration rollout gates; do not turn on inventory reservation or change production pricing globally before the relevant mappings and tests pass.
