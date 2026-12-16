---
document_id: PUB-CMD-004
title: Orders, payment and statuses
version: 3
roles: customer
synthetic: true
---
## Placing an order
The cart holds references and quantities. When you confirm, the server reads the prices again, reserves the parts and then requests the payment. In the current version of ReLoop, payment is simulated (demonstration environment): no real amount is charged.

## Order statuses
Processing: stock reservation. Payment pending: the payment result is not yet known. Paid: the order is waiting to be prepared. In preparation, shipped, delivered: next steps. Payment refused: the reserved parts are returned to stock and you can order again. Cancellation in progress: the refund (simulated) and the return to stock are under way, then the order becomes cancelled. Cancelled: no part is reserved for you any more.

## Replaying an order
If the server's answer is lost, the same request replayed does not create a second order.

## “Bought together” discounts
Some parts are offered with a discount when they complete another purchase. The discount applies if the main product (the more expensive of the two) is in the same cart, or if you paid for it within the last 30 days (only once in this second case). The discounted quantity does not exceed that of the main product. The discount shown in the cart is computed by the server; it does not apply to all parts.
