import mimetypes
import os
import re
import time
import urllib.parse
from pathlib import Path
import requests
from dotenv import load_dotenv
from zernio import Zernio

load_dotenv()

# Cache recent R2 uploads so multi-platform publishing (Instagram + TikTok) uploads a large file only once.
# Key: (abs_path, file_size, mtime_ns) -> (public_url, uploaded_at_epoch)
_UPLOAD_CACHE = {}
_CACHE_TTL_SECONDS = 2400  # 40 minutes (presigned media URLs live 60 minutes)


def get_zernio_client() -> Zernio:
    api_key = os.getenv("ZERNIO_API_KEY")
    if not api_key:
        raise Exception("ZERNIO_API_KEY is missing in .env")
    return Zernio(api_key=api_key)


def upload_local_media(client: Zernio, local_path: str) -> str:
    """
    Uploads any local video/image file (including >4MB large videos up to GBs) directly to Zernio's
    Cloudflare R2 CDN using Zernio's presigned PUT endpoint (/v1/media/presign).
    No Vercel Blob token required and no 4MB limit.
    """
    abs_path = os.path.abspath(local_path)
    stat = os.stat(abs_path)
    cache_key = (abs_path, stat.st_size, stat.st_mtime_ns)

    cached = _UPLOAD_CACHE.get(cache_key)
    if cached and (time.time() - cached[1]) < _CACHE_TTL_SECONDS:
        print(f"[ZERNIO] Reusing cached Zernio CDN URL for '{local_path}': {cached[0]}")
        return cached[0]

    mime_type, _ = mimetypes.guess_type(abs_path)
    if not mime_type or not mime_type.startswith(("video/", "image/")):
        mime_type = "video/mp4"

    safe_name = re.sub(r"[^a-zA-Z0-9_.-]", "_", os.path.basename(abs_path)) or "video.mp4"
    file_size = stat.st_size

    # 1. Primary path: Zernio Presigned R2 PUT upload (supports >4MB large files natively)
    print(f"[ZERNIO] Requesting presigned R2 upload URL for '{safe_name}' ({file_size:,} bytes)...")
    presign = client.media.get_media_presigned_url(
        filename=safe_name,
        content_type=mime_type,
        size=file_size,
    )
    upload_url = presign.get("uploadUrl")
    public_url = presign.get("publicUrl")

    if upload_url and public_url:
        with open(abs_path, "rb") as f:
            put_resp = requests.put(
                upload_url,
                data=f,
                headers={"Content-Type": mime_type},
                timeout=300,
            )
        put_resp.raise_for_status()
        _UPLOAD_CACHE[cache_key] = (str(public_url), time.time())
        print(f"[ZERNIO] Large file uploaded to Zernio R2 CDN: {public_url}")
        return str(public_url)

    # 2. Fallback for small files (< 4MB) if presign ever omits URLs
    if file_size <= 4 * 1024 * 1024:
        upload_resp = client.media.upload(file_path=abs_path)
        if upload_resp.files:
            url = str(upload_resp.files[0].url)
            _UPLOAD_CACHE[cache_key] = (url, time.time())
            return url

    raise Exception("Failed to obtain upload URL from Zernio CDN.")


def publish_video(video_source: str, caption: str, platform: str):
    """
    Publishes a video to Instagram, TikTok, or YouTube using Zernio.
    - Resolves local output/upload files and uploads them via presigned R2 URL (no 4MB limit).
    - Automatically discovers connected account IDs from Zernio.
    """
    client = get_zernio_client()
    platform_clean = platform.lower()

    # 1. Discover connected account ID for the platform
    account_id = None
    accounts_res = client.accounts.list()
    for account in accounts_res.accounts:
        p_val = getattr(account.platform, "value", str(account.platform)).lower()
        if p_val == platform_clean or str(account.platform).endswith(platform_clean.upper()):
            account_id = account.field_id
            break

    if not account_id:
        raise Exception(f"No connected account found in Zernio for platform: {platform}")

    # 2. Resolve media URL: Upload local video directly to Zernio R2 CDN if available
    media_url = video_source
    local_path = None

    if os.path.exists(video_source):
        local_path = video_source
    elif "/output/" in video_source:
        raw_filename = urllib.parse.unquote(video_source.split("/output/")[-1].split("?")[0])
        candidate = os.path.join("output", raw_filename)
        if os.path.exists(candidate):
            local_path = candidate

    if local_path and os.path.exists(local_path):
        try:
            media_url = upload_local_media(client, local_path)
        except Exception as up_err:
            if video_source.startswith(("http://", "https://")) and "localhost" not in video_source and "127.0.0.1" not in video_source:
                print(f"[ZERNIO] R2 upload warning ({up_err}); falling back to public URL: {video_source}")
                media_url = video_source
            else:
                raise

    # 3. Create and publish the post immediately
    print(f"[ZERNIO] Publishing post to {platform_clean} (account: {account_id})...")
    result = client.posts.create_post(
        content=caption,
        media_items=[{"type": "video", "url": media_url}],
        platforms=[
            {"platform": platform_clean, "accountId": account_id}
        ],
        publish_now=True
    )

    return result
