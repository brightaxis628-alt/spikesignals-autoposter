import os
import base64
import pickle
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

# If modifying these scopes, delete the file token.pickle.
SCOPES = ['https://www.googleapis.com/auth/youtube.upload']


def _load_and_refresh_credentials():
    """Loads YouTube OAuth credentials from YOUTUBE_TOKEN_BASE64 or token.pickle and refreshes if expired."""
    creds = None
    had_stored_token = False
    refresh_error_msg = None

    # 1. Try Environment Variable (For Render cloud deployment)
    env_token = os.getenv("YOUTUBE_TOKEN_BASE64")
    if env_token:
        had_stored_token = True
        try:
            creds = pickle.loads(base64.b64decode(env_token.strip()))
        except Exception as e:
            print(f"[YOUTUBE] Error loading token from YOUTUBE_TOKEN_BASE64: {e}")

    # 2. Try local token.pickle file
    if not creds and os.path.exists('token.pickle'):
        had_stored_token = True
        try:
            with open('token.pickle', 'rb') as token:
                creds = pickle.load(token)
        except Exception as e:
            print(f"[YOUTUBE] Error loading token.pickle: {e}")

    # 3. Refresh expired credentials
    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
        except Exception as e:
            refresh_error_msg = str(e)
            print(f"[YOUTUBE] Error refreshing token: {e}")
            creds = None

    return creds, had_stored_token, refresh_error_msg


def check_youtube_status() -> dict:
    """Non-interactive check of whether YouTube OAuth credentials are valid right now."""
    creds, had_stored_token, refresh_error_msg = _load_and_refresh_credentials()
    if creds and creds.valid:
        return {"connected": True, "status": "active"}
    if refresh_error_msg and "invalid_grant" in refresh_error_msg:
        return {
            "connected": False,
            "status": "token_expired",
            "message": "YouTube OAuth token expired (Google 7-day Testing limit). Run auth_youtube.py and update YOUTUBE_TOKEN_BASE64."
        }
    if had_stored_token:
        return {"connected": False, "status": "invalid_token", "message": refresh_error_msg or "Stored YouTube token is invalid."}
    return {"connected": False, "status": "not_configured", "message": "YOUTUBE_TOKEN_BASE64 is not configured."}


def get_authenticated_service():
    creds, had_stored_token, refresh_error_msg = _load_and_refresh_credentials()

    # 4. If still invalid and running locally with display (not on headless Render), run OAuth flow
    is_cloud = bool(os.getenv("RENDER") or os.getenv("RENDER_EXTERNAL_URL"))
    if not creds or not creds.valid:
        if not is_cloud and os.path.exists('client_secret.json'):
            flow = InstalledAppFlow.from_client_secrets_file(
                'client_secret.json', SCOPES)
            creds = flow.run_local_server(port=0)
            with open('token.pickle', 'wb') as token:
                pickle.dump(creds, token)
        else:
            if refresh_error_msg and "invalid_grant" in refresh_error_msg:
                raise Exception(
                    "YouTube OAuth token expired (Google 7-day Testing mode limit). "
                    "Please re-run 'python auth_youtube.py' locally and update YOUTUBE_TOKEN_BASE64 in Render Environment."
                )
            raise Exception(
                "YouTube OAuth token is missing or expired. "
                "Run 'python auth_youtube.py' and set YOUTUBE_TOKEN_BASE64 in Render Environment."
            )

    return build('youtube', 'v3', credentials=creds)


def upload_video(video_path, title, description, category="22", privacy_status="public"):
    """
    Uploads a video to YouTube natively via API.
    Category 22 is 'People & Blogs'.
    """
    youtube = get_authenticated_service()

    body = {
        'snippet': {
            'title': title,
            'description': description,
            'categoryId': category
        },
        'status': {
            'privacyStatus': privacy_status,
            'selfDeclaredMadeForKids': False
        }
    }

    media = MediaFileUpload(video_path, chunksize=-1, resumable=True)

    request = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media
    )

    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            print(f"Uploaded {int(status.progress() * 100)}%")

    print(f"Video id '{response['id']}' was successfully uploaded.")
    return response['id']
