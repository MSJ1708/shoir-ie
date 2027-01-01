# Plans, renewals and refused payments (playbook 17.21)

Prices, terms, refunds and discounts are the owner's decisions. This says how to carry them out in the app.

## Change a customer's plan

1. The customer asks, in writing, and sends the payment reference for the new plan.
2. They submit a renewal request and choose the base plan and, if wanted, the Research Pack.
3. Approve it in **Admin Panel**. The plan in the request replaces the old one and 30 days are added.
4. A lower plan removes modules. Approve a downgrade only when the customer asked for it in writing.

## Renewal

1. See "Renewal and expiry" in `account-lifecycle.md`.
2. Check the reference against the bank or STC Pay record before approval.

## A refused payment

1. Press **Decline Request**. The request is marked Declined, the account is not created or extended, and the audit trail records
   it.
2. The app sends no message on a decline. The owner tells the customer why and what to send.
3. Receipt files kept on this server are listed under **Payment receipts kept on this server** in Admin Panel. With the account
   service connected, new receipts are not in that list: they are in the service's private storage and are deleted in its storage
   console. Delete a receipt only when the owner's retention rule says so (none is set yet: V11A-12.23).

## Refunds

1. Read `docs/REFUND_POLICY.md`. The owner decides and pays; the app moves no money.
2. After a refund, decide with the owner what happens to access; the app has no automatic rule for it.

## Referral codes

The Terms say no referral reward is offered. Do not promise one.

## Never

- Do not grant or remove a plan by editing a database.
- Do not take a card number. The app does not ask for one.
