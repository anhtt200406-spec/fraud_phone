# fraud_phone

Kiểm tra số điện thoại (chủ yếu số Việt Nam) để phục vụ phát hiện gian lận (fraud detection):

- **Mạng gốc** (nhà mạng cấp số ban đầu)
- **Mạng đích** (nhà mạng hiện tại, nếu số đã chuyển mạng)
- **Đã chuyển mạng giữ số (MNP) hay chưa**

Dữ liệu lấy từ [hlr-lookups.com](https://www.hlr-lookups.com) (sản phẩm MNP Lookup — trả về dữ liệu chuyển mạng thật từ database portability, không phải suy đoán tĩnh theo đầu số).

## Kiến trúc

Một tiến trình duy nhất, đồng bộ:

```
hlr_scheduler.py (process_pending)
  → lấy các số status='pending' từ Postgres
  → gọi POST /mnp-lookup (hlr_client.py) từng số, 1 số/request
  → ghi kết quả thẳng vào Postgres (hlr_db.apply_sync_result)
  → nghỉ --delay-seconds giữa các lần gọi (mặc định 0.2s)
```

Không dùng webhook, không cần domain/HTTPS/ngrok — phù hợp chạy trên máy local không có IP public. Đánh đổi: chậm hơn ở khối lượng lớn (N request tuần tự thay vì 1 request cho ≤1000 số như API batch của nhà cung cấp).

`--once` là 1 đơn vị công việc độc lập, không phụ thuộc vòng lặp `while True` bên ngoài — thiết kế để sau này 1 cơ chế lập lịch khác (Airflow, cron...) có thể gọi lại mà không cần sửa logic bên trong. **Hiện chưa tích hợp Airflow.**

## Cấu trúc file

| File | Vai trò |
|---|---|
| `hlr_client.py` | Ký request Digest-Auth và gọi `POST /mnp-lookup` tới hlr-lookups.com |
| `hlr_db.py` | Toàn bộ truy cập Postgres (schema, insert, update, export) |
| `hlr_scheduler.py` | Vòng lặp chính: lấy số pending → gọi API → ghi DB |
| `hlr_import_csv.py` | Nạp số điện thoại từ CSV vào Postgres (status=pending) |
| `hlr_export_csv.py` | Xuất kết quả hiện tại từ Postgres ra CSV |
| `dotenv_util.py` | Đọc file `.env` dùng chung cho các script chạy ngoài Docker |

## Cài đặt

1. Copy `.env.example` thành `.env` (đã gitignore) rồi điền giá trị thật:

```bash
cp .env.example .env
```

`HLR_API_KEY`/`HLR_API_SECRET` lấy sau khi đăng ký tại hlr-lookups.com (100 lookup free ban đầu).

2. Build và chạy stack (Postgres + scheduler):

```bash
docker compose up -d --build
```

## Sử dụng

```bash
# Nap so tu CSV vao Postgres (status=pending)
docker compose run --rm -v "$PWD/numbers.csv:/app/numbers.csv:ro" hlr-scheduler \
  python3 hlr_import_csv.py numbers.csv --column phone

# Kich hoat 1 lan tra cuu ngay, khong can cho het interval cua vong lap
docker compose run --rm hlr-scheduler python3 hlr_scheduler.py --once

# Xuat ket qua ra CSV
docker compose run --rm -v "$PWD:/app/out" hlr-scheduler \
  python3 hlr_export_csv.py --output out/report.csv

# Xem du lieu truc tiep trong Postgres
docker exec fraud_phone-postgres-1 psql -U fraud_phone -d fraud_phone -c "SELECT msisdn, status FROM numbers;"

# Compile-check khong can Docker
python3 -m py_compile *.py
```

Số ở `numbers.csv` dạng `0xxxxxxxxx` được coi là số Việt Nam và tự thêm `+84` (đổi bằng `--country-prefix`). Số đã có trong bảng sẽ không bị ghi đè, bất kể trạng thái hiện tại.

## Trạng thái xử lý

Mỗi số trong bảng `numbers` có 1 trong các `status`:

- `pending` — chưa tra cứu
- `done` — tra cứu thành công (`query_status = OK`)
- `failed` — API trả lỗi nghiệp vụ (vd sai định dạng số)
- `rejected` — lỗi HTTP khi gọi API (không tự động retry, để tránh tốn quota cho số lỗi vĩnh viễn)

Muốn thử lại các số `rejected` sau khi đã sửa dữ liệu nguồn:

```bash
docker compose run --rm hlr-scheduler python3 -c \
  "import hlr_db; conn = hlr_db.get_connection(); print(hlr_db.requeue_rejected(conn), 'so da requeue')"
```

## Lưu ý quan trọng

- **Digest-Auth yêu cầu giờ hệ thống đúng** — hlr-lookups.com từ chối request nếu timestamp lệch quá ~30s (vấn đề NTP của host, không sửa được bằng code).
- **Mỗi lần gọi `--once` hoặc để vòng lặp chạy đều tốn quota thật** (100 lookup free, sau đó tính phí) cho mỗi số đang `pending`.
- Chưa có test suite. Kiểm chứng bằng cách monkeypatch `hlr_client.post`/`hlr_db.*` khi phát triển, và chạy thật qua `docker compose up` để xác nhận Digest-Auth đúng định dạng.
- Sau khi sửa code, luôn `docker compose build` (hoặc `up -d --build`) lại trước khi chạy — image không tự cập nhật theo file trên đĩa.
