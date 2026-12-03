"""
Pre-generate N unique QR codes for the ice cream festival.
Each QR encodes a short unique code (not a URL) so scanning works with
zero internet dependency. Codes are inserted into the DB as 'inactive'.
They only become usable once a person registers with that code.

Supports two types:
  --type ticket   (default) normal entry ticket, spending is tracked for
                   the leaderboard, no balance cap.
  --type voucher  prepaid balance (e.g. Rs. 500 for game winners), balance
                   is deducted on each purchase and blocks once empty.
                   Does NOT count toward the leaderboard.

Examples:
    python generate_qr.py --count 1000                      # normal tickets
    python generate_qr.py --count 500                        # adds 500 MORE tickets (safe, doesn't touch existing 1000)
    python generate_qr.py --count 100 --type voucher --wallet 500 --prefix VCH
"""
import argparse
import os
import secrets
import string
import qrcode
from db import get_db, init_db

ALPHABET = string.ascii_uppercase + string.digits
CONFUSING = set("0O1IL")
SAFE_ALPHABET = "".join(c for c in ALPHABET if c not in CONFUSING)


def make_unique_code(prefix):
    suffix = "".join(secrets.choice(SAFE_ALPHABET) for _ in range(8))
    return f"{prefix}-{suffix}"


def generate(count: int, out_dir: str, prefix: str, code_type: str, wallet: float):
    os.makedirs(out_dir, exist_ok=True)
    init_db()

    codes = set()
    with get_db() as conn:
        existing = {r["code"] for r in conn.execute("SELECT code FROM qrcodes")}

    while len(codes) < count:
        c = make_unique_code(prefix)
        if c not in existing and c not in codes:
            codes.add(c)

    with get_db() as conn:
        if code_type == "voucher":
            conn.executemany(
                """INSERT INTO qrcodes (code, status, code_type, wallet_initial, wallet_balance)
                   VALUES (?, 'inactive', 'voucher', ?, ?)""",
                [(c, wallet, wallet) for c in codes],
            )
        else:
            conn.executemany(
                "INSERT INTO qrcodes (code, status, code_type) VALUES (?, 'inactive', 'ticket')",
                [(c,) for c in codes],
            )

    for c in codes:
        img = qrcode.make(c)
        img.save(os.path.join(out_dir, f"{c}.png"))

    print(f"Generated {len(codes)} '{code_type}' QR codes in '{out_dir}/' and inserted into DB (status=inactive).")
    if code_type == "voucher":
        print(f"Each voucher starts with Rs. {wallet} balance, deducted as it's spent.")
    print("These are ADDED to whatever codes already exist in the database — nothing already there is touched.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--out", type=str, default="qr_codes")
    parser.add_argument("--prefix", type=str, default=None, help="Defaults to ICF for tickets, VCH for vouchers")
    parser.add_argument("--type", type=str, default="ticket", choices=["ticket", "voucher"])
    parser.add_argument("--wallet", type=float, default=500.0, help="Starting balance for vouchers")
    args = parser.parse_args()

    prefix = args.prefix or ("VCH" if args.type == "voucher" else "ICF")
    generate(args.count, args.out, prefix, args.type, args.wallet)
