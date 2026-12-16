---
document_id: PROC-LOG-005
title: Pick-up by the courier and cancellation of a paid order
version: 1
roles: admin, logistics, sales, analyst
synthetic: true
---
## Pick-up by the courier
Moving an order from “in preparation” to “shipped” means the courier has taken the parcel: the reserved stock is consumed and the delivery ticket moves to “picked up”. From then on, the customer can no longer cancel.

## Cancellation of a paid order
Before pick-up, the customer, a sales person or an administrator can cancel with a mandatory reason. The order moves to “cancellation in progress” and logistics can no longer ship it. Then the payment is refunded in simulation and the stock is returned, and the order becomes “cancelled”. The operation can be replayed: two simultaneous requests refund only once.

## Failed cancellation
If the parcel is picked up at the same moment, the cancellation can fail after the refund: the saga moves to “compensation failed” with the message “refunded but parcel picked up”. It is visible in the administration diagnostics, and the stock must be checked by hand.
