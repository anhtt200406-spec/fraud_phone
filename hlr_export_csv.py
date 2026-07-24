#!/usr/bin/env python3
"""
Xuat trang thai/ket qua MNP hien tai trong Postgres ra file CSV.

Cach dung:
    python3 hlr_export_csv.py --output report.csv
    python3 hlr_export_csv.py --output pending.csv --status pending
"""

import argparse
import csv
import sys

import hlr_db

OUTPUT_COLUMNS = [
    "msisdn", "status", "is_ported", "original_network_name", "ported_network_name",
    "mccmnc", "original_country_name", "ported_country_name",
    "error_description", "completed_at",
]


def main():
    parser = argparse.ArgumentParser(description="Xuat CSV trang thai/ket qua MNP tu Postgres")
    parser.add_argument("--output", default="hlr_mnp_report.csv", help="File CSV dau ra")
    parser.add_argument("--status", default="all",
                        choices=["all", "pending", "done", "failed", "rejected"],
                        help="Loc theo trang thai (mac dinh: all)")
    args = parser.parse_args()

    conn = hlr_db.get_connection()
    hlr_db.init_schema(conn)
    rows = hlr_db.export_rows(conn, status_filter=args.status)

    with open(args.output, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=OUTPUT_COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow({col: row.get(col) for col in OUTPUT_COLUMNS})

    counts = {}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    print(f"Da ghi {len(rows)} dong vao {args.output}", file=sys.stderr)
    for status, count in sorted(counts.items()):
        print(f"  {status}: {count}", file=sys.stderr)


if __name__ == "__main__":
    main()
