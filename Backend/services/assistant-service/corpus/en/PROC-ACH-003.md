---
document_id: PROC-ACH-003
title: Preparing and approving a purchase
version: 1
roles: admin, sales, logistics, analyst
synthetic: true
---
## Draft
A purchase draft is computed within a given budget from the repair requests that are not yet satisfied. Suppliers are simulated in this prototype: no real commitment is made.

## Approval
Only an administrator can approve, and never the creator of the draft. The approval is tied to the exact version and content of the draft: any change (lines, amount) voids it and the draft goes back to draft.

## Expiry
A draft that is not approved within 24 hours expires.
