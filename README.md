# StayHub: govt guest house management system

StayHub runs every state guest house (tourist rest house, TRH) from one system: bookings from govt departments and OTAs, rates, front desk, housekeeping, accounts and reports. Each officer sees only their own part of the organisation.

This is the **first skeleton**. It has the foundations (database tables, logins, the five access levels, the API and a dashboard), loaded with the 49 KMVN rest houses from the demo. The day-to-day screens (bookings, front desk and so on) are built on top of it in the next phases.

![Head office dashboard](docs/screenshots/02-dashboard-head-office.png)

---

## What is in this skeleton

| Part | What it does |
|---|---|
| **Backend** (`backend/`) | Python **Django 5.2 LTS** + Django REST Framework. All business rules and data live here. |
| **67 master tables** | Geography, organisation tree, users and roles, rooms, guest categories and govt entitlement, tariffs, taxes and payments, channels, settings. They follow the "Master tables" tab of the build plan. |
| **Django admin** (`/admin/`) | Ready-made screens to add and edit every master, with the same access rules as the dashboard. |
| **Five access levels** | L1 State HQ > L2 Head office > L3 District/cluster > L4 Guest house > L5 Desk staff. Every user sees only data from their own unit and the units below it. |
| **Logins** | Only the Super admin creates users and decides who gets govt rates and who may approve what. |
| **REST API** (`/api/`) | One endpoint per master, already scoped and permission-checked. Interactive docs at `/api/docs/`. |
| **Entry forms for masters** | Open **Masters**, choose a list, then **Add** or the pencil. The form shows only what your level may change. Lists with a screen of their own (rooms, rate card, accounts, site mapping) link to that screen. |
| **Dashboard** (`frontend/`) | **Next.js + TypeScript + Tailwind + ECharts**. Login, a menu that changes with the user's role, a picture dashboard, Properties, Masters and Users screens. |
| **Seed data** | 49 guest houses in 6 clusters, 988 rooms with the same room counts and rates as the demo HTML, and 14 demo users (one per role, plus a second housekeeping attendant). |
| **Excel import** | Brings old guest house data in from an Excel sheet (`import_excel`). |
| **Guest house and room screens** | Open any guest house to edit its details and rooms, add a run of rooms (e.g. 201 to 210), or switch a room off. Head office adds new guest houses. Room counts per type always match the real rooms. |
| **User setup** | The Super admin adds users, picks their role and where they work, gives govt-rate eligibility and approval rights, and resets passwords, all from the Users & rights screen. |
| **Bookings** | Make, change and cancel bookings with live room availability, public / govt / complimentary rates from the rate card, GST, meals and discounts. Govt rates and big discounts wait for approval. Check-in gives real rooms; check-out settles the bill. |
| **Approvals** | Govt rate, discount and refund requests go to whoever the Super admin allowed, within the role's limits. |
| **Room calendar and govt quota** | A room-by-night chart per guest house (click to book or open a booking), and rooms the Super admin keeps for govt bookings. |
| **Front desk & billing** | The guest folio: room nights go on it at check-in, the desk adds food, laundry, taxi and other charges, each with its own GST from the tax masters. Payments (cash, card, UPI, cheque, bank), refundable security deposits, refunds (with approval above the role's limit) and an online-payment placeholder that uses the guest house's own gateway or the central one. Every payment gets a receipt number. |
| **GST invoices** | At check-out a numbered tax invoice (e.g. `INV/SUKHAT/00012`, within GST's 16-character limit) is made for the guest or for the department / company on the booking, with a printable PDF. Accounts cancels a wrong invoice with a credit note. |
| **Department credit** | What each department or company owes, aged 0-30 / 31-60 / 61-90 / 90+ days, credit limits, and their payments shared over their bills. |
| **Daily cash report** | Money in and out of a guest house for one day, by payment mode and by cashier, plus the invoices and GST of the day. Printable. |
| **Housekeeping** | A room status board (dirty, clean, inspected, occupied, out of order) driven by check-out and check-in, daily cleaning tasks shared among attendants, a phone screen where staff start and finish rooms, supervisor inspection, maintenance tickets and guest complaints that take a room off sale until fixed, a linen and amenities log, and a lost & found register. |
| **Restaurant** | Food orders for tables, room service and takeaway; kitchen tickets (KOT) on a kitchen screen or slip printer; numbered GST bills with split payment; orders added to the guest's room bill or covered by their meal plan; a standard menu with each guest house's own prices and dishes; the day's sales. |
| **Night audit** | Closing the day at each guest house: guests who did not come or did not leave, open restaurant orders, the day's figures, a cash count by notes, a day-end report (PDF), and a list for head office of who is late. |
| **Rates & inventory** | A price calendar per guest house, price changes for chosen nights (percent or fixed), limits with approval, seasons, meal prices, the extra percent on each booking site, minimum stay and stop-sell rules, and a history of who changed what. |
| **OTA channels (test mode)** | Room mapping for MakeMyTrip, Goibibo, Booking.com, Agoda and Expedia; rooms and prices worked out for each site after every booking or price change; bookings, changes and cancellations coming in, with a list of those that need attention. **It is not connected to a real site yet.** |
| **Reports & MIS** | A management overview (occupancy, ADR, RevPAR, revenue, commission, compared with the period before) and 15 reports, for any dates, cluster or guest house, as Excel or PDF. |
| **Accounting files** | Double-entry files for Tally (XML) and the state accounts system (Excel, CSV), ledger names and head codes, a warning before the same days go out twice, and GSTR-1 working sheets. |
| **Corporate & govt** | Letters asking for rooms from departments and companies, allotment and regret letters (PDF), group bookings with every name, accounts with contacts, credit limit and agreed discount, and a statement of account (PDF, Excel). |
| **Guests** | Everyone who booked, from every source, with stays, nights and spend; notes for staff, VIPs, a block list whose bookings wait for head office, a returning-guest hint on a new booking, and an optional ID photo and Form C for foreign guests. |
| **Feedback** | A one-minute survey the guest opens on the phone after the stay, reviews from Google and booking sites typed in, replies to unhappy guests, ratings by guest house, and a list of guests still to ask. |
| **Super admin** | One screen for the whole organisation: what is still to set up, clusters, guest houses open or closed, what each role may open and approve, GST rates, sign-in rules, provider connections, and a log of who changed what. |
| **Tests** | 228 automatic checks that the access rules, bookings and these screens work (`python manage.py test`). |

The dashboard's occupancy, revenue, arrivals, departures and channel figures come from real bookings. The demo set-up loads about 14,000 made-up bookings (last 30 days and next 3 weeks) so the charts have something to show.

What the dashboard shows:

* **Greeting:** today's check-ins and check-outs, and what waits for you (approvals, unhappy reviews, rooms to clean). Click one to open it.
* **Tonight:** a guest house after dark, one floor per kind of room. A lit window is a taken room. For more than one guest house, or a big one, each window is 10%.
* **Every guest house tonight** (offices): one tile per guest house. A bigger tile has more rooms, a darker one is fuller. Click a tile to open the guest house.
* **Arriving today** (one guest house): the guests by name, those still to come first.
* **Money and guests:** room earnings, a calendar of how full each night was, which booking source the money came from, and the check-ins and check-outs of the next seven days.

Average room rate (ADR) and RevPAR are in **Reports & MIS**.

---

## Run it on your computer (Windows, no Docker)

You need to do steps 1 and 2 only once.

### 1. Install two programs

1. **Python 3.12 or 3.13** from <https://www.python.org/downloads/>.
   On the first installer screen, **tick "Add python.exe to PATH"**, then click *Install Now*.
2. **Node.js LTS (version 22 or newer)** from <https://nodejs.org/>. Accept the defaults.

To check, open *Command Prompt* (press the Windows key, type `cmd`, press Enter) and type:

```
python --version
node --version
```

Both should print a version number.

### 2. Get the code and set it up

1. Download the code: on the GitHub page click the green **Code** button, then **Download ZIP**. (Or use the ZIP you were sent.) Unzip it, for example to `C:\stayhub`.
2. Open the `scripts` folder and **double-click `setup-windows.bat`**.
   It creates the database, loads the 49 guest houses and installs everything. It takes about 5 minutes and needs internet. Wait for "Setup finished".

### 3. Start StayHub (every time)

1. Double-click **`scripts\start-backend.bat`**. A black window opens and shows `Starting development server at http://127.0.0.1:8000/`. **Keep it open.**
2. Double-click **`scripts\start-frontend.bat`**. A second window opens. It installs anything the dashboard is missing (a few minutes the first time, with internet), then your browser opens <http://localhost:3000>. **Keep it open too.**
3. Sign in with one of the demo accounts below.

To stop StayHub, close the two black windows.

### Updating from an earlier ZIP

Unzip the new ZIP over the old folder (keep `backend\db.sqlite3`, `backend\private_files` and `backend\.venv`), then start StayHub as usual. `start-backend.bat` installs any new Python package and updates the database by itself. `start-frontend.bat` does the same for the dashboard, so there is nothing to install by hand. Everyone signs in once more after the update that brings the Super admin screen.

### Demo accounts

All demo accounts use the password **`StayHub@2026`**. The login page lists them; click one to fill it in.

| Username | Role | Level | Sees |
|---|---|---|---|
| `superadmin` | Super admin | L1 | Everything; the only one who creates users |
| `state.reservations` | State reservation officer | L1 | Govt and protocol bookings, all of the state |
| `ho.admin` | Head office admin | L2 | All 49 guest houses |
| `accounts` | Accounts | L2 | Bills, payments and exports, all guest houses |
| `protocol` | Protocol cell | L2 | VIP and govt allotments |
| `reservation.centre` | Reservation centre | L2 | Central call-centre bookings |
| `clm.nainital` | Cluster manager | L3 | The 19 guest houses of the Nainital cluster |
| `clm.almora` | Cluster manager | L3 | The 9 guest houses of the Almora cluster |
| `pm.sukhatal` | Property manager | L4 | TRH Sukhatal only |
| `fd.sukhatal` | Front desk | L5 | TRH Sukhatal only |
| `hk.sukhatal` | Housekeeping | L5 | Housekeeping at TRH Sukhatal only (opens on the phone screen) |
| `hk2.sukhatal` | Housekeeping | L5 | A second attendant, so tasks can be shared out |
| `hks.sukhatal` | Housekeeping supervisor | L5 | Gives out tasks, inspects rooms, closes tickets at TRH Sukhatal |
| `rs.sukhatal` | Restaurant staff | L5 | Restaurant at TRH Sukhatal only: orders, kitchen list and bills |

These are for trying the system. Before real use, the Super admin changes their passwords or makes them inactive.

### Things to try

* Sign in as `ho.admin`, then as `pm.sukhatal`: the dashboard, the menu and the Properties list change with the level.
* Sign in as `ho.admin`, open **Properties**, click *TRH Sukhatal*, then **Add rooms**. Then sign in as `pm.sukhatal`: the same page lets them edit phone, email and timings, but the name, cluster and GSTIN show a padlock (head office only).
* Sign in as `superadmin`, open **Users & rights**, click **Add user**. Choose the role first; the *Works in* list then shows only units that fit that role.
* Sign in as `fd.sukhatal`, open **Bookings**, click **New booking**, add a Deluxe room and a guest, and confirm. Then try *Govt on duty* as the guest category: the booking waits for approval because front desk staff are not govt-rate eligible.
* Sign in as `protocol`, open **Approvals** and approve it. Sign in as `fd.sukhatal` again: it is confirmed.
* Open **Bookings → Room calendar** for TRH Sukhatal. Click an empty night to book it. Super Deluxe shows *+1G* on many nights: a room kept for govt. As `fd.sukhatal`, book Super Deluxe on such a night as a *Public* guest (refused), then as *Govt on duty* (allowed, waits for govt-rate approval).
* On a booking for today, click **Check in** (enter an ID number), then **Check out** and take the payment. The room turns *Vacant dirty* for housekeeping.
* Sign in as `hk.sukhatal` (on a phone if you like): **My rooms** lists today's rooms. Tap **Start**, then **Done**; the room turns *Clean*. Sign in as `hks.sukhatal`, open **Housekeeping → Cleaning tasks** and **Inspect** it: it turns *Inspected, ready*.
* As `hks.sukhatal`, click a clean room on the **Room board**, **Report problem**, tick *Room out of order*. The room calendar now shows it striped red, the room type has one fewer free room on those nights, and check-in refuses it. Mark the ticket **Fixed**: the room becomes dirty with a "clean after repair" task.
* Sign in as `rs.sukhatal`: tap a free table, add dishes, **Send to kitchen**. Open **Kitchen** and move the ticket along. Back at the table, **Bill and close** and take payment, or add it to a guest's room bill. As `fd.sukhatal` the order is on that guest's folio.
* Sign in as `pm.sukhatal`, open **Night audit**: yesterday is waiting to be closed. Mark the guest who never came as a no-show, add the night for the one who stayed on, count the cash and **Close**. Sign in as `ho.admin` and open **Night audit** to see which guest houses are late.
* Sign in as `pm.sukhatal`, open **Rates & inventory → Change prices** and raise prices by 10% for a weekend: it applies at once. Try 25%: it needs a reason and waits. Sign in as `ho.admin` and approve it under **Approvals**.
* As `ho.admin`, open **OTA channels → Test booking** and book a room as an Agoda guest. Open the booking, then let the guest add a night or cancel. Under **Messages** one booking failed because its room code is unknown.
* As `accounts`, open **Reports & MIS**, choose *Last month* or one cluster, and download the **MIS report (PDF)**. Under **All reports** open *Department dues* and take the Excel file.
* As `accounts`, open **Accounts & tax → Tally & state accounts**: read *Check first*, then make the files. Try the same days again: StayHub asks before it makes them twice.
* As `protocol`, open **Corporate & govt**: two letters are waiting. Click **Allot rooms** on one, confirm, and open the **Allotment letter**. Click **Refuse** on the other and open its **Regret letter** under *Answered*.
* As `ho.admin`, open **Approvals**: a booking for *Infotech Solutions* waits because it goes above the company's credit limit. Then open **Corporate & govt → Accounts → Infotech Solutions** to see what it owes and its statement.
* As `fd.sukhatal`, open **Guests** and choose *Blocked*. Copy the mobile number, start a **New booking** and type it: StayHub shows who it is and that the booking will wait. As `ho.admin`, the demo booking for that guest is under **Approvals**.
* As `fd.sukhatal`, open the **Bookings** list of guests in house and look for one with a **Form C** card marked *Not sent* (new demo databases only): print it, change it, mark it as sent.
* As `fd.sukhatal`, open **Feedback → Ask guests** and click **Copy message** for a guest. Paste the link from it into the browser: that is the page the guest sees. Give 2 stars and send. As `pm.sukhatal`, the **Dashboard** now names 1 unhappy review under your greeting: open it and write one.
* Open **Masters** in the menu and click *Tariffs (rate card)*: a cluster manager sees only their cluster's rates.
* As `pm.sukhatal`, open **Masters → Block and floors** and click **Add**: the new block can then be chosen when you add rooms. As `ho.admin`, open *Cancellation and refund policies* and click the pencil to change how much is given back.
* As `superadmin`, open **Super admin**. Under *Roles & limits* give Front desk *View only* on Reports & MIS, save, and sign in as `fd.sukhatal`: the page is now in the menu. Back as `superadmin`, *Activity log* shows who changed it, from what, to what.
* As `superadmin`, add a user in **Users & rights** and sign in as that user: StayHub asks for a new password first.
* Open **Django admin** at <http://localhost:8000/admin/> (sign in as `superadmin`) to add or edit any other master.
* Open the **API docs** at <http://localhost:8000/api/docs/>.

### If you prefer typing the commands

```
cd C:\stayhub\backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo
python manage.py seed_bookings
python manage.py seed_housekeeping
python manage.py seed_restaurant
python manage.py seed_night_audit
python manage.py seed_channels
python manage.py seed_corporate
python manage.py seed_guests
python manage.py seed_feedback
python manage.py runserver
```

and in a second Command Prompt:

```
cd C:\stayhub\frontend
npm install
npm run dev
```

On macOS or Linux, run `bash scripts/setup.sh` once, then the same two commands (use `source .venv/bin/activate`).

---

## Guest houses, rooms and users

![Guest house page for head office](docs/screenshots/06-guest-house-head-office.png)

* **Properties** lists every guest house in your scope with its rooms per type. Click one to open it.
* **Who may change what on a guest house:** the property manager (L4) edits phone, email, address, timings, seasonal closure and description. Only head office (L2) and above may rename it, move it to another cluster, change its GSTIN, or open / close it for booking. Moving a guest house to another cluster also moves who can see it.
* **Rooms:** *Add rooms* creates rooms with numbers in a row. The pencil on a room changes its type, beds, block, status or switches it off. The room-type counts (e.g. "Deluxe 7 rooms", "Dormitory 18 beds") are worked out from the rooms, so they are never out of step.
* **Users & rights** (Super admin only): add a user, choose role and unit, tick *May book at govt rates*, pick which requests they may approve, switch a login off, or set a new password when someone forgets theirs. The Super admin cannot switch off their own login by mistake.

![Super admin adding a user](docs/screenshots/10-add-user.png)

---

## Setting up for real use (no demo logins)

The demo users all share one known password, so a real installation starts without them:

```
cd backend
.venv\Scripts\activate
python manage.py migrate
python manage.py seed_demo --no-demo-users
python manage.py create_superadmin
```

`seed_demo --no-demo-users` loads the masters and the 49 guest houses with their rooms, but no logins. `create_superadmin` asks for a username and a password (typed twice, never shown) and creates the one Super admin. That person then signs in and creates every other user from **Users & rights**. Each new user chooses their own password at the first sign-in. Run `create_superadmin` again with the same username to reset a forgotten Super admin password.

---

## Masters: the lists behind the screens

![Adding a room category](docs/screenshots/50-masters-form.png)

Open **Masters**, choose a list on the left, then **Add** or the pencil on a row. A code stays as first saved, because StayHub's own rules use some of them. Nothing is deleted: untick *In use*. Rooms, the rate card, accounts and booking-site mapping have screens of their own, and Masters links to them.

---

## Bringing in old data from Excel

```
cd backend
.venv\Scripts\activate
python manage.py import_excel --template properties.xlsx
```

This writes `properties.xlsx` with the right columns and three example rows. Fill in one row per guest house (the room-category columns `SDX`, `FS`, `CTG`, `DLX`, `STD`, `DRM` hold the number of rooms or dorm beds), then:

```
python manage.py import_excel properties.xlsx --dry-run   # check only
python manage.py import_excel properties.xlsx             # save
```

If any row has a mistake, nothing is saved and the rows to fix are listed. More sheets (guests, accounts, past bookings) will be added the same way when the old files are shared.

---

## How the access rules work

* **Org units** form a tree: *Uttarakhand Tourism (State HQ)* > *KMVN Head Office* > *6 clusters* > *49 guest houses*. Each user is attached to one unit and sees that unit and everything under it.
* **Roles** (Super admin, Head office admin, Cluster manager, Property manager, Front desk, Housekeeping, and others) give *Full*, *View only* or *No access* to each module. The Super admin can change these under **Super admin → Roles & limits**, or give one person their own rights in **Users & rights**.
* **Masters** also have an owner level. For example, room categories are edited only by head office and above; a guest house can update its own phone number and photos; only head office adds a new guest house.
* The same rules apply in the dashboard, the API and Django admin. The code is in `backend/apps/core/scoping.py`.

---

## Folder layout

```
stayhub/
├── backend/                Django project
│   ├── config/             settings and web addresses (urls.py)
│   ├── apps/
│   │   ├── core/           shared base tables, access rules, dashboard API, seed and import commands
│   │   ├── geography/      1. country, state, district, ID proofs...
│   │   ├── org/            2. org units, clusters, guest houses, financial year
│   │   ├── users/          3. users, roles, permissions, approvals
│   │   ├── rooms/          4. room categories, rooms, amenities, housekeeping task types
│   │   ├── guests/         5. guest categories, govt entitlement, accounts; the Guests screen
│   │   ├── tariffs/        6. seasons, meal plans, rate card, price changes, policies
│   │   ├── finance/        7. GST, invoice series, payment modes, gateways, Tally mapping
│   │   ├── restaurant/     menu, tables, food orders, kitchen tickets, restaurant bills
│   │   ├── corporate/      room requests, letters, department and company accounts
│   │   ├── feedback/       guest survey, reviews and replies, survey links to send
│   │   ├── nightaudit/     business date, day close, day-end report
│   │   ├── channels/       9. booking sources, room mapping, sending to and receiving from OTAs
│   │   ├── reports/        reports, GST return sheets, files for Tally and the state system
│   │   └── system/         10. organisation profile, settings, integrations
│   └── requirements.txt
├── frontend/               Next.js dashboard (src/app has one folder per screen)
├── scripts/                double-click setup and start files for Windows
├── docs/screenshots/
├── docker-compose.yml      for servers later (PostgreSQL + both apps)
└── .env.example            settings you can change
```

---

## Moving to a server later

Hosting (govt server or cloud) is not decided yet, so nothing here is tied to one. On a laptop StayHub uses a single SQLite file. On a server:

1. Install PostgreSQL and set `DATABASE_URL` (see `.env.example`), and `pip install -r requirements-postgres.txt`.
2. Or use Docker: copy `.env.example` to `.env`, change the passwords, then run `docker compose up --build` and, once, `docker compose exec backend python manage.py seed_demo`.

Set `DJANGO_DEBUG=False` and a long `DJANGO_SECRET_KEY` on any server.

## Bookings and approvals

![New booking](docs/screenshots/11-new-booking.png)

* **Bookings** shows every booking in your scope. The buttons along the top filter to *Arrivals today*, *In house*, *Departures today*, *Upcoming* and *Waiting for approval*.
* **New booking:** choose guest house, dates and guest category. Each room type shows how many are free on *every* night of the stay and its rate for that guest category. The price box adds discount, extra adults, meals and GST (5% up to Rs 7,500 a night, 18% above, from the Tax rule master) and says whether the booking is confirmed straight away or will wait for approval.
* **Rates:** the rate card row for the guest category is used (a season row wins on the nights it covers). *Govt private visit* and *Retired govt* use the govt row when they have none of their own. A complimentary govt grade makes the stay free. A govt grade also limits room types, nights and rooms.
* **When a booking waits for approval** (its rooms are held meanwhile):
  * a govt or complimentary rate booked by someone the Super admin has not made govt-rate eligible. Approved by users with the *Govt allotment* right or a role with a govt allotment limit (Protocol cell, State reservations, Head office admin);
  * a discount above the booker's limit in the *Approval limit* master (Property manager 10%, Cluster manager 20%, Head office 40%; front desk 0%), or a discount type marked *needs approval*. Approved by someone whose limit covers it;
  * a refund on cancellation above the canceller's refund limit (Property manager Rs 5,000, Cluster manager Rs 25,000).
  * Nobody approves their own request, and approvers only see guest houses in their scope. Rejecting needs a note; a rejected booking frees its rooms.
* **Change** recalculates availability and price for new dates, rooms or guests. **Cancel** works out the refund from the cancellation policy slabs. **No-show** is for a confirmed guest whose day has passed.
* **Check in / check out** need *Front desk* access (the reservation centre can book but not check in). Check-in asks for ID proof when the guest category needs it and gives a clean vacant room (or the one you pick). Check-out takes the balance, unless the bill goes to a department account.

![Checked-in booking](docs/screenshots/12-booking-checked-in.png)
![Approvals](docs/screenshots/13-approvals.png)

Bookings show in Django admin read-only; they are changed only on the dashboard so the rules above always apply.

---

## Room calendar

![Room calendar](docs/screenshots/14-room-calendar.png)

**Bookings → Room calendar** (or **Room calendar** on a guest house page) shows one guest house with its rooms down the side and 7, 14 or 30 nights across the top.

* **Bars are bookings:** dashed yellow = waiting for approval (the room is held), blue = booked, green = checked in, grey = checked out. A small govt building icon marks govt or complimentary rates. Click a bar to open the booking.
* **Rooms get numbers at check-in**, so upcoming bookings sit in the *No room yet* rows under their room type.
* **The number under each room type** is how many a public booking can still get that night. Red 0 means full.
* **Click an empty night** on a room (if your role may book) to open *New booking* with that guest house, date and room type already filled in.
* Everyone sees only the guest houses in their own part of the organisation, the same as the bookings list.

## Housekeeping

![Housekeeping room board](docs/screenshots/20-housekeeping-board.png)

Open **Housekeeping** in the menu. Attendants start on **My rooms**, made for a phone; supervisors and managers start on the **Room board**.

**Room status.** A room moves through these states by itself:

| Event | Room becomes |
|---|---|
| Guest checks out | **Vacant dirty**, and a *Checkout clean* task is made for today (marked *Guest waiting* if guests of that type are arriving without a room) |
| Attendant marks the clean done | **Vacant clean** |
| Supervisor inspects: pass | **Inspected, ready** |
| Supervisor inspects: fail (with a note) | **Vacant dirty** again; the task goes back to the attendant |
| Guest checks in | **Occupied** |
| Maintenance ticket with *Room out of order* | **Out of order** (if a guest is in it, when they leave) |
| Ticket fixed | **Vacant dirty**, with a *Clean after repair* task |

Check-in may use an inspected or a clean room only; on *Auto* it takes an inspected room first. A dirty or out-of-order room is refused, and if every room of the type is dirty the desk sees which rooms housekeeping still has to do. A supervisor can also set a room dirty, clean or inspected by hand, with a reason. Every change is kept in the room's status history.

**Cleaning tasks.** **Make today's list** adds a checkout clean for every dirty room and a stayover clean for every occupied room whose guest is not leaving today. **Share out** gives the unassigned tasks to the attendants (not the supervisor), evening out the minutes of work from the *Housekeeping task type* master. Supervisors can add tasks (deep clean, turndown), change who does a room and skip tasks. An attendant may pick up an unassigned room but not one given to someone else. When finishing a room the attendant can record the linen and amenities put in (*Standard set* fills the usual numbers per room).

![Phone screen](docs/screenshots/21-housekeeping-phone.png)

**Maintenance and complaints.** Anyone in housekeeping, and the front desk for guest complaints, can raise a ticket for a room or another place (kitchen, lobby). With *Room out of order* the room is not sold from the start date up to *Back in service from*, and on every later night until the ticket is fixed. The room calendar shows the period striped red, room availability and the dashboard's free rooms tonight leave it out, and StayHub warns if the remaining rooms do not cover the bookings already taken. Supervisors and managers mark tickets *Being fixed* (with the technician), change the date, *Fixed* (with cost) or *Cancel*.

![Maintenance tickets](docs/screenshots/22-maintenance-tickets.png)

**Linen & amenities.** Record pieces put in rooms, sent to and back from the laundry, damaged or lost, and new stock. The summary shows each item for the chosen dates and how many pieces are still at the laundry. Items are a master (*Linen or amenity items*) head office can change.

**Lost & found.** Log a found item against a room; the last guest of the room is linked as the likely owner. Valuables and documents go back only after an ID proof is noted, and are handed to the police or authority, never disposed of. Other items are kept 90 days (an assumption for the department to confirm) before a supervisor may dispose of them.

**Who may do what.** Housekeeping (full) = attendant. Housekeeping supervisor role, or property manager and above with Housekeeping full = supervisor. Front desk (full) may raise tickets and log or return lost property, and sees the board. Everything is limited to the user's part of the organisation as usual.

![Room calendar with an out-of-order room](docs/screenshots/23-calendar-out-of-order.png)

## Restaurant

![Taking an order](docs/screenshots/24-restaurant-order.png)

Open **Restaurant** in the menu. It works on a phone, so orders can be taken at the table.

**Tables & orders.** Tap a free table, or start a *Room service* or *Takeaway* order. Add dishes, with a note for the cook if needed, and **Send to kitchen**: that makes a kitchen ticket (KOT), numbered from 1 each day. More dishes later make another KOT on the same order.

**Kitchen.** Tickets move from *New* to *Cooking* to *Ready to serve* to *Served*. The list refreshes by itself every 10 seconds. A KOT can also be printed on an 80 mm slip printer.

![Kitchen screen](docs/screenshots/25-restaurant-kitchen.png)

**Bill and close.** An order is closed in one of three ways:

| Way | What happens |
|---|---|
| **Take payment** | A numbered GST bill (e.g. `RST/SUKHAT/00012`), paid by one or more modes, with the buyer's GSTIN if they need it. The money is in the daily cash report. |
| **Add to room bill** | One Food charge on the guest's folio. It is on their GST invoice at check-out. A table guest can also charge to their room. |
| **On meal plan** | For meals in the plan the guest already pays for. The order is recorded and nothing is charged. |

A guest cannot check out while a room service order is still open.

**Cancelling.** Restaurant staff can cancel an item or order, with a reason, until the kitchen starts on it. After that only the property manager or above can. A paid bill is never changed: the manager cancels it, which makes a credit note and records the refund. An order on a room bill is taken off here too, not on the folio, as long as the guest's invoice is not made.

**Menu & tables.** Head office keeps the standard menu (the starting dishes and prices are samples from the demo). The property manager can set a different price, stop offering a dish, add local dishes, and change the tables. Any restaurant staff can mark a dish *Sold out*; it comes back the next day. Prices are before GST. The rate comes from the *Food* charge head's tax rule.

**Sales & bills** shows one day's sales, payment modes and best-selling dishes. Accounts sees all restaurant bills and credit notes under **Accounts & tax → Restaurant bills**.

![Sales of the day](docs/screenshots/26-restaurant-sales.png)

> **GST rate to confirm.** StayHub charges 5% on food everywhere. Hotels that charge more than Rs 7,500 a night for any room can fall under "specified premises", where restaurant GST is 18%. Ask your tax adviser which guest houses this covers before real use.

## Night audit

![Night audit: before you close](docs/screenshots/27-night-audit-checks.png)

Open **Night audit** in the menu. The property manager closes each day, in order, in three steps.

**1. Before you close.** These must be sorted out first:

| Open point | What you can do |
|---|---|
| Guest due but not arrived | Check in, mark **No-show** (the room is free again), or tick *Coming late, keep* |
| Guest due to leave but still checked in | Check out, or **Stayed on, add the night**: one more night at the rate card's price goes on the folio |
| Restaurant order still open | Bill or cancel it in the restaurant |

Other points are shown for information only, for example bookings waiting for approval, or a room shown as occupied with no guest in it.

**2. The day's figures.** Rooms sold, occupancy, average room rate, revenue by type with GST, money by payment mode, bills, guests in house with what they owe so far, and the month so far.

**3. Count the cash.** Enter the number of notes, or the total. StayHub knows what should be there: the cash left yesterday, plus cash received, less cash paid out. If it does not match, a reason is needed. Enter what goes to the bank; the rest opens the next day. Cash paid out for small expenses is not recorded in StayHub yet, so give it as the reason for the difference.

![Cash count](docs/screenshots/28-night-audit-cash.png)

Closing freezes the figures and makes a **day-end report** (PDF) to print and sign. Only head office can reopen the last closed day, with a reason; the first report is kept.

**Which day an entry counts on**

* Once a day is closed, new payments, charges and restaurant orders count on the next day, even before midnight.
* If the day is not closed yet, entries after midnight still count on it until 6 am. After that they count on the new day. The missed day stays open until someone closes it, with only its own money in it.
* A day can be closed from 9 pm on the day itself, or any time later.
* GST invoices and restaurant bills always carry the real calendar date.
* Days without guests or money, such as a winter closure, are passed over.
* A guest house that has never run a night audit simply follows the calendar.

The Super admin can change 9 pm and 6 am under **Super admin → Settings**.

**All guest houses.** Cluster managers and head office see who is up to date and who is late, with the figures of the last closed day. Accounts can look at everything but not close a day.

![All guest houses](docs/screenshots/29-night-audit-overview.png)

## Rates & inventory

![Price calendar](docs/screenshots/30-price-calendar.png)

**How the price of a night is made**

1. **Rate card**: the season price if the night is in a season and the guest house has one, otherwise the all-year price. Only head office changes it.
2. **Head office change**: the latest one that covers the night, as a percent or a fixed price.
3. **Guest house or cluster change**: the latest one, always a percent, on top of step 2.

Percent changes are rounded to the nearest Rs 10. Two changes at the same step never add up: the latest wins. Only head office changes govt rates.

**Limits.** A property manager or cluster manager may go 15% up or down alone (*Approval limit* master, type *Rate*). More than that needs a reason and waits on the **Approvals** page. **Show new prices** lists old and new prices before anything is saved, and warns when a room moves into a higher GST slab.

![Change prices](docs/screenshots/31-change-prices.png)

**Guests who have booked keep their price.** Each booking stores the price of every night. Later price changes do not touch it. A night added later costs that day's price.

**Booking sites tab.** Head office sets an extra percent per site to help cover its commission. Rules can stop sales, ask for a minimum stay or keep rooms back. They apply to booking sites only, never to the front desk.

## OTA channels

![OTA channels](docs/screenshots/32-ota-channels.png)

> **Test mode.** Nothing is sent to MakeMyTrip or any other real site, and no real booking can arrive. The screens, room mapping and rules are ready, and a built-in test site stands in for the real ones.

* **Room mapping** links each room type and meal plan to the hotel, room and rate codes of a site. A room without codes is not sold there. The demo codes are made up.
* **What a site is sent:** rooms left on each night (without the govt quota), price and rules. Only what changed is sent. A large change goes out while the screen is open; on a server, run `python manage.py sync_channels` every few minutes too (`--all` checks everything again).
* **Bookings from a site** are saved with the site's reference and price, the money marked as paid through the OTA, and the commission. The same message twice does not make two bookings.
* **Needs attention:** a booking for a room that is already full is accepted and flagged, because the guest already has a confirmation. A message with an unknown room code is kept: fix the mapping and click **Try again**.
* **Dates and rooms** of an OTA booking are changed on the site, not at the desk, so both stay the same.

![Room mapping](docs/screenshots/33-room-mapping.png)

**To go live** you need an agreement with a channel manager company that covers the sites you sell on, its API key, and the hotel and room codes of each guest house. Then its connection is added in `backend/apps/channels/providers.py`, with an internet address where it can deliver bookings.

## Reports & MIS

![Reports overview](docs/screenshots/34-reports-overview.png)

Choose the period and the place at the top; everyone sees only their own part of the organisation. **Overview** shows the main figures against the same number of days before, and **MIS report (PDF)** prints them. **All reports** has 13 reports, each with Excel and PDF:

occupancy and revenue by guest house, cluster summary, daily figures, revenue by type, booking sites and commission, booking register, govt and complimentary stays, cancellations and refunds, money received, GST bill register, department dues, night audit and cash count, rate card.

* **Occupancy** = room nights sold / room nights available (dormitory beds count as rooms). **ADR** = room revenue / nights sold. **RevPAR** = room revenue / nights available. Revenue is before GST.
* Room revenue is the *booked* price of each night. The accounts use the *bills*, so the two differ while guests are still in house or have no invoice yet.

![All reports](docs/screenshots/35-all-reports.png)

## Tally, state accounts and GST return

![Accounting files](docs/screenshots/36-accounting-files.png)

Open **Accounts & tax**. Property and cluster managers can look; only head office Accounts (and head office admin) makes files.

**First time**

1. **Ledger names** tab: write each ledger as it is named in your Tally, and the state head codes. Cash has one ledger per guest house; tick the box to split others too.
2. A department whose ledger has another name in Tally: set *Tally ledger name* on the account in Django admin (*Accounts*).
3. Try the first file in a **test company** in Tally. The files follow Tally's published XML layout but have not been tried in a real Tally yet.

**Every month**

1. **Tally & state accounts** tab: choose the month and read **Check first** (guests without an invoice, days not closed, money kept from cancellations).
2. **Ledgers (XML)**, then in TallyPrime *Import → Masters*, and choose to ignore ledgers it already has.
3. **Entries (XML)**, then *Import → Transactions*. Tally lists anything it could not take under *Exceptions*.

| In StayHub | In the books |
|---|---|
| Invoice, restaurant bill | Guest or department (debit); income by type, CGST, SGST (credit) |
| Credit note | The same, reversed |
| Payment, advance | Cash, UPI, card... (debit); guest or department (credit) |
| Refund | Reversed |
| Security deposit | A liability until it is returned or moved to the bill |

StayHub keeps a list of files made. If the same days are chosen again it says who made them and whether anything changed since, and asks you to remove the earlier entries first.

**State accounts system.** The department's file layout is not known yet, so the Excel and CSV files are a plain list: date, guest house, head code, head, debit, credit, details, plus a summary by head.

**GST return** tab: working sheets for GSTR-1 (tables 4, 7, 8, 9B, 12 and 13) for your accountant to check. GST on advances (table 11), sales through booking sites (table 14) and corrections of earlier months are not worked out.

![GST return](docs/screenshots/37-gst-return.png)

**Not in the files:** booking site commission (enter the site's own invoice in Tally), cash sent to the bank, small cash expenses, and purchases. Money kept from a cancelled booking stays in the guests' ledger until Accounts decides on it.

On a demo computer most past stays have no invoice, so the files show far more money received than income.

## Corporate & govt

![Room requests](docs/screenshots/38-corporate-requests.png)

Open **Corporate & govt**. Protocol cell, State reservations, Accounts and head office work here; cluster and property managers see what concerns their own guest houses.

**Room requests** are the letters in which a department or company asks for rooms.

1. **Enter a letter**: the account, letter number and date, guest house, dates, rooms, the leader and the other people. No room is held yet.
2. **Allot rooms**: check the free rooms and the price. You can give another guest house, other dates or other rooms than the letter asks for. This makes the booking, with the usual rules for govt rates and approval.
3. Print the **Allotment letter**. It is ready once the booking is confirmed.
4. Or **Refuse** with a reason, and print the **Regret letter**. **Withdrawn** is for a department that no longer needs the rooms.

If an allotted booking is cancelled or rejected later, the letter goes back to *Waiting*.

![Allotting rooms](docs/screenshots/39-allot-rooms.png)

**Official bookings** lists every stay booked for an account. **Official booking** makes one without a letter. For officers on duty it still needs a letter or order number.

* Write the other people one per line. The names can be corrected later on the booking.
* **Who pays**: *Bill to the account, pay later* sends the bill to the office after the stay. *Pay at the guest house* takes the money at check-out, and the bill is still in the account's name.
* The room limit of a govt grade counts for each officer named, so three officers may have three rooms.

**Accounts** are the departments, companies and travel agents.

![Account page](docs/screenshots/40-account.png)

* **Credit used** = unpaid bills + stays booked but not billed yet, at every guest house. A booking that goes above the **credit limit** waits for head office under *Approvals*. A limit of 0 means no limit.
* **Agreed discount** comes off the public rate by itself, with no approval. It is not used with govt rates.
* **Govt grade** of an account is set by the Super admin only.
* **Statement of account**: bills, credit notes and payments between two dates, with the balance after each. PDF or Excel. Advances for stays that are not billed yet are not in it.
* **Bills & payment** records a cheque or transfer and shares it over the unpaid bills.

**Not built:** attaching a scan of the letter, and sending letters by email. The wording of both letters is ours; change it in `backend/apps/corporate/pdf.py` if your office has a fixed text.

## Guests

![Guests](docs/screenshots/41-guests.png)

Every booking, from the desk, a department or a booking site, adds to the guest's record by itself. The list can be searched by name, mobile or city, and shows repeat guests, VIPs, guests in house and blocked guests.

* **Who sees what:** you see the guests who booked at your guest houses, and their stays there only. The profile itself (note, VIP, block list) is one for the whole state.
* **Spend** is what the guest paid for: the folio with food and extras, or the booked price when there is no folio. Stays billed to a department are counted as stays but not as spend.
* **VIP** is marked by the property manager or above. A guest who spent Rs 40,000 or more is also a **VIP**, without being marked. It counts the spend at the guest houses you can see; the Super admin changes the amount under **Super admin → Settings** (0 = off).
* **Note for staff** (for example *prefers the ground floor*) shows at the next booking and at check-in.
* **Aadhaar numbers** show only the last 4 digits on this screen.

![Guest page](docs/screenshots/42-guest-page.png)

**Block list.** The property manager or above blocks a guest, with a reason and what happened. From then on:

* a new booking with that **mobile number**, whatever the name, holds its rooms but waits for head office under *Approvals*. Head office can also book directly; that is kept on record;
* bookings made before the block stay. The booking page and check-in show a warning;
* a booking from a site such as MakeMyTrip is already confirmed to the guest, so it is accepted and flagged *Needs attention*;
* the name and number of a blocked guest cannot be changed by the desk;
* head office takes a guest off the list, with a reason. A block reason can also name a role that may do so (*Guest block reasons* in Django admin).

Every block, VIP mark, note and change of details is in the guest's **History** with name and time.

![Returning guest on a new booking](docs/screenshots/43-returning-guest.png)

**ID photo (optional).** Add a photo of the guest's ID at check-in or on the guest's page: JPG, PNG or WEBP, up to 10 MB, at most 4 per guest. A missing or bad photo never stops a check-in.

![ID photo on the guest page](docs/screenshots/45-id-photo.png)

* Only users who may change guest details see the photos. They have no public web address, and who added or removed one is in the guest's *History*.
* For Aadhaar, use a copy with the first 8 digits hidden.
* The photos are in `backend/private_files`. **Back up this folder together with the database.** `PRIVATE_ROOT` in the environment moves it elsewhere.

**Form C (optional).** On a booking, **Fill Form C** takes the particulars of a foreign guest: passport, visa or OCI card, and journey. Only the name is needed to save, and nothing in StayHub waits for the form.

![Form C on a booking](docs/screenshots/44-form-c.png)

* Add one form for each foreign guest. On the next stay the passport and visa details are filled in from last time.
* **Print** makes a PDF for the guest to sign. The dates and times of arrival and departure come from the booking.
* StayHub **does not send** the form. Enter it at [indianfrro.gov.in](https://indianfrro.gov.in), then click **Mark as sent** and note the reference. The form is then locked. After check-out, do the same for the departure.

> **Optional in StayHub, not in law.** The [Immigration and Foreigners Rules, 2025](https://www.mha.gov.in/files/acts_rules_documets/Immigration_and_Foreigners_Rules_2025_16092025.pdf) (rule 17; the form is now called Form III) ask the guest house to report every foreign guest, OCI card holders included, within 24 hours of arrival and again of departure, and to keep the record for a year. StayHub shows the time limit but does not enforce it.

**Not built:** sending Form C to the FRRO website by itself, a list of all foreign guests without a form, joining two profiles of the same person, and recognising a blocked guest who gives another mobile number.

## Feedback

![Feedback](docs/screenshots/46-feedback.png)

**Asking the guest.** *Feedback → Ask guests* lists everyone who checked out in the last 7 days. **WhatsApp** opens WhatsApp with the message and the guest's own link ready; press send there. **Copy message** is for SMS or email. The same buttons are on the page of a finished booking.

* The guest needs no login. The page asks for 1 to 5 stars, room, cleanliness, staff and food if they like, and a comment. A link can be answered once, up to 60 days after check-out.
* Ask **every** guest. Google does not allow asking only the happy ones, so after the survey the Google link is offered to all, whatever stars they gave.
* Guests can open the link only when StayHub runs on a server with a web address. If that address is not the one staff use, the Super admin sets it under **Super admin → Settings**. The message is changed there too.

![The guest's survey](docs/screenshots/47-survey.png)

**Reviews.** All reviews of the chosen days with the average, the share of happy guests, ratings by area, the trend, and the lowest and best rated guest houses (3 reviews or more).

* **Add a review** copies one from Google, a booking site or the comment book. One typed in by mistake can be taken out, with a reason. A guest's own survey answer cannot be taken out or changed.
* 1 or 2 stars **needs a reply**, and shows on the dashboard until it has one. Write the reply, then send it on WhatsApp, or copy it to Google or the booking site and mark it as posted.
* **Google links** holds the review link of each guest house.
* **Who does what:** the property manager and above reply, add reviews and set links. The front desk asks guests and reads. Accounts only reads.
* *Reports → All reports* has **Guest ratings by guest house** and **Guest feedback**, as Excel or PDF.

**Not built:** sending by itself after check-out (needs a WhatsApp Business or SMS provider), and reading or answering Google reviews from StayHub (needs Google's approval and verified profiles).

## Super admin

![Super admin](docs/screenshots/51-super-admin.png)

Only the Super admin sees this screen. Everything on it works at once, for everyone.

* **Overview:** what is still to set up (no cluster manager, no GSTIN, demo logins still on), users by role, and the latest changes.
* **Clusters:** add a cluster, choose its guest houses and its manager. A cluster can be removed once no guest house is left in it.
* **Guest houses:** every guest house with its cluster and manager. *Close* stops new bookings; bookings already made stay.
* **Roles & limits:** which pages each role can open, and the most it may give as a discount, a refund or a price change before it needs approval. *Users & rights* and *Super admin* can never be given in full to another role.
* **Tax & bills:** GST rates, and the name, GSTIN and address printed on bills and letters. A new rate counts for new charges; bills already made do not change.
* **Settings:** sign-in rules, night audit times, the VIP amount, and the feedback message.
* **Connections:** payment gateways and SMS, WhatsApp and email providers. Only the *name* of a key is kept here. The key itself goes into the `.env` file on the server.

![Roles and limits](docs/screenshots/52-roles-limits.png)

**Activity log.** Every change to users, rights, prices, settings, masters and guest houses is kept with the person, the time, the old value and the new one, and can be taken as Excel. Nobody can change or delete a line, and passwords are never written in it. It starts on the day this version is installed. Bookings, bills, guests and room status keep a history of their own on their pages.

![Activity log](docs/screenshots/53-activity-log.png)

**Sign-in rules** (all under *Settings*):

| Rule | At the start |
|---|---|
| A password given by the Super admin must be changed at the first sign-in | Always |
| Shortest password | 8 characters |
| New password after | 90 days (0 = never) |
| Login locked after wrong passwords | 5 tries, for 15 minutes |
| Signed out when not used | 30 minutes (the kitchen screen stays on) |

**Own rights for one person.** In *Users & rights*, open a user and tick *Own rights for this person*: more or less than the role, page by page, with a last day and a reason. For example while covering for someone on leave.

**Not built:** signing in as another user, a one-time code by SMS, and real connections to payment, SMS or WhatsApp providers (each needs an account with the provider).

## Govt room quota

![Govt room quota](docs/screenshots/15-govt-quota.png)

The Super admin can keep rooms of a type at a guest house for govt bookings: open the guest house, then **Govt room quota → Add**.

* Public, OTA and walk-in bookings cannot take quota rooms. The booking form says, for example, *Super Dlx (0 free, 1 more kept for govt bookings)*.
* A govt or complimentary booking uses quota rooms first, then any other free room.
* **Release days:** quota rooms nobody has claimed go on general sale that many days before the night, so they do not stand empty (0 = never released).
* **From / To** limit a quota to a period, for example an assembly session. Leave them empty for always.
* Only the Super admin may add or change a quota, even if a role is given full rights; everyone with bookings access can see it. It is also in Django admin under *Govt room quotas*.
* On a demo computer, TRH Sukhatal keeps 2 Super Deluxe rooms for govt so you can see it working.

---

## Next phases

1. **An SMS, WhatsApp or email** on booking and for feedback (needs an account with a provider).
2. **Front desk and billing**: folio with extra charges, GST invoice and receipt numbering, payment gateway (central or per guest house).
3. **Connect a real channel manager** (rates and the OTA screens are done, in test mode).
4. **State accounts system**: change the file to the department's own layout once it is known (`backend/apps/reports/state.py`).
5. **Send the MIS report by email** every day, week or month (needs an email account to send from).

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `'python' is not recognized` | Reinstall Python and tick "Add python.exe to PATH". Then open a new Command Prompt. |
| `'next' is not recognized` | The dashboard's packages are not installed in this folder. Use the newest `start-frontend.bat`, which installs them, or run `npm install` in the `frontend` folder. |
| `'npm' is not recognized` | Install Node.js LTS, then open a new Command Prompt. |
| Dashboard says "Cannot reach the StayHub server" | The backend window is closed. Start `start-backend.bat` again. |
| "Wrong username or password" | Use a demo username and `StayHub@2026`. If you changed it, the Super admin can set a new one in **Users & rights**. If the Super admin forgot theirs, run `python manage.py create_superadmin` with the same username. |
| "Too many wrong passwords" | The login opens again after 15 minutes. The Super admin can open it at once in **Users & rights** with *Unlock now*. If it is the Super admin's own login, run `python manage.py create_superadmin` with the same username. |
| "Choose your own password" at sign-in | The password was set by the Super admin, or is older than 90 days. Choose a new one. The days are set under **Super admin → Settings**. |
| Start again with fresh demo data | Close both windows, delete `backend\db.sqlite3` and `backend\private_files`, run `python manage.py migrate`, `python manage.py seed_demo`, `python manage.py seed_bookings`, `python manage.py seed_housekeeping`, `python manage.py seed_restaurant`, `python manage.py seed_night_audit`, `python manage.py seed_channels`, `python manage.py seed_corporate`, `python manage.py seed_guests` and `python manage.py seed_feedback`. |
| Dashboard shows 0% occupancy | No bookings yet. On a demo computer run `python manage.py seed_bookings` (start-backend.bat does this once by itself). Never on the live server. |
| Port 8000 or 3000 already in use | Close the other program, or restart the computer. |

## Running the checks

```
cd backend
.venv\Scripts\activate
python manage.py test
```
