import base64
import json
import os
import pickle
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

SCOPES = ['https://www.googleapis.com/auth/youtube.upload', 'https://www.googleapis.com/auth/youtube.readonly']
UPLOAD_ONLY_SCOPES = ['https://www.googleapis.com/auth/youtube.upload']

# Supported YouTube account slots
YOUTUBE_ACCOUNTS = {
    "brightaxis": {
        "label": "@BrightAxisCo",
        "email": "brightaxis628@gmail.com",
        "env_keys": ["YOUTUBE_TOKEN_BRIGHTAXIS", "YOUTUBE_TOKEN_BASE64"],
        "local_files": ["token_brightaxis.json", "token_brightaxis.pickle", "token.pickle"],
    },
    "copilot": {
        "label": "@MyInterviewCopilot",
        "email": "myinterviewcopilot@gmail.com",
        "env_keys": ["YOUTUBE_TOKEN_COPILOT"],
        "local_files": ["token_copilot.json", "token_copilot.pickle"],
    },
}


def _decode_token_blob(b64_str: str):
    """Decodes a base64 token string supporting portable JSON (preferred) and legacy pickle."""
    raw = base64.b64decode(b64_str.strip())
    # 1. Try portable JSON format first (works across all Python versions 3.10 - 3.13+)
    try:
        info = json.loads(raw.decode("utf-8"))
        if isinstance(info, dict) and ("refresh_token" in info or "token" in info):
            scopes = info.get("scopes") or UPLOAD_ONLY_SCOPES
            return Credentials.from_authorized_user_info(info, scopes)
    except Exception:
        pass
    # 2. Fallback to legacy pickle format
    return pickle.loads(raw)


def _load_local_token_file(filepath: str):
    """Loads credentials from a local .json or .pickle token file."""
    if filepath.endswith(".json"):
        with open(filepath, "r", encoding="utf-8") as f:
            info = json.load(f)
        scopes = info.get("scopes") or UPLOAD_ONLY_SCOPES
        return Credentials.from_authorized_user_info(info, scopes)
    with open(filepath, "rb") as f:
        return pickle.load(f)


def _load_and_refresh_credentials(account_key: str = "brightaxis"):
    """Loads YouTube OAuth credentials for the specified account_key ('brightaxis' or 'copilot')."""
    acct_key = (account_key or "brightaxis").lower().strip()
    if acct_key not in YOUTUBE_ACCOUNTS:
        acct_key = "brightaxis"

    cfg = YOUTUBE_ACCOUNTS[acct_key]
    creds = None
    had_stored_token = False
    refresh_error_msg = None

    # 1. Try Render Environment Variables
    for env_name in cfg["env_keys"]:
        env_val = os.getenv(env_name)
        if env_val and env_val.strip():
            had_stored_token = True
            try:
                creds = _decode_token_blob(env_val)
                if creds:
                    break
            except Exception as e:
                print(f"[YOUTUBE:{acct_key}] Error decoding {env_name}: {e}")

    # 2. Try local token files
    if not creds:
        for local_file in cfg["local_files"]:
            if os.path.exists(local_file):
                had_stored_token = True
                try:
                    creds = _load_local_token_file(local_file)
                    if creds:
                        break
                except Exception as e:
                    print(f"[YOUTUBE:{acct_key}] Error loading {local_file}: {e}")

    # 3. Refresh expired credentials
    if creds and (creds.expired or not creds.token) and creds.refresh_token:
        try:
            creds.refresh(Request())
        except Exception as e:
            refresh_error_msg = str(e)
            print(f"[YOUTUBE:{acct_key}] Error refreshing token: {e}")
            creds = None

    return creds, had_stored_token, refresh_error_msg


def check_youtube_account_status(account_key: str) -> dict:
    """Checks live OAuth connection status for a single YouTube account slot."""
    cfg = YOUTUBE_ACCOUNTS.get(account_key, YOUTUBE_ACCOUNTS["brightaxis"])
    creds, had_stored_token, refresh_error_msg = _load_and_refresh_credentials(account_key)
    primary_env = cfg["env_keys"][0]

    if creds and creds.valid:
        return {
            "connected": True,
            "status": "active",
            "account_key": account_key,
            "handle": cfg["label"],
            "email": cfg["email"],
        }
    if refresh_error_msg and "invalid_grant" in refresh_error_msg:
        return {
            "connected": False,
            "status": "token_expired",
            "account_key": account_key,
            "handle": cfg["label"],
            "message": f"YouTube token for {cfg['label']} expired. Run auth_youtube.py and set {primary_env} on Render.",
        }
    if had_stored_token:
        return {
            "connected": False,
            "status": "invalid_token",
            "account_key": account_key,
            "handle": cfg["label"],
            "message": refresh_error_msg or f"Stored token for {cfg['label']} is invalid.",
        }
    return {
        "connected": False,
        "status": "not_configured",
        "account_key": account_key,
        "handle": cfg["label"],
        "message": f"{primary_env} is not set yet for {cfg['label']}.",
    }


def check_youtube_status() -> dict:
    """Returns aggregate and per-channel YouTube OAuth status for all configured YouTube accounts."""
    accounts_status = {
        key: check_youtube_account_status(key)
        for key in YOUTUBE_ACCOUNTS
    }
    any_connected = any(info["connected"] for info in accounts_status.values())
    connected_handles = [info["handle"] for info in accounts_status.values() if info["connected"]]
    return {
        "connected": any_connected,
        "status": "active" if any_connected else "needs_setup",
        "connected_handles": connected_handles,
        "accounts": accounts_status,
    }


def get_authenticated_service(account_key: str = "brightaxis"):
    acct_key = (account_key or "brightaxis").lower().strip()
    if acct_key not in YOUTUBE_ACCOUNTS:
        acct_key = "brightaxis"
    cfg = YOUTUBE_ACCOUNTS[acct_key]
    primary_env = cfg["env_keys"][0]

    creds, had_stored_token, refresh_error_msg = _load_and_refresh_credentials(acct_key)

    is_cloud = bool(os.getenv("RENDER") or os.getenv("RENDER_EXTERNAL_URL"))
    if not creds or not creds.valid:
        if not is_cloud and os.path.exists("client_secret.json"):
            flow = InstalledAppFlow.from_client_secrets_file("client_secret.json", SCOPES)
            creds = flow.run_local_server(
                port=0,
                prompt="select_account consent",
                access_type="offline",
                login_hint=cfg["email"],
            )
            save_file = f"token_{acct_key}.json"
            with open(save_file, "w", encoding="utf-8") as f:
                f.write(creds.to_json())
        else:
            raise Exception(
                f"YouTube ({cfg['label']}) is not authorized or token expired. "
                f"Run 'python auth_youtube.py' locally and set {primary_env} in Render Environment."
            )

    return build("youtube", "v3", credentials=creds)


def upload_video(
    video_path,
    title,
    description,
    category="22",
    privacy_status="public",
    account_key: str = "brightaxis",
):
    """
    Uploads a video to the selected YouTube channel ('brightaxis' -> @BrightAxisCo, 'copilot' -> @MyInterviewCopilot).
    Category 22 is 'People & Blogs'.
    """
    youtube = get_authenticated_service(account_key=account_key)
    cfg = YOUTUBE_ACCOUNTS.get(account_key, YOUTUBE_ACCOUNTS["brightaxis"])

    body = {
        "snippet": {
            "title": (title or "Trending Short")[:100],
            "description": description or "",
            "categoryId": category,
        },
        "status": {
            "privacyStatus": privacy_status,
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload(video_path, chunksize=-1, resumable=True)

    request = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media,
    )

    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            print(f"[YOUTUBE:{account_key}] Uploaded {int(status.progress() * 100)}%")

    print(f"[YOUTUBE:{account_key}] Video id '{response['id']}' uploaded to {cfg['label']}.")
    return response["id"]
