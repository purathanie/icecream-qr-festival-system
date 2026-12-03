from flask import Flask, render_template, request, jsonify
from datetime import datetime
from db import get_db, init_db

app = Flask(__name__)

STALLS = ["Stall 1", "Stall 2", "Stall 3", "Stall 4", "Stall 5",
          "Game Stall 1", "Game Stall 2"]  # add/rename game stalls as needed


@app.before_request
def ensure_db():
    init_db()


# ---------- PAGES ----------

@app.route("/")
def home():
    return render_template("index.html", stalls=STALLS)


@app.route("/register")
def register_page():
    return render_template("register.html")


@app.route("/scan")
def scan_page():
    return render_template("scan.html", stalls=STALLS)


@app.route("/dashboard")
def dashboard_page():
    return render_template("dashboard.html")


@app.route("/admin")
def admin_page():
    return render_template("admin.html")


# ---------- API: REGISTRATION ----------

@app.route("/api/register", methods=["POST"])
def api_register():
    data = request.get_json(force=True)
    code = (data.get("code") or "").strip().upper()
    name = (data.get("name") or "").strip()
    faculty = (data.get("faculty") or "").strip()
    phone = (data.get("phone") or "").strip()

    if not code or not name or not faculty or not phone:
        return jsonify(ok=False, error="All fields are required."), 400

    with get_db() as conn:
        row = conn.execute("SELECT * FROM qrcodes WHERE code = ?", (code,)).fetchone()
        if row is None:
            return jsonify(ok=False, error="QR code not recognized (not in the pre-generated batch)."), 404
        if row["status"] == "active":
            return jsonify(ok=False, error=f"This QR is already registered to {row['name']}."), 409

        # New owner_id every time a code is (re)registered. This is the key
        # fix: past purchases carry the OLD owner_id, so once this code is
        # reused for a new person, their dashboard total starts at zero —
        # old purchase history stays correctly attached to the old owner
        # for revenue accounting, but never bleeds into the new person's total.
        next_owner_id = conn.execute("SELECT COALESCE(MAX(owner_id), 0) + 1 AS n FROM qrcodes").fetchone()["n"]

        # Voucher codes reset to full balance on every fresh registration
        update_wallet = ""
        params = [name, faculty, phone, datetime.now().isoformat(), next_owner_id]
        if row["code_type"] == "voucher":
            update_wallet = ", wallet_balance = wallet_initial"

        conn.execute(
            f"""UPDATE qrcodes
               SET status='active', name=?, faculty=?, phone=?, registered_at=?, owner_id=?
               {update_wallet}
               WHERE code=?""",
            (*params, code),
        )

    msg = f"Registered successfully for {name}."
    if row["code_type"] == "voucher":
        msg += f" Voucher balance: Rs. {row['wallet_initial']}."
    return jsonify(ok=True, message=msg)


# ---------- API: SCAN / VALIDATE ----------

@app.route("/api/validate", methods=["POST"])
def api_validate():
    """Called right after a QR is scanned, before amount entry."""
    data = request.get_json(force=True)
    code = (data.get("code") or "").strip().upper()

    with get_db() as conn:
        row = conn.execute("SELECT * FROM qrcodes WHERE code = ?", (code,)).fetchone()

    if row is None:
        return jsonify(ok=False, error="Invalid QR code — not found."), 404
    if row["status"] != "active":
        return jsonify(ok=False, error="This QR code is not registered yet. Send to registration desk."), 403

    return jsonify(
        ok=True,
        name=row["name"],
        faculty=row["faculty"],
        code_type=row["code_type"],
        wallet_balance=row["wallet_balance"] if row["code_type"] == "voucher" else None,
    )


# ---------- API: RECORD PURCHASE ----------

@app.route("/api/purchase", methods=["POST"])
def api_purchase():
    data = request.get_json(force=True)
    code = (data.get("code") or "").strip().upper()
    stall = (data.get("stall") or "Unknown").strip()

    try:
        amount = float(data.get("amount"))
    except (TypeError, ValueError):
        return jsonify(ok=False, error="Invalid amount."), 400

    if amount <= 0:
        return jsonify(ok=False, error="Amount must be greater than 0."), 400

    with get_db() as conn:
        row = conn.execute("SELECT * FROM qrcodes WHERE code = ?", (code,)).fetchone()
        if row is None or row["status"] != "active":
            return jsonify(ok=False, error="QR not valid/registered."), 403

        if row["code_type"] == "voucher":
            if amount > row["wallet_balance"] + 1e-9:
                return jsonify(
                    ok=False,
                    error=f"Insufficient voucher balance. Remaining: Rs. {row['wallet_balance']:.2f}",
                ), 402
            new_balance = row["wallet_balance"] - amount
            conn.execute("UPDATE qrcodes SET wallet_balance=? WHERE code=?", (new_balance, code))

        conn.execute(
            "INSERT INTO purchases (code, owner_id, amount, stall) VALUES (?, ?, ?, ?)",
            (code, row["owner_id"], amount, stall),
        )

        # Total for THIS registration session only (owner_id-scoped) —
        # fixes the old bug where a reused code showed the previous
        # person's cumulative total.
        total = conn.execute(
            "SELECT COALESCE(SUM(amount),0) AS t FROM purchases WHERE code=? AND owner_id=?",
            (code, row["owner_id"]),
        ).fetchone()["t"]

    resp = dict(ok=True, message="Purchase recorded.", new_total=total, name=row["name"], code_type=row["code_type"])
    if row["code_type"] == "voucher":
        resp["remaining_balance"] = new_balance
    return jsonify(**resp)


# ---------- API: DASHBOARD DATA ----------

@app.route("/api/dashboard")
def api_dashboard():
    with get_db() as conn:
        # Ranking only counts 'ticket' codes, and only purchases matching
        # the code's CURRENT owner_id — so a deactivated+reused ticket's
        # old purchases never attach to whoever registers it next.
        totals = conn.execute("""
            SELECT q.code, q.name, q.faculty,
                   COALESCE(SUM(p.amount), 0) AS total,
                   COUNT(p.id) AS purchase_count
            FROM qrcodes q
            LEFT JOIN purchases p ON p.code = q.code AND p.owner_id = q.owner_id
            WHERE q.status = 'active' AND q.code_type = 'ticket'
            GROUP BY q.code
            ORDER BY total DESC
        """).fetchall()

        summary = conn.execute("""
            SELECT
              (SELECT COUNT(*) FROM qrcodes WHERE code_type='ticket') AS total_qr,
              (SELECT COUNT(*) FROM qrcodes WHERE status='active' AND code_type='ticket') AS registered,
              (SELECT COUNT(*) FROM qrcodes WHERE code_type='voucher') AS total_vouchers,
              (SELECT COUNT(*) FROM qrcodes WHERE status='active' AND code_type='voucher') AS vouchers_redeemed,
              (SELECT COALESCE(SUM(amount),0) FROM purchases) AS revenue,
              (SELECT COUNT(*) FROM purchases) AS total_sales
        """).fetchone()

        by_stall = conn.execute("""
            SELECT stall, COALESCE(SUM(amount),0) AS total, COUNT(*) AS sales
            FROM purchases GROUP BY stall
        """).fetchall()

    ranking = [dict(r) for r in totals if r["total"] > 0]
    return jsonify(
        ok=True,
        summary=dict(summary),
        ranking=ranking,
        by_stall=[dict(r) for r in by_stall],
    )


# ---------- API: ADMIN - FULL REVIEW ----------

@app.route("/api/admin/deactivate", methods=["POST"])
def api_admin_deactivate():
    data = request.get_json(force=True)
    code = (data.get("code") or "").strip().upper()

    with get_db() as conn:
        row = conn.execute("SELECT * FROM qrcodes WHERE code = ?", (code,)).fetchone()
        if row is None:
            return jsonify(ok=False, error="QR code not found."), 404

        # Void this registration's purchases too, so revenue/sales counts
        # correctly reduce — deactivate now fully undoes this registration,
        # as if it never happened. Only purchases from THIS registration
        # session (current owner_id) are removed; any earlier sessions on
        # this same code (from before a previous deactivate) are untouched.
        removed = conn.execute(
            "DELETE FROM purchases WHERE code=? AND owner_id=?", (code, row["owner_id"])
        ).rowcount

        conn.execute(
            """UPDATE qrcodes
               SET status='inactive', name=NULL, faculty=NULL, phone=NULL, registered_at=NULL
               WHERE code=?""",
            (code,),
        )

    msg = f"{code} deactivated and cleared. It can be re-registered fresh."
    if removed:
        msg += f" {removed} purchase(s) from this registration were also removed from revenue/sales totals."
    return jsonify(ok=True, message=msg)


@app.route("/api/admin/qrcodes")
def api_admin_qrcodes():
    with get_db() as conn:
        rows = conn.execute("""
            SELECT code, status, name, faculty, phone, registered_at,
                   code_type, wallet_initial, wallet_balance
            FROM qrcodes ORDER BY registered_at DESC
        """).fetchall()
    return jsonify(ok=True, qrcodes=[dict(r) for r in rows])


@app.route("/api/admin/purchases")
def api_admin_purchases():
    with get_db() as conn:
        rows = conn.execute("""
            SELECT p.id, p.code, p.owner_id, q.code_type,
                   CASE WHEN p.owner_id = q.owner_id THEN q.name ELSE '(previous holder)' END AS name,
                   CASE WHEN p.owner_id = q.owner_id THEN q.faculty ELSE '-' END AS faculty,
                   p.amount, p.stall, p.created_at
            FROM purchases p
            LEFT JOIN qrcodes q ON q.code = p.code
            ORDER BY p.created_at DESC
        """).fetchall()
    return jsonify(ok=True, purchases=[dict(r) for r in rows])


@app.route("/api/admin/export/qrcodes.csv")
def export_qrcodes_csv():
    import csv, io
    with get_db() as conn:
        rows = conn.execute("""
            SELECT code, status, name, faculty, phone, registered_at,
                   code_type, wallet_initial, wallet_balance
            FROM qrcodes ORDER BY registered_at DESC
        """).fetchall()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Code", "Status", "Name", "Faculty", "Phone", "Registered At", "Type", "Wallet Initial", "Wallet Balance"])
    for r in rows:
        writer.writerow([r["code"], r["status"], r["name"], r["faculty"], r["phone"], r["registered_at"],
                          r["code_type"], r["wallet_initial"], r["wallet_balance"]])

    return app.response_class(
        buf.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=qrcodes.csv"},
    )


@app.route("/api/admin/export/purchases.csv")
def export_purchases_csv():
    import csv, io
    with get_db() as conn:
        rows = conn.execute("""
            SELECT p.id, p.code, q.code_type,
                   CASE WHEN p.owner_id = q.owner_id THEN q.name ELSE '(previous holder)' END AS name,
                   CASE WHEN p.owner_id = q.owner_id THEN q.faculty ELSE '-' END AS faculty,
                   p.amount, p.stall, p.created_at
            FROM purchases p
            LEFT JOIN qrcodes q ON q.code = p.code
            ORDER BY p.created_at DESC
        """).fetchall()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["ID", "Code", "Type", "Name", "Faculty", "Amount", "Stall", "Timestamp"])
    for r in rows:
        writer.writerow([r["id"], r["code"], r["code_type"], r["name"], r["faculty"], r["amount"], r["stall"], r["created_at"]])

    return app.response_class(
        buf.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=purchases.csv"},
    )


if __name__ == "__main__":
    init_db()
    # host=0.0.0.0 so other devices on your hotspot can reach it
    # ssl_context='adhoc' enables HTTPS (self-signed cert) — required for
    # mobile browsers to allow camera access for QR scanning
    app.run(host="0.0.0.0", port=5000, debug=True, ssl_context="adhoc")
