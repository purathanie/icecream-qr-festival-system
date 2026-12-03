# 🍦 Ice Cream Festival QR System

A local (no-internet) QR-based ticketing + sales tracking system for your faculty's ice cream festival.

## How it works

1. **You pre-generate 1000 unique QR codes** ahead of time (`generate_qr.py`). They go into the database as `inactive` and get saved as PNGs you can print.
2. **At the registration desk**, staff scan/type a QR code and enter the buyer's name, faculty, and phone. This flips the code to `active`. Only active codes can be used to buy ice cream.
3. **At each of the 5 stalls**, a member opens `https://<your-laptop-ip>:5000/scan` in their phone/PC browser (connected to your hotspot). They scan a QR with the camera, the system checks it's active, shows the buyer's name, staff enters the amount, and it's saved instantly to your main database.
4. **The dashboard** (`https://<your-laptop-ip>:5000/dashboard`) auto-refreshes every 4 seconds showing live rankings by total amount spent — perfect for announcing the winner at the end.

No native app needed — everything runs in the browser, so it works on Android, iPhone, Windows, and Mac alike.

---

## Setup (on your laptop = main server)

### 1. Install Python dependencies
```bash
pip install -r requirements.txt
```

### 2. Generate your 1000 QR codes
```bash
python generate_qr.py --count 1000
```
This creates:
- 1000 PNG files in `qr_codes/` (print these — e.g. using Word/PowerPoint mail merge, or just batch-print the folder)
- 1000 rows in `icecream_fest.db`, all starting as `inactive`

Each code looks like `ICF-7K3F9QZP` — short, unique, unambiguous characters (no confusing 0/O/1/I/L).

### 3. Start your phone hotspot
Turn on your laptop's mobile hotspot (or a dedicated router with no internet uplink — doesn't matter, no internet is needed at all). Connect your 5 stall devices + registration desk device to it.

### 4. Find your laptop's local IP
```bash
# Windows
ipconfig
# Mac/Linux
ifconfig   # or: ip addr
```
Look for something like `192.168.1.1` or `192.168.43.1` (typical hotspot IP ranges).

### 5. Run the server
```bash
python app.py
```
It starts on port 5000, accessible to all devices on your hotspot.

### 6. On each device, open in browser:
| Purpose | URL |
|---|---|
| Registration desk | `https://<your-ip>:5000/register` |
| Each of the 5 stalls | `https://<your-ip>:5000/scan` |
| Dashboard (projector/TV) | `https://<your-ip>:5000/dashboard` |
| Admin — full review + CSV export | `https://<your-ip>:5000/admin` |
| Home/menu | `https://<your-ip>:5000/` |

Example: if your laptop's IP is `192.168.43.1`, stalls go to `https://192.168.43.1:5000/scan`.

---

## Adding more QR codes later (safe, doesn't touch existing data)

**500 more normal tickets:**
```bash
python generate_qr.py --count 500
```
This ADDS 500 new unique tickets on top of whatever already exists — your original 1000 (and their registrations/sales) are completely untouched.

**100 voucher codes for game winners (Rs. 500 prepaid balance):**
```bash
python generate_qr.py --count 100 --type voucher --wallet 500
```
This creates 100 QR codes (prefixed `VCH-` by default) that work on the **same scan page, same stalls** — but behave differently:
- Vouchers start with a Rs. 500 balance
- Each purchase **deducts** from that balance instead of adding to a spending total
- If someone tries to spend more than their remaining balance, the sale is blocked with an "insufficient balance" message
- Vouchers work at **both ice cream stalls and game stalls** — same QR, same scanner, just pick the right stall name from the dropdown
- Vouchers do **not** appear in the ranking/leaderboard (that's only for regular tickets who pay cash)
- Give a voucher QR to a game winner and have them register it at the desk like a normal ticket (name/faculty/phone) — the registration desk works the same for both types

You can print these fresh 500 tickets + 100 vouchers the same way as before, straight from the `qr_codes/` folder.

## Fixed: reused-ticket bug

Earlier, if you deactivated a ticket (via Admin → Deactivate) and registered it to a new person, the new person would incorrectly inherit the old person's spending total on the dashboard. **This is now fixed** — each registration is tracked separately internally, so:
- Deactivating + re-registering a ticket always starts the new person at Rs. 0
- The old person's original purchases are still preserved in the Admin → Transactions log and still count toward total festival revenue (that money was genuinely collected) — they just won't inflate the new person's leaderboard total
- In the Admin transactions log, old purchases from a previous holder of a reused code show as "(previous holder)" so you can still audit exactly what happened

**No action needed from you** — this fix applies automatically the next time you run the app, even on your existing database (it migrates itself safely, keeping all your existing 1000 tickets' data intact).



- **Camera access requires HTTPS.** The app runs with a self-signed certificate (`ssl_context='adhoc'` in `app.py`), so use **`https://`** (not `http://`) on all devices — e.g. `https://192.168.137.1:5000/scan`. Each browser will show a "not private" warning the first time (normal for self-signed certs) — tap through it ("Advanced → Proceed" on Android, "Show Details → visit this website" on iPhone). Staff can also just type the code manually as a fallback (there's a text field on both pages).
- **Firewall**: make sure your laptop's firewall allows incoming connections on port 5000 from the local network.
- **Backup**: your `icecream_fest.db` file is the single source of truth — back it up periodically during the event (just copy the file) in case of laptop issues.
- **Duplicate registration**: if someone tries to register an already-active code, the system blocks it and shows whose name it's under — prevents double registration.
- **Re-selling to the same code**: currently unlimited re-purchases are allowed per code (so one person can buy multiple ice creams throughout the day, all adding to their total) — this is what makes the "highest purchaser" ranking meaningful. If you instead want **one ice cream per code only**, tell me and I'll add that restriction.

## File structure
```
icecream_qr_system/
├── app.py              # Flask server (all routes/API)
├── db.py                # SQLite schema + connection helper
├── generate_qr.py       # Pre-generates N unique QR codes
├── requirements.txt
├── templates/
│   ├── index.html        # Menu/home page
│   ├── register.html     # Registration desk UI
│   ├── scan.html         # Stall scanner UI
│   └── dashboard.html    # Live leaderboard
└── qr_codes/             # Generated PNGs (after running generate_qr.py)
```

## For your mini project report
This demonstrates: REST API design (Flask), relational DB design (SQLite, 2 tables with FK relationship), QR code generation (`qrcode` lib), browser-based camera QR scanning (`html5-qrcode` JS lib), real-time dashboard polling, and a fully offline local-network client-server architecture (no cloud dependency) — relevant CE topics: networking (hotspot/LAN), client-server model, database design, and web technologies.
