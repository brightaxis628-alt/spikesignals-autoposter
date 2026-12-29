import mimetypes
import os
import re
import time
import urllib.parse
import requests
from dotenv import load_dotenv
from zernio import Zernio

load_dotenv()

# Cache recent R2 uploads per Zernio workspace key so multi-platform publishing uploads large files only once per key.
# Key: (api_key_tag, abs_path, file_size, mtime_ns) -> (public_url, uploaded_at_epoch)
_UPLOAD_CACHE = {}
_CACHE_TTL_SECONDS = 2400  # 40 minutes (presigned media URLs live 60 minutes)
THREADS_MAX_CHARS = 495


def get_all_zernio_clients() -> list[tuple[str, Zernio]]:
    """
    Returns all configured (key_tag, Zernio) clients across ZERNIO_API_KEY, ZERNIO_API_KEY_2, ZERNIO_API_KEY_3.
    Allows connecting 2 free accounts on Workspace 1 (IG + TikTok) and 2 free accounts on Workspace 2 (Facebook + Threads).
    """
    raw_keys = []
    for env_name in ("ZERNIO_API_KEY", "ZERNIO_API_KEY_2", "ZERNIO_API_KEY_3"):
        val = os.getenv(env_name, "")
        if val and val.strip():
            for part in val.split(","):
                k = part.strip()
                if k and k not in raw_keys:
                    raw_keys.append(k)

    if not raw_keys:
        raise Exception("ZERNIO_API_KEY is missing in environment variables.")

    return [(k[:12], Zernio(api_key=k)) for k in raw_keys]


def get_zernio_client() -> Zernio:
    """Returns primary Zernio client for backward compatibility."""
    return get_all_zernio_clients()[0][1]


def list_all_connected_accounts() -> list[dict]:
    """
    Lists all connected social accounts across all configured Zernio API keys.
    Returns list of dicts: {platform, account_id, username, display_name, key_tag, client}.
    """
    discovered = []
    for key_tag, client in get_all_zernio_clients():
        try:
            accounts_res = client.accounts.list()
            for acc in accounts_res.accounts:
                p_val = getattr(acc.platform, "value", str(acc.platform)).lower()
                # Normalize enum strings like 'Platform.FACEBOOK' -> 'facebook'
                if "." in p_val:
                    p_val = p_val.split(".")[-1].lower()
                discovered.append({
                    "platform": p_val,
                    "account_id": acc.field_id,
                    "username": getattr(acc, "username", None),
                    "display_name": getattr(acc, "display_name", None) or getattr(acc, "displayName", None),
                    "key_tag": key_tag,
                    "client": client,
                })
        except Exception as e:
            print(f"[ZERNIO:{key_tag}] Warning listing accounts: {e}")
    return discovered


def _fit_threads_caption(text: str) -> str:
    """Ensures Threads post text stays within Meta's 500-character limit without cutting mid-word."""
    clean = (text or "").strip()
    if len(clean) <= THREADS_MAX_CHARS:
        return clean
    clipped = clean[:THREADS_MAX_CHARS - 3].rsplit(" ", 1)[0].rstrip()
    return f"{clipped}..."


def upload_local_media(client: Zernio, local_path: str, key_tag: str = "primary") -> str:
    """
    Uploads any local video/image file (including >4MB large videos up to GBs) directly to Zernio's
    Cloudflare R2 CDN using Zernio's presigned PUT endpoint (/v1/media/presign).
    No Vercel Blob token required and no 4MB limit.
    """
    abs_path = os.path.abspath(local_path)
    stat = os.stat(abs_path)
    cache_key = (key_tag, abs_path, stat.st_size, stat.st_mtime_ns)

    cached = _UPLOAD_CACHE.get(cache_key)
    if cached and (time.time() - cached[1]) < _CACHE_TTL_SECONDS:
        print(f"[ZERNIO:{key_tag}] Reusing cached Zernio CDN URL for '{local_path}': {cached[0]}")
        return cached[0]

    mime_type, _ = mimetypes.guess_type(abs_path)
    if not mime_type or not mime_type.startswith(("video/", "image/")):
        mime_type = "video/mp4"

    safe_name = re.sub(r"[^a-zA-Z0-9_.-]", "_", os.path.basename(abs_path)) or "video.mp4"
    file_size = stat.st_size

    # 1. Primary path: Zernio Presigned R2 PUT upload (supports >4MB large files natively)
    print(f"[ZERNIO:{key_tag}] Requesting presigned R2 upload URL for '{safe_name}' ({file_size:,} bytes)...")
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
        print(f"[ZERNIO:{key_tag}] Large file uploaded to Zernio R2 CDN: {public_url}")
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
    Publishes a video to Instagram, TikTok, Facebook, Threads, or YouTube using Zernio.
    - Searches across all configured Zernio workspaces (ZERNIO_API_KEY, ZERNIO_API_KEY_2, ...).
    - Resolves local output/upload files and uploads them via presigned R2 URL (no 4MB limit).
    - Automatically enforces Threads' 500-character text limit.
    """
    platform_clean = platform.lower().strip()

    # 1. Discover connected account ID & matching Zernio client for the platform
    matched = None
    for acc in list_all_connected_accounts():
        if acc["platform"] == platform_clean or acc["platform"].endswith(platform_clean):
            matched = acc
            break

    if not matched:
        raise Exception(
            f"No connected {platform} account found in Zernio. "
            f"Connect {platform.title()} in Zernio Dashboard and ensure ZERNIO_API_KEY / ZERNIO_API_KEY_2 is set on Render."
        )

    client = matched["client"]
    account_id = matched["account_id"]
    key_tag = matched["key_tag"]

    # 2. Resolve media URL: Upload local video directly to that workspace's Zernio R2 CDN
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
            media_url = upload_local_media(client, local_path, key_tag=key_tag)
        except Exception as up_err:
            if video_source.startswith(("http://", "https://")) and "localhost" not in video_source and "127.0.0.1" not in video_source:
                print(f"[ZERNIO:{key_tag}] R2 upload warning ({up_err}); falling back to public URL: {video_source}")
                media_url = video_source
            else:
                raise

    # 3. Platform-specific text formatting (Threads enforces <= 500 chars)
    final_caption = _fit_threads_caption(caption) if platform_clean == "threads" else (caption or "")

    # 4. Create and publish the post immediately
    print(f"[ZERNIO:{key_tag}] Publishing post to {platform_clean} (account: {account_id})...")
    result = client.posts.create_post(
        content=final_caption,
        media_items=[{"type": "video", "url": media_url}],
        platforms=[
            {"platform": platform_clean, "accountId": account_id}
        ],
        publish_now=True,
    )

    return result
