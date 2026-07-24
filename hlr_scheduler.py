#!/usr/bin/env python3
"""
Vong lap dinh ky: lay so 'pending', goi POST /mnp-lookup (dong bo) tung so, ghi ket qua
thang vao Postgres ngay trong cung 1 luot - khong can webhook.

--once la 1 don vi cong viec doc lap, khong phu thuoc vong lap while True ben duoi - day la
diem se duoc goi lai boi 1 co che lap lich khac (Airflow PythonOperator/BashOperator, cron...)
o giai doan sau ma khong can sua logic ben trong.

Cach dung (chay 1 lan):
    python3 hlr_scheduler.py --once
Cach dung (vong lap, dung trong Docker):
    python3 hlr_scheduler.py --interval-minutes 30
"""

import argparse
import os
import sys
import time

import hlr_client
import hlr_db
from dotenv_util import load_dotenv

DEFAULT_DELAY_SECONDS = 0.2  # nghi giua cac lan goi API de giam rui ro rate-limit


def process_pending(conn, api_key: str, api_secret: str, limit: int = None,
                     delay_seconds: float = DEFAULT_DELAY_SECONDS) -> None:
    pending = hlr_db.get_pending(conn, limit=limit)
    if not pending:
        print("Khong co so nao dang 'pending'.")
        return

    print(f"Tim thay {len(pending)} so 'pending', tra cuu dong bo tung so.")
    done_count = 0
    failed_count = 0
    total_cost = 0
    for i, msisdn in enumerate(pending):
        try:
            result = hlr_client.lookup_single(api_key, api_secret, msisdn)
        except hlr_client.HlrApiError as exc:
            if "HTTP 401" in str(exc) or "HTTP 403" in str(exc):
                print("Loi xac thuc - dung ca luot nay, kiem tra HLR_API_KEY/HLR_API_SECRET va gio he thong.",
                      file=sys.stderr)
                return
            print(f"[LOI] {msisdn}: {exc}", file=sys.stderr)
            hlr_db.mark_rejected(conn, msisdn, str(exc))
            failed_count += 1
        else:
            hlr_db.apply_sync_result(conn, msisdn, result)
            if result.get("query_status") == "OK":
                done_count += 1
            else:
                failed_count += 1
            cost = result.get("cost")
            if cost:
                total_cost += float(cost)

        if i < len(pending) - 1 and delay_seconds > 0:
            time.sleep(delay_seconds)

    hlr_db.log_run(conn, done_count, failed_count, len(pending), total_cost or None)
    print(f"Xong: done={done_count}, failed={failed_count}, cost~={total_cost}")


def main():
    parser = argparse.ArgumentParser(description="Tra cuu so 'pending' tren hlr-lookups.com theo lich")
    parser.add_argument("--once", action="store_true", help="Chay 1 lan roi thoat (khong lap)")
    parser.add_argument("--interval-minutes", type=float, default=None,
                        help="So phut giua cac lan chay (mac dinh doc HLR_SCHEDULER_INTERVAL_MINUTES trong .env, hoac 30)")
    parser.add_argument("--limit", type=int, default=None,
                        help="Gioi han so luong 'pending' xu ly moi lan chay (mac dinh khong gioi han)")
    parser.add_argument("--delay-seconds", type=float, default=DEFAULT_DELAY_SECONDS,
                        help=f"So giay nghi giua cac lan goi API (mac dinh {DEFAULT_DELAY_SECONDS})")
    args = parser.parse_args()

    load_dotenv()
    api_key = os.environ.get("HLR_API_KEY")
    api_secret = os.environ.get("HLR_API_SECRET")
    if not api_key or not api_secret:
        print("Thieu HLR_API_KEY/HLR_API_SECRET. Dien vao file .env.", file=sys.stderr)
        sys.exit(1)

    interval_minutes = args.interval_minutes
    if interval_minutes is None:
        interval_minutes = float(os.environ.get("HLR_SCHEDULER_INTERVAL_MINUTES", "30"))

    conn = hlr_db.get_connection()
    hlr_db.init_schema(conn)

    if args.once:
        process_pending(conn, api_key, api_secret, args.limit, args.delay_seconds)
        return

    print(f"Scheduler chay lien tuc, moi {interval_minutes} phut.")
    while True:
        try:
            process_pending(conn, api_key, api_secret, args.limit, args.delay_seconds)
        except Exception as exc:  # khong de 1 loi bat ngo lam chet ca vong lap
            print(f"[LOI KHONG MONG DOI] {exc}", file=sys.stderr)
        time.sleep(interval_minutes * 60)


if __name__ == "__main__":
    main()
