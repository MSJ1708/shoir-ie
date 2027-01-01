# Account lifecycle (playbook 17.1)

For the person who answers a customer. It covers what the app does today. It does not cover the live database: only the owner
changes anything there (`docs/enterprise/LIVE_CHECKS_FOR_THE_OWNER.md`).

## A new account

1. The customer registers on the sign-in screen, accepts the current Terms and notices, and gives a payment reference, uploads
   the receipt, or both. A ticket code, if they were given one, counts as a reference.
2. The administrator opens **Admin Panel**. The request is in the list of pending payment requests.
3. Check the payment against the bank or STC Pay record, using the transaction reference. A request can have a receipt and no
   reference: find the payment it shows in that record. A receipt alone is not proof.
4. Press **Approve & Send Code**, or **Decline Request** (see "A refused payment" in `commercial.md`).
5. With the account service connected, the approval goes to the service first. If the service does not confirm it, the screen says
   so and nothing is changed or e-mailed. Refresh the list and try again.
6. The code e-mail is sent by the app. If it fails, the screen shows the error: the account is approved, so send the customer the
   plan and dates yourself, not a password.

## Renewal and expiry

1. A plan lasts 30 days. An approved renewal adds 30 days to the current end date, or to today if it has already passed.
2. An expired account is sent to **Submit a renewal request** on the sign-in screen. An active account uses
   **Subscription & Renewal** in the menu.
3. The administrator approves or declines the renewal in the same list as a new account.
4. An account with no end date is closed, not open. The customer sees "The end date of your subscription is not known". Find the
   last approved request for that account before you give a date; do not guess one.

## Passwords

1. A signed-in customer changes their password under **Edit Account**, with the current password. This needs the account service
   update in `docs/enterprise/EDGE_FUNCTION_DEPLOYMENT_DOSSIER.md`; until the owner deploys it, the screen says that the service
   cannot change passwords yet.
2. There is no "forgotten password" screen. A customer who cannot sign in needs the owner to set it through the account service.
   Never ask a customer to send a password, and never send one.

## Closing, suspending or deleting an account

1. The app has no suspend or delete button. Do not improvise one with a database command.
2. For a deletion or export request follow `docs/enterprise/DATA_REQUESTS_PROCEDURE.md`.
3. For abuse or a security risk, tell the owner: only the owner can change the live account.

## What this does not show

None of these steps was run against the live service. The edge function fixes listed in
`docs/enterprise/EDGE_FUNCTION_DEPLOYMENT_DOSSIER.md` are not deployed yet.
