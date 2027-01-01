# Kits for the parties only the owner can bring in (Category D)

**Status of every kit here: prepared, not used. No session was held, no test was run, no lawyer, vendor or identity provider was
contacted, and no result is recorded.** A kit says what to ask and what to write down. It never contains a result, and nothing in
it may be quoted to a customer as one. Kits that exist elsewhere: `PENETRATION_TEST_PACKAGE.md`, `ARABIC_REVIEW_PACKAGE.md`,
`PILOT_PACKAGE.md` (section 4 holds the baseline and measurement sheet), `HOSTED_LOAD_TEST_PROCEDURE.md`.

Rows served: K1 V7-122, V11A-8.5, FU-12.A.7, FU-19. K2 V11A-5.7, V11F-I19. K3 REQ-026, V11A-12.17, FU-14.B. K4 V11A-6.1, V11A-6.2,
V11A-6.3, V11A-14, V11F-I24. K5 REQ-018, V7-106, V11A-12.2, V11E-H3, V11M-9, FU-12.A.11, FU-12.B-C.

## K1. Usability session script (five new users, one hour each)

Who: people who have never used the product and work in operations, quality, maintenance or planning. Not staff, not friends of the
owner who have seen it. Use a made-up account on the plan being tested, and the sample data of the screen; never a customer's data.

1. Say once: "We are testing the product, not you. Say aloud what you are looking for and what you expect to happen." Record only with consent.
2. Tasks (read each aloud; do not help; stop a task after 5 minutes and note it as not finished):
   - T1 Sign in and find where your plan's tools are listed.
   - T2 Find a tool for a problem you chose yourself, using the search box.
   - T3 Open a tool, load the sample data, and say what the main result means in your own words.
   - T4 Change one input and say what changed and whether you trust it.
   - T5 Save your work, sign out, sign in again, and find it.
   - T6 Download a result and open it in a spreadsheet.
3. Write down for each task: finished without help (yes/no), minutes taken (stopwatch, not estimated), what was said aloud, where the
   person looked first, any error text shown (copy it exactly).
4. After: ask what was unclear, what they would not trust, and what they expected the product to do that it did not.
5. Report only counts of what happened ("3 of 5 finished T5 without help") with the session notes next to them. Do not turn sessions into a score, and do not
   say "users find it easy" unless the notes show it.

## K2. Assistive-technology review kit

What is known today (`INTERNATIONALISATION_ACCESSIBILITY_REPORT.md`): the app uses Streamlit's own widgets, save status is written in text and not by colour only, and
**not checked** are the contrast of custom HTML blocks, the focus order of custom panels, text alternatives for charts, and wide tables on small screens. No review by a person
who uses assistive technology has been done.

Pages to cover: sign-in; the module menu and global search; one workbench page; one page with a chart; one page with a wide table; the download of a result.
For each page and each pairing (keyboard only; a screen reader the reviewer uses daily, named with its version; browser zoom to 200%; a phone-size window), write: could the task be done (yes/no),
where focus went wrong, what was read aloud wrongly or not at all, which text had too little contrast (name the element), and the browser and operating system used.
Checklist: every control reachable by Tab in a sensible order; focus visible; every chart has a text equivalent; errors are announced; nothing depends on colour alone; text still readable at 200%.
The reviewer is paid and named by the owner. Findings go in the defect register as rows; nothing is called "accessible" or "WCAG compliant" from this kit.

## K3. SSO, SCIM and multi-factor test plan

What the product is today: the SSO/OIDC and MFA screens are a **configuration surface**; the app itself says the provider connection, the sign-in flow and the enforcement are "not independently verified" (`shoir_enterprise_services.py`).
There is no SAML and no SCIM code. Nothing here may be built against a made-up provider.

Needs from the owner: a test tenant at an identity provider the owner chooses (a throwaway one, not a customer's), two test users, one test group, and permission to register a redirect address.
Cases once those exist (write the observed result against each; none has one yet):
1. A user of the provider signs in; the account that opens is the one the provider named, and no other.
2. A user of the provider who is not in the workspace is refused with a message that names what to do.
3. A removed or disabled provider user can no longer sign in, and an open session ends within the stated time (state the time found, do not assume it).
4. With MFA required, a password alone does not open a session; a wrong code is refused; a reused code is refused.
5. A provider outage does not switch off a requirement that was on (the code comment at `shoir_enterprise_layer.py` ~2660 says it must not).
6. Two accounts at the same provider cannot read each other's records (repeat the two-account test of `tests/test_customer_records.py`).
7. SCIM, only if the owner decides to build it: create, change, disable and delete a user from the provider and compare the workspace member list each time.
Password change is part of the edge-function deployment (`EDGE_FUNCTION_DEPLOYMENT_DOSSIER.md`); run these cases after that deployment, not before.

## K4. Facts a lawyer needs (invent none)

Questions to put to counsel in the country of the customer. The answer to each is theirs.
- Who is the contracting entity, and what does the customer sign? (Missing: company registration, invoicing details, termination terms. Owner supplies.)
- Which personal data does the product keep? Start from the data inventory in `CUSTOMER_TRUST_AND_LIFECYCLE.md`: what is stored, where, for how long, and how a customer exports or deletes it.
- Where is the data hosted, and does that location need a notice or a consent for the customer's country? (Hosting plan and region: owner supplies.)
- Which third-party libraries are in the product, and are their licences compatible with selling it? `streamlit-folium` states no licence in its installed or PyPI metadata (checked 2026-12-29); counsel confirms the set from `SBOM.cdx.json`.
- What may the product say about "verified", "certified", "compliant", "penetration tested" and time saved? Today it says none of them without evidence; ask what wording is allowed.
- What must a service agreement, privacy notice, terms of use, acceptable-use rule and data-processing agreement contain? None of these is written or approved; do not publish drafts as final.
- What does a customer in another country need before they may use it (`CUSTOMER_TRUST_AND_LIFECYCLE.md`, "Entering another country")?
Documents still missing, each with the fact it needs: privacy notice (data inventory, hosting region, retention); terms of use (entity, termination, liability limits); data-processing agreement (sub-processors, security measures); service levels (support hours and response targets, owner supplies).

## K5. Vendor sandbox access list (ERP, MES, OPC UA, SQL)

Today (`API_ERP_MES_READINESS.md`): REST, SQL and OData are tested against stand-ins (level C2); MQTT and OPC UA are read-only code (C1); there is no vendor-specific contract for SAP, Oracle, WMS, MES or ERP; nothing writes to an external system.
To reach C3 for one product, the owner obtains from the vendor or customer, in writing:
1. A sandbox or test tenant with fake data, and the product name and version.
2. A read-only account (a role that cannot write), its address, and the networks it accepts connections from.
3. Permission to run the connector's read checks from the addresses the product uses.
4. A named person at the vendor for questions, and the vendor's own limits on request rate and volume.
5. For OPC UA: a simulator or test server, and approval to add its library (a new dependency: ask first).
Record per product: version, date, which of the checks in `CONNECTOR_CONFORMANCE_REGISTER.md` passed and which failed, with the exact message. A product stays "not tested" until then; no product name is listed as supported before.
