import hashlib
import hmac
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
import httpx
from app.core.config import settings

logger = logging.getLogger(__name__)


def _s3_sign_v4(
    method: str,
    url_host: str,
    canonical_uri: str,
    payload: bytes,
    region: str,
    access_key: str,
    secret_key: str,
    content_type: str = "image/jpeg",
) -> dict:
    now = datetime.now(timezone.utc)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = now.strftime("%Y%m%d")
    payload_hash = hashlib.sha256(payload).hexdigest()

    canonical_headers = (
        f"content-type:{content_type}\n"
        f"host:{url_host}\n"
        f"x-amz-content-sha256:{payload_hash}\n"
        f"x-amz-date:{amz_date}\n"
    )
    signed_headers = "content-type;host;x-amz-content-sha256;x-amz-date"
    canonical_request = "\n".join([
        method,
        canonical_uri,
        "",
        canonical_headers,
        signed_headers,
        payload_hash,
    ])
    credential_scope = f"{date_stamp}/{region}/s3/aws4_request"
    string_to_sign = "\n".join([
        "AWS4-HMAC-SHA256",
        amz_date,
        credential_scope,
        hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
    ])

    def _sign(key: bytes, msg: str) -> bytes:
        return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()

    k_date = _sign(f"AWS4{secret_key}".encode("utf-8"), date_stamp)
    k_region = _sign(k_date, region)
    k_service = _sign(k_region, "s3")
    k_signing = _sign(k_service, "aws4_request")
    signature = hmac.new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

    auth_header = (
        f"AWS4-HMAC-SHA256 Credential={access_key}/{credential_scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    return {
        "Authorization": auth_header,
        "Content-Type": content_type,
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": amz_date,
    }


def upload_evidence_object(relative_key: str, file_bytes: bytes, content_type: str = "image/jpeg") -> Optional[str]:
    """
    Persist evidence image bytes to configured cloud object storage (Supabase Storage or S3 / R2).
    Returns a durable URL if cloud storage succeeded, or None for local filesystem mode.
    """
    backend = (settings.STORAGE_BACKEND or "local").lower().strip()
    if backend == "local":
        return None

    if backend == "supabase" and settings.SUPABASE_URL and settings.SUPABASE_SERVICE_KEY:
        base_url = settings.SUPABASE_URL.rstrip("/")
        bucket = settings.SUPABASE_BUCKET or "civicpulse-evidence"
        upload_url = f"{base_url}/storage/v1/object/{bucket}/{relative_key}"
        try:
            resp = httpx.post(
                upload_url,
                headers={
                    "Authorization": f"Bearer {settings.SUPABASE_SERVICE_KEY}",
                    "apikey": settings.SUPABASE_SERVICE_KEY,
                    "Content-Type": content_type,
                    "x-upsert": "true",
                },
                content=file_bytes,
                timeout=15.0,
            )
            if resp.status_code in (200, 201):
                return f"{base_url}/storage/v1/object/public/{bucket}/{relative_key}"
            logger.warning("Supabase Storage upload returned %s: %s", resp.status_code, resp.text[:180])
        except Exception as exc:
            logger.warning("Supabase Storage upload error: %s", exc)
        return None

    if backend == "s3" and settings.S3_ENDPOINT_URL and settings.S3_BUCKET and settings.S3_ACCESS_KEY_ID and settings.S3_SECRET_ACCESS_KEY:
        from urllib.parse import urlparse

        endpoint = settings.S3_ENDPOINT_URL.rstrip("/")
        parsed = urlparse(endpoint)
        host = parsed.netloc
        bucket = settings.S3_BUCKET
        canonical_uri = f"/{bucket}/{relative_key}"
        url = f"{endpoint}{canonical_uri}"
        headers = _s3_sign_v4(
            method="PUT",
            url_host=host,
            canonical_uri=canonical_uri,
            payload=file_bytes,
            region=settings.S3_REGION or "auto",
            access_key=settings.S3_ACCESS_KEY_ID,
            secret_key=settings.S3_SECRET_ACCESS_KEY,
            content_type=content_type,
        )
        try:
            resp = httpx.put(url, headers=headers, content=file_bytes, timeout=15.0)
            if resp.status_code in (200, 201, 204):
                if settings.S3_PUBLIC_BASE_URL:
                    return f"{settings.S3_PUBLIC_BASE_URL.rstrip('/')}/{relative_key}"
                return url
            logger.warning("S3/R2 upload returned %s: %s", resp.status_code, resp.text[:180])
        except Exception as exc:
            logger.warning("S3/R2 upload error: %s", exc)
        return None

    return None


def download_cloud_object(path_or_url: str) -> Optional[bytes]:
    """Read raw bytes from either local file path or HTTPS cloud object URL."""
    if not path_or_url:
        return None
    if path_or_url.startswith("http://") or path_or_url.startswith("https://"):
        try:
            headers = {}
            if settings.SUPABASE_SERVICE_KEY and settings.SUPABASE_URL and path_or_url.startswith(settings.SUPABASE_URL):
                headers["Authorization"] = f"Bearer {settings.SUPABASE_SERVICE_KEY}"
                headers["apikey"] = settings.SUPABASE_SERVICE_KEY
            resp = httpx.get(path_or_url, headers=headers, timeout=12.0)
            if resp.status_code == 200:
                return resp.content
        except Exception as exc:
            logger.warning("Cloud evidence fetch failed: %s", exc)
        return None
    p = Path(path_or_url)
    if p.exists():
        return p.read_bytes()
    return None
