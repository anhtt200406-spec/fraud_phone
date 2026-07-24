# CLAUDE.md

File này cung cấp hướng dẫn cho Claude Code (claude.ai/code) khi làm việc với code trong repo này.

## Mục đích dự án

Với một số điện thoại (chủ yếu số Việt Nam), xác định **mạng gốc** (nhà mạng cấp số ban đầu), **mạng đích** (nhà mạng hiện tại nếu đã chuyển mạng), và **đã chuyển mạng giữ số hay chưa** — phục vụ mục đích phát hiện gian lận (fraud detection). Hai nhà cung cấp khác đã được thử và loại bỏ: Numverify chỉ trả về carrier tĩnh theo đầu số (không có dữ liệu chuyển mạng thật), còn tích hợp với numberportabilitylookup.com cũng bị bỏ sau khi chốt dùng nhà cung cấp hiện tại. **hlr-lookups.com** là nhà cung cấp thực sự đang dùng, vì sản phẩm MNP Lookup của họ trả về đúng `is_ported`/`original_network_name`/`ported_network_name` từ database chuyển mạng thật.

## Các lệnh thường dùng

```bash
# Build va chay toan bo stack (Postgres + scheduler)
docker compose up -d --build

# Nap so dien thoai tu file CSV vao Postgres (status=pending)
docker compose run --rm hlr-scheduler python3 hlr_import_csv.py numbers.csv --column phone

# Kich hoat 1 lan gui ngay, khong can cho het interval cua vong lap
docker compose run --rm hlr-scheduler python3 hlr_scheduler.py --once

# Xuat ket qua hien tai (mang_goc/mang_dich/ported/status) ra CSV
docker compose run --rm -v "$PWD:/app/out" hlr-scheduler python3 hlr_export_csv.py --output out/report.csv

# Xem truc tiep du lieu trong Postgres
docker exec fraud_phone-postgres-1 psql -U fraud_phone -d fraud_phone -c "SELECT msisdn, status FROM numbers;"

# Compile-check khong can Docker (chi kiem tra cu phap, khong can resolve import)
python3 -m py_compile *.py
```

Chưa có test suite. Việc kiểm chứng lúc phát triển được làm bằng cách giả lập (monkeypatch) `hlr_client.post`/`hlr_db.*` để test luồng xử lý mà không tốn quota API, và bằng cách chạy thật toàn bộ stack qua `docker compose up` với credential giả để xác nhận request Digest-Auth gửi đến hlr-lookups.com đúng định dạng (server trả về lỗi xác thực thật `"Digest auth failed"` thay vì lỗi request sai định dạng — chứng tỏ phần ký request đã đúng).

## Kiến trúc

**Một tiến trình duy nhất, đồng bộ, ghi thẳng kết quả vào Postgres trong cùng 1 lượt gọi** — không còn webhook. Trước đây dự án dùng API batch bất đồng bộ (`/mnp-lookups`, ≤1000 số/request, kết quả về sau qua webhook, có thể vài phút đến ~17 tiếng) — kiến trúc đó cần 1 webhook server luôn online với URL HTTPS public (domain/ngrok), gánh nặng vận hành không cần thiết ở quy mô hiện tại. Đã chuyển sang endpoint đồng bộ `/mnp-lookup` (1 số/request, kết quả trả thẳng trong response) — không cần webhook, không cần domain/HTTPS/ngrok gì cả. Đánh đổi: chậm hơn với khối lượng lớn (N request tuần tự thay vì 1 request cho 1000 số) — chấp nhận được ở quy mô hiện tại, nếu sau này cần xử lý khối lượng lớn định kỳ thì đây là điểm cần cân nhắc chuyển lại hướng batch.

- **`hlr_client.py`** — nơi duy nhất biết về wire format của hlr-lookups.com: ký request theo Digest-Auth (`post()`), và `lookup_single()` gọi `POST /mnp-lookup` dựa trên `post()`. Cách ký được dò ngược lại từ source code PHP SDK chính chủ của họ (họ không có SDK Python thật — repo `marcinxvmg/hlr-lookup-api-python-sdk` chỉ là 1 stub rỗng). Chi tiết quan trọng đã verify từ source đó: path dùng để tính HMAC (`path + timestamp + method + body`) là path tương đối so với `/api/v2` (vd `/mnp-lookup`), không phải full URL.
- **`hlr_db.py`** — toàn bộ truy cập Postgres (psycopg2). `apply_sync_result()` ghi kết quả `/mnp-lookup` thẳng vào dòng theo `msisdn` (không còn cần `lookup_id` để correlate vì không có webhook). `submissions_log` ghi lại tổng kết mỗi lần `process_pending()` chạy xong (`done_count`/`failed_count`/`total_count`/`cost`) — hữu ích để quan sát các lần chạy, kể cả khi sau này bọc lại bằng Airflow.
- **`hlr_scheduler.py`** — `process_pending()` là đơn vị công việc chính: lấy số `status='pending'` (giới hạn qua `--limit` nếu cần), lặp gọi `hlr_client.lookup_single()` từng số, ghi kết quả ngay qua `apply_sync_result()`, nghỉ `--delay-seconds` (mặc định 0.2s) giữa các lần gọi để giảm rủi ro rate-limit. 1 số lỗi (bắt `HlrApiError`) không làm hỏng cả lượt — được đánh dấu `rejected` và tiếp tục số kế tiếp; riêng lỗi 401/403 dừng cả lượt ngay (nhiều khả năng do sai credential/giờ hệ thống, retry tiếp cũng vô ích). **`--once` là đơn vị công việc độc lập, không phụ thuộc vòng lặp `while True` bên ngoài** — đây là điểm sẽ được 1 cơ chế lập lịch khác gọi lại (Airflow PythonOperator/BashOperator, cron...) ở giai đoạn sau mà không cần sửa logic bên trong. Vòng lặp `while True: ...; time.sleep(interval)` hiện tại chỉ là cách chạy mặc định trong Docker, không phải ràng buộc thiết kế.
- **`hlr_import_csv.py`** / **`hlr_export_csv.py`** — 2 entry point duy nhất được thiết kế để chạy tay từ bên ngoài các container luôn bật (vd từ máy dev có mạng tới cùng Postgres). Import chuẩn hoá số về E.164 (số dạng `0xxx` trần được coi là số Việt Nam và thêm `+84` qua `--country-prefix`), và không ghi đè số đã có trong bảng bất kể trạng thái hiện tại của nó.
- **`dotenv_util.py`** — hàm đọc `.env` dùng chung, đơn giản (`KEY=VALUE` → `os.environ.setdefault`). Dùng cho script chạy ngoài Docker; bên trong container, `env_file: .env` của `docker-compose.yml` đã tự inject thẳng các biến này, và `setdefault` đảm bảo 2 cơ chế không xung đột nhau.

## Lưu ý quan trọng

- **Credential và thông tin kết nối nằm trong `.env`, file này đã gitignore.** `HLR_API_KEY`/`HLR_API_SECRET` lấy được sau khi đăng ký tại hlr-lookups.com (được tặng 100 lookup free). `POSTGRES_PASSWORD` hiện đang là giá trị placeholder cho dev local — cần đổi trước khi deploy thật/dùng chung.
- **Digest-Auth yêu cầu giờ hệ thống của container phải đúng** — hlr-lookups.com từ chối request nếu timestamp lệch quá ~30s. Đây là vấn đề NTP của host, không sửa được bằng code.
- **`Dockerfile` có set `PYTHONUNBUFFERED=1`** — nếu thiếu, stdout của `hlr_scheduler.py` sẽ bị buffer trong container và `docker logs` không hiện gì cho tới khi buffer đầy hoặc process thoát. Đây là bug thật đã gặp lúc test ban đầu, không phải đoán trước.
- **Số bị `rejected` là trạng thái cuối, không tự động thử lại** — lỗi từ `/mnp-lookup` (sai định dạng, ...) không bao giờ tự retry, để tránh tốn quota (100 lookup free hoặc quota trả phí) cho số sai định dạng vĩnh viễn. Cần sửa dữ liệu nguồn/chuẩn hoá rồi gọi `hlr_db.requeue_rejected()` tay nếu cần (chưa có CLI wrap sẵn hàm này).
- **Đã bỏ kiến trúc webhook** (`hlr_webhook_server.py`, bảng `orphan_webhook_results`, cột `lookup_id`) — chuyển sang gọi đồng bộ `/mnp-lookup` từng số, ghi thẳng DB, không cần domain/HTTPS/ngrok nữa. Lý do: đơn giản hoá vận hành cho quy mô dev/local hiện tại, đánh đổi lấy tốc độ xử lý khi khối lượng lớn — xem thêm đầu mục "Kiến trúc".
- Một phiên bản trước của dự án này từng tích hợp Numverify và numberportabilitylookup.com (`numverify_check.py`, `mnp_lookup.py`, `mnp_batch_csv.py`); các file đó đã bị xoá sau khi chốt dùng hlr-lookups.com — không tạo lại hướng tích hợp đó.
