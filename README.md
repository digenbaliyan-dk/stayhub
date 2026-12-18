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
| **Dashboard** (`frontend/`) | **Next.js + TypeScript + Tailwind + ECharts**. Login, a menu that changes with the user's role, KPI tiles and charts, Properties, Masters and Users screens. |
| **Seed data** | 49 guest houses in 6 clusters, 988 rooms with the same room counts and rates as the demo HTML, and 11 demo users (one per role). |
| **Excel import** | Brings old guest house data in from an Excel sheet (`import_excel`). |
| **Guest house and room screens** | Open any guest house to edit its details and rooms, add a run of rooms (e.g. 201 to 210), or switch a room off. Head office adds new guest houses. Room counts per type always match the real rooms. |
| **User setup** | The Super admin adds users, picks their role and where they work, gives govt-rate eligibility and approval rights, and resets passwords, all from the Users & rights screen. |
| **Tests** | 21 automatic checks that the access rules and these screens work (`python manage.py test`). |

The dashboard's occupancy and revenue numbers are **sample figures** until the Bookings module is built. Guest houses, rooms and rates are real data from the masters.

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
2. Double-click **`scripts\start-frontend.bat`**. A second window opens, and after a few seconds your browser opens <http://localhost:3000>. **Keep it open too.**
3. Sign in with one of the demo accounts below.

To stop StayHub, close the two black windows.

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
| `hk.sukhatal` | Housekeeping | L5 | Housekeeping at TRH Sukhatal only |

These are for trying the system. Before real use, the Super admin changes their passwords or makes them inactive.

### Things to try

* Sign in as `ho.admin`, then as `pm.sukhatal`: the dashboard, the menu and the Properties list change with the level.
* Sign in as `ho.admin`, open **Properties**, click *TRH Sukhatal*, then **Add rooms**. Then sign in as `pm.sukhatal`: the same page lets them edit phone, email and timings, but the name, cluster and GSTIN show a padlock (head office only).
* Sign in as `superadmin`, open **Users & rights**, click **Add user**. Choose the role first; the *Works in* list then shows only units that fit that role.
* Open **Masters** in the menu and click *Tariffs (rate card)*: a cluster manager sees only their cluster's rates.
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

`seed_demo --no-demo-users` loads the masters and the 49 guest houses with their rooms, but no logins. `create_superadmin` asks for a username and a password (typed twice, never shown) and creates the one Super admin. That person then signs in and creates every other user from **Users & rights**. Run `create_superadmin` again with the same username to reset a forgotten Super admin password.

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
* **Roles** (Super admin, Head office admin, Cluster manager, Property manager, Front desk, Housekeeping, and others) give *Full*, *View only* or *No access* to each module. The Super admin can change these in Django admin under *Roles*, or give one user an exception (*User permission override*).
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
│   │   ├── guests/         5. guest categories, govt entitlement, accounts
│   │   ├── tariffs/        6. seasons, meal plans, rate card, policies
│   │   ├── finance/        7. GST, invoice series, payment modes, gateways, Tally mapping
│   │   ├── channels/       9. OTA and govt booking sources, notifications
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

---

## Next phases

1. **Bookings and availability**: booking register, room calendar, govt requisitions and allotment.
2. **Front desk and billing**: check-in with ID proof, folio, GST invoice, payments (central or per-guest-house gateway).
3. **Housekeeping and night audit.**
4. **Rates and OTA channel manager.**
5. **Reports and accounting exports** to Tally and the state accounts system.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `'python' is not recognized` | Reinstall Python and tick "Add python.exe to PATH". Then open a new Command Prompt. |
| `'npm' is not recognized` | Install Node.js LTS, then open a new Command Prompt. |
| Dashboard says "Cannot reach the StayHub server" | The backend window is closed. Start `start-backend.bat` again. |
| "Wrong username or password" | Use a demo username and `StayHub@2026`. If you changed it, the Super admin can set a new one in **Users & rights**. If the Super admin forgot theirs, run `python manage.py create_superadmin` with the same username. |
| Start again with fresh demo data | Close both windows, delete `backend\db.sqlite3`, run `python manage.py migrate` and `python manage.py seed_demo`. |
| Port 8000 or 3000 already in use | Close the other program, or restart the computer. |

## Running the checks

```
cd backend
.venv\Scripts\activate
python manage.py test
```
