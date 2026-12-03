"""
Reset all TEST activity before the real event, while keeping every
generated QR code (tickets + vouchers) intact — nothing needs reprinting.

This clears:
  - All purchase/transaction history (test sales)
  - All registrations (name/faculty/phone/status reset to inactive)
  - Voucher balances reset back to their starting amount

This does NOT touch:
  - The QR codes themselves (all 1510 stay exactly as printed)
  - Any code's type (ticket/voucher) or voucher starting amount

Run this ONCE, right before the real event starts:
    python reset_event_data.py
"""
from db import get_db, init_db


def reset():
    init_db()
    with get_db() as conn:
        purchases_deleted = conn.execute("DELETE FROM purchases").rowcount
        conn.execute("""
            UPDATE qrcodes
            SET status='inactive', name=NULL, faculty=NULL, phone=NULL, registered_at=NULL,
                wallet_balance = wallet_initial
        """)
        total_codes = conn.execute("SELECT COUNT(*) AS n FROM qrcodes").fetchone()["n"]

    print(f"Cleared {purchases_deleted} test purchase(s).")
    print(f"Reset all {total_codes} QR codes to inactive/unregistered (vouchers reset to full balance).")
    print("All QR codes and their printed images are untouched — ready for the real event.")


if __name__ == "__main__":
    confirm = input("This will erase ALL registrations and purchases (test data). Type 'yes' to confirm: ")
    if confirm.strip().lower() == "yes":
        reset()
    else:
        print("Cancelled. Nothing was changed.")
