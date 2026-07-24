#!/usr/bin/env python3
"""
Nap so dien thoai moi tu file CSV vao Postgres (bang numbers, status='pending').
So da co san (bat ke trang thai hien tai) se khong bi ghi de/trung lap.

Cach dung:
    python3 hlr_import_csv.py numbers.csv --column phone
"""

import argparse
import csv
import sys
from pathlib import Path

import hlr_db


def detect_column(fieldnames: list, column_arg: str) -> str:
    if column_arg:
        if column_arg not in fieldnames:
            print(f"Khong tim thay cot '{column_arg}'. Cac cot co trong file: {fieldnames}", file=sys.stderr)
            sys.exit(1)
        return column_arg
    if len(fieldnames) == 1:
        return fieldnames[0]
    print(f"File co nhieu cot {fieldnames}, can chi ro --column ten-cot-so-dien-thoai", file=sys.stderr)
    sys.exit(1)


def normalize_msisdn(raw: str, country_prefix: str = "+84") -> str:
    s = "".join(ch for ch in raw.strip() if ch.isdigit() or ch == "+")
    if s.startswith("+"):
        return s
    if s.startswith("00"):
        return "+" + s[2:]
    if s.startswith("0"):
        return country_prefix + s[1:]
    return "+" + s


def main():
    parser = argparse.ArgumentParser(description="Nap so dien thoai moi tu CSV vao Postgres")
    parser.add_argument("input_csv", help="File CSV chua cot so dien thoai")
    parser.add_argument("--column", help="Ten cot chua so dien thoai (bo qua neu file chi co 1 cot)")
    parser.add_argument("--country-prefix", default="+84",
                        help="Ma quoc gia dung khi chuan hoa so dang local 0xxx (mac dinh +84)")
    args = parser.parse_args()

    input_path = Path(args.input_csv)
    if not input_path.exists():
        print(f"Khong tim thay file {input_path}", file=sys.stderr)
        sys.exit(1)

    with input_path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames or []
        column = detect_column(fieldnames, args.column)
        rows = list(reader)

    conn = hlr_db.get_connection()
    hlr_db.init_schema(conn)

    total = len(rows)
    added = 0
    for row in rows:
        raw = row.get(column, "")
        if not raw or not raw.strip():
            continue
        msisdn = normalize_msisdn(raw, args.country_prefix)
        if hlr_db.insert_pending(conn, msisdn, source_file=input_path.name):
            added += 1

    print(f"{total} so trong CSV, {added} so moi them (status=pending), {total - added} trung lap bo qua.")


if __name__ == "__main__":
    main()
