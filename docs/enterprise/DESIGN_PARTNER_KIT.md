# Design-partner kit (V11A-7.3, V11A-12.32, FU-29)

**Status: drafts for the owner. Nothing has been sent. No organisation or person has been contacted.** Written 2026-12-30.
The personas and the customer profile are guesses to test in interviews, not research. Contacting anyone, naming a price
and signing an agreement need the owner. The evaluation agreement needs a lawyer and is not drafted here.

## 1. Personas to test

| Persona | What they do | What they would need from SHOIR-IE | What would stop them |
|---|---|---|---|
| Industrial engineer at one site | Answers line, queue, stock and layout questions, mostly in spreadsheets | A result with its inputs and method shown; files they can take away | A method they cannot check |
| Operations or production manager | Reads the answer and decides | A short report that states the inputs and the limits | A figure with no source |
| Data or system owner | Says what data may be used | Where data is kept, who can read it, how to export and delete it | No answer on any of these |

## 2. Ideal customer profile

One site; someone who does industrial-engineering work; data already in Excel or CSV files; one question that is not a
safety decision; permission to use sample or non-sensitive data; no need for a live link to ERP, MES or machines; no need
for single sign-on.

## 3. Qualification scorecard

Every "must" has to be **yes**. A "no" means not now.

| # | Must | Yes / No |
|---|---|---|
| M1 | A named person will do the work | |
| M2 | A named sponsor will accept or reject the result | |
| M3 | The question is not a safety decision | |
| M4 | The data may be uploaded to a beta service | |
| M5 | The old way of working can be measured first | |
| M6 | No live system link is needed | |

Then count the **yes** answers below. They rank candidates that pass the musts.

| # | Helps | Yes / No |
|---|---|---|
| H1 | The same question comes back every week or month | |
| H2 | The data is already in one table | |
| H3 | There is a known correct answer to compare with | |
| H4 | The person can give one hour a week | |

## 4. Invitation (draft, not sent)

> Subject: Would you try one engineering question with us?
>
> Hello [name],
>
> I am building SHOIR-IE, a web tool for industrial-engineering work: import a table, check it, analyse it and export the
> result. It is in beta. I am looking for a few teams to try it on one real question that is not about safety, with data
> they are allowed to share or with sample data.
>
> We would first write down how you answer that question today, then try it in SHOIR-IE, and compare. You can stop at any
> time and take your data with you.
>
> Would a 30-minute call be useful?
>
> [owner's name]

## 5. Discovery interview guide

1. Tell me about the last time you had to answer this question.
2. Where did the data come from, and who prepared it?
3. What did you do with it, step by step?
4. How long did each step take? How do you know?
5. What went wrong, or had to be done again?
6. Who read the answer, and what did they decide?
7. How did you know the answer was right?
8. Which data may leave your company, and who decides?
9. What would a new tool have to do before you trusted it?
10. What would make you stop using it?

Write what the person said in their words. Do not fill in a number they did not give.

## 6. Problem-validation questionnaire

| # | Question | Answer |
|---|---|---|
| 1 | How often do you need this answer? | |
| 2 | How many people work on it? | |
| 3 | Which tools do you use today? | |
| 4 | What does a wrong answer lead to? | |
| 5 | Have you paid for, or built, something to solve it? | |
| 6 | Who would approve a new tool? | |

## 7. Feedback and defect triage

The app keeps no feedback: **Feedback and support** opens an e-mail to the support address.

1. Record each message the day it is read: date, who, what they did, what happened, what they expected, severity, owner,
   state.
2. Set the severity.

| Severity | Meaning | What happens |
|---|---|---|
| S1 | Data of another customer seen, a security problem, saved work lost, or a wrong safety figure | Stop the pilot (section 5 of `PILOT_PACKAGE.md`) and tell the owner the same day |
| S2 | A wrong result, or a workflow that cannot be finished | Fix before the next pilot step, or agree a way around it in writing |
| S3 | Confusing, slow or cosmetic | Add to the list; review weekly |

3. A confirmed defect gets a row in `ENTERPRISE_GAP_REGISTER.csv` and a test that fails before the fix.
4. Tell the person what was done, or that it will not be done and why.

Response times are a promise to a customer. The owner sets them; none is set.

## 8. Customer acceptance test (run by the customer, on their own sample)

| # | Step | Expected | Pass / Fail | Note |
|---|---|---|---|---|
| 1 | Sign in, then sign out and in again | The same workspace opens | | |
| 2 | Import a copy of one real file | Row count and column totals equal the file's | | |
| 3 | Import a file with a known fault | The fault is named; nothing is changed silently | | |
| 4 | Run the chosen analysis | Equals the answer worked out by hand or in the old tool, within an agreed difference | | |
| 5 | Run it again with the same inputs | The same answer | | |
| 6 | Export the result and open it | Figures equal the screen | | |
| 7 | Sign out and back in | The work shown as saved is still there | | |
| 8 | Edit Account, **Prepare my data**, then download | The customer's tables are in the file and open in Excel | | |
| 9 | A second account signs in | It sees nothing of the first | | |

### Migration rehearsal

Use a copy of the customer's files; the originals stay with the customer and are the way back. Import each file, compare
row counts and totals (step 2), list every row that was refused and why, and repeat until the list is understood. Move
nothing for real until the sponsor signs the comparison.
