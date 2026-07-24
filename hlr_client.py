"""
Client goi API hlr-lookups.com (MNP Lookup) - endpoint dong bo /mnp-lookup, ket qua tra ve
thang trong response, khong can webhook.

Xac thuc Digest-Auth: signature = hex(HMAC_SHA256(secret, path + timestamp + method + body))
- path: duong dan tuong doi, KHONG gom "/api/v2" (vd "/mnp-lookup")
- body: chinh xac chuoi JSON se gui di (khong duoc ky roi serialize lai khac di)
Da doi chieu truc tiep voi source code PHP SDK chinh chu (vmgltd/hlr-lookup-api-php-sdk).
"""

import hashlib
import hmac
import json
import time
from urllib import request, error

API_HOST = "www.hlr-lookups.com"
API_BASE_PATH = "/api/v2"


class HlrApiError(Exception):
    pass


def _sign(api_secret: str, path: str, timestamp: str, method: str, body: str) -> str:
    message = f"{path}{timestamp}{method}{body}".encode("utf-8")
    return hmac.new(api_secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def post(api_key: str, api_secret: str, endpoint_path: str, payload: dict, timeout: int = 30) -> dict:
    """Goi POST toi https://www.hlr-lookups.com/api/v2{endpoint_path} co ky Digest-Auth."""
    body_str = json.dumps(payload, separators=(",", ":"))
    body_bytes = body_str.encode("utf-8")
    timestamp = str(int(time.time()))
    signature = _sign(api_secret, endpoint_path, timestamp, "POST", body_str)

    req = request.Request(
        f"https://{API_HOST}{API_BASE_PATH}{endpoint_path}",
        method="POST",
        data=body_bytes,
        headers={
            "Content-Type": "application/json",
            "X-Digest-Key": api_key,
            "X-Digest-Signature": signature,
            "X-Digest-Timestamp": timestamp,
        },
    )
    try:
        with request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise HlrApiError(f"HTTP {exc.code} tu hlr-lookups.com: {detail}") from exc
    except error.URLError as exc:
        raise HlrApiError(f"Loi ket noi toi hlr-lookups.com: {exc}") from exc


def lookup_single(api_key: str, api_secret: str, msisdn: str, timeout: int = 30) -> dict:
    """Goi POST /mnp-lookup (dong bo, 1 so/request) - ket qua tra ve thang trong response, khong can webhook."""
    return post(api_key, api_secret, "/mnp-lookup", {"msisdn": msisdn}, timeout=timeout)
