# SHOIR-IE user guide

Names in bold are written as they appear on screen.

SHOIR-IE is a web application for industrial-engineering work: import a table, check it, analyse it, and export the result.
It is in beta. Check important results yourself, and use sample data or data that you are allowed to upload. Do not use it
as the only basis for a decision that affects safety.

## 1. Get an account

The sign-in screen has three tabs: **🔑 Sign In**, **📝 Get Ticket & Register** and **🧭 Explore the Modules**. The third
one lists the modules, so you can look before you buy.

To register, open **📝 Get Ticket & Register**:

1. **Choose Subscription Tier** (the plans are listed below).
2. Fill in **Name / Username** (3 to 32 letters, numbers, periods, underscores or hyphens), **Email Address** and
   **Password** (8 to 128 characters).
3. **Referral code (optional)** and **Activation / Ticket Code (If you already have one)** can stay empty.
4. Read the notices, tick the box under them, and press **Proceed to Pay & Show QR**.
5. Pay with STC Pay by scanning the code on screen.
6. Type the number from your receipt under **Transaction / payment reference**, or use **Upload Payment Screenshot**,
   or both.
7. Tick the second box and press **Send Verification Request**.

A person checks each payment. When it is approved you get an e-mail, and you sign in with your username and password. You
do not type any code. If the screen says your request was not confirmed, contact support before you pay again.

### Plans

Each plan includes everything in the plans before it. A plan lasts 30 days.

| Plan | What to know |
|---|---|
| **Starter Tier ($29)** | |
| **Mid-Tier Pro ($79)** | |
| **Professional Tier ($129)** | |
| **Enterprise Tier ($199)** | |
| **Enterprise Plus Tier ($399)** | |
| **Research Pack ($30 add-on)** | Added to any plan, after your account is active, under **Subscription & Renewal**. It opens the research tools only. |

## 2. Find your way around

The menu is on the left. Its groups are **⌂ Home**, **▦ Workbench**, **◫ Data**, **◈ Analyze**, **◌ Simulate**,
**◇ Optimize**, **⚙ Operations**, **✓ Decisions**, **🧪 Research** and **📚 Knowledge**. Under **Module Launcher** you pick a
module from the group.

If you do not know where a tool is, type what you need in **⌕ Search modules and tools** in the menu, or in
**⌘ Search Shoir-IE** at the top of the page. Words such as "bottleneck" or "reorder point" work.

A module that your plan does not include is not listed in the menu.

### Studies

A study keeps a title, an objective, a scenario table and a follow-up plan together. **＋ New study** opens the page that
creates one and lists the ones you have. There you can use **Open study**, **Duplicate study**, **Archive study** and
**Delete study**. A study that holds a research protocol can be archived but not deleted.

In an open study, **Save changes to this study** updates its title and objective, **Save as a new study** leaves it as it is,
and **Save Scenario Set** keeps the whole scenario table, text columns included. A dataset is not stored with a study:
load the file again after you open one.
A study that you create or open does not show the dataset of the study before it. The shared table named at the top of
the page stays until you load another one, so check that name before you use a result.

### Which table the tools use

A file that you upload on Home, in Excel Data Cleaning or in the Operating System becomes the shared table, and the top of
the page names it. Opening Home does not change the shared table. To share a sheet of the workbook, pick it on Home and
choose **Use this sheet in the tools**. The rows of the built-in starter and templates are invented. A sheet that still holds
one of them is shared as sample data, and the workbook and its downloads say how many example rows it holds.

**Save as a new study** starts with no decision card. The dataset on screen stays and is recorded for the new study.

## 3. Know whether your work is saved

The strip at the top of the page shows where your work is stored and what happened at the last save.

| What it says under **Last save** | What it means |
|---|---|
| **Saved** and a time | The storage service confirmed the save at that time (UTC). |
| **Partly saved** | Some items were too large or could not be kept. The page says which. Export them. |
| **Not saved since** and a time | The last attempt failed. Export anything you cannot lose. |
| **Saving is off** | Your saved workspace could not be read, so nothing is written over it. |
| **Nothing saved yet** | There is no confirmed save in this session. |

Under **Storage**, **Cloud workspace** is kept after you sign out. **This server only (temporary)** can be lost at any
time: export your work.

## 4. Account, subscription and your data

- **Edit Account / Profile** (under your name in the menu): profile details, **Change password** and your data.
- To change the password, give the **Current password**, then the **New password (8 to 128 characters)** twice. If the
  screen says that passwords cannot be changed yet, write to support.
- To take your data with you, press **Prepare my data**, then **Download my data (.zip)**. Each table is a CSV file.
- There is no "forgotten password" button. Write to support. Never send your password to anyone.
- **Subscription & Renewal** (in the menu): your plan and the **Time remaining**. To renew, pay, enter the reference,
  add the receipt if you have it, and press **Request renewal review**. Approval adds 30 days to your end date, or to
  today if that date has passed.
- If your plan has ended, sign in: the screen offers the renewal form, with **Submit renewal request**.
- **Referral programme** and **Feedback and support** are under your name too.
- **Lock / Logout Workspace** signs you out. Use it on a shared computer.

Support: shoirtheagent@gmail.com. Send your username, the payment reference and what happened. Do not send passwords,
card numbers or one-time codes. To have your data deleted, write to the same address.

## 5. Tutorial scripts

Each script uses sample data or a small file of your own. Follow it alone, or read it aloud while you record the screen.

### Script A: from a spreadsheet to a clean report

1. Open **Excel Data Cleaning & Import**.
2. Under **Upload raw Excel / CSV / TSV / TXT**, choose a file. Say: "The file is read and cleaned. My own file is not
   changed."
3. On **Overview**, compare the figures before and after.
4. On **Clean Data**, pick the sheet under **Clean sheet**. Say: "This table is now the one other tools use."
5. On **Quality Center**, read what was flagged. Say: "Flags are things to check. Nothing is deleted."
6. Press **⚙️ Prepare Industrial Excel Workbook**, then **📥 Download Industrial Excel Intelligence Workbook**.

### Script B: how long do parts wait at a station?

1. Open **Digital Twin & Discrete-Event Simulation** and the tab **⚙️ DES Queues**.
2. Enter a station name, the arrival rate and the service rate per hour, and the buffer size. Press
   **📥 Add Queue Slot**.
3. Choose it under **Queue to simulate** and press **Run discrete-event simulation**.
4. Read the result out. Say: "These figures come from a simulation with a fixed random seed, so the same inputs give the
   same answer. They describe the model, not the real station."
5. Add a second queue with a faster service rate, run it, and compare.

### Script C: join two departments and keep the layout

1. Open **Facility Layout & Warehousing**.
2. Enter a department with its position, then press **➕ Add department**.
3. On the tab **🔗 From-To Flow & Connections**, join two departments with their loads per day and press
   **🔗 Create connection**.
4. Say: "The daily movement is loads times distance. A shorter total means less handling."
5. Keep the layout with **📥 Download Facility Model Workbook**.

## 6. Limits to know about

- AI-written text can be wrong. Check it against your data.
- A result from sample data is labelled. Replace the sample with your own values before you use a figure.
- The safety tools give no number when an input is missing or the method does not apply.
- There is no live connection to your machines, ERP or vehicles.
- Files that you upload or export can hold private data. Look before you share them.

The legal notices are on the registration screen: Terms, Privacy, Refund and Cookie policies.
