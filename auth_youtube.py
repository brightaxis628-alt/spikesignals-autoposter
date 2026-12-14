"""
Dual-Channel YouTube OAuth Authorization Script for SpikeSignals Hub.
Authorizes one or both company YouTube channels:
  1. BrightAxisCo       (brightaxis628@gmail.com)      -> YOUTUBE_TOKEN_BRIGHTAXIS
  2. MyInterviewCopilot (myinterviewcopilot@gmail.com) -> YOUTUBE_TOKEN_COPILOT

Generates Python-version-independent Base64 JSON tokens to paste into Render Environment Variables.

Usage:
  python auth_youtube.py              # Authorizes BOTH channels one after another
  python auth_youtube.py brightaxis   # Authorizes only BrightAxisCo
  python auth_youtube.py copilot      # Authorizes only MyInterviewCopilot
"""
import base64
import os
import sys
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]

CHANNELS = {
    "brightaxis": {
        "name": "BrightAxisCo",
        "email": "brightaxis628@gmail.com",
        "env_var": "YOUTUBE_TOKEN_BRIGHTAXIS",
        "token_file": "token_brightaxis.json",
    },
    "copilot": {
        "name": "MyInterviewCopilot",
        "email": "myinterviewcopilot@gmail.com",
        "env_var": "YOUTUBE_TOKEN_COPILOT",
        "token_file": "token_copilot.json",
    },
}


def authorize_channel(slot_key: str) -> tuple[str, str, str]:
    info = CHANNELS[slot_key]
    print("\n" + "=" * 70)
    print(f"🎬 Authorizing YouTube Channel: {info['name']} ({info['email']})")
    print("=" * 70)
    print(f"👉 When the Google login tab opens in your browser:")
    print(f"   1. Sign in / pick account:  {info['email']}")
    print(f"   2. If prompted for channel, choose:  {info['name']}")
    print(f"   3. If 'Google hasn't verified this app' appears:")
    print(f"      Click 'Advanced' -> 'Go to SpikeSignals (unsafe)' -> 'Continue / Allow'")
    print("-" * 70)

    flow = InstalledAppFlow.from_client_secrets_file("client_secret.json", SCOPES)
    creds = flow.run_local_server(
        port=0,
        prompt="select_account consent",
        access_type="offline",
        login_hint=info["email"],
    )

    json_str = creds.to_json()
    with open(info["token_file"], "w", encoding="utf-8") as f:
        f.write(json_str)

    detected_channel = info["name"]
    try:
        yt = build("youtube", "v3", credentials=creds)
        ch_res = yt.channels().list(part="snippet", mine=True).execute()
        items = ch_res.get("items", [])
        if items:
            detected_channel = items[0]["snippet"]["title"]
            print(f"\n✅ SUCCESS! Connected to YouTube Channel: '{detected_channel}'")
        else:
            print(f"\n⚠️ Authorized Google account, though no YouTube channel was returned (make sure YouTube channel is created on {info['email']}).")
    except Exception as e:
        print(f"\n✅ Token saved (channel title lookup note: {e})")

    b64_val = base64.b64encode(json_str.encode("utf-8")).decode("utf-8")
    return info["env_var"], b64_val, detected_channel


def main():
    if not os.path.exists("client_secret.json"):
        print("ERROR: client_secret.json not found in this folder.")
        sys.exit(1)

    arg = sys.argv[1].lower().strip() if len(sys.argv) > 1 else "all"
    if arg in ("brightaxis", "1"):
        targets = ["brightaxis"]
    elif arg in ("copilot", "myinterviewcopilot", "2"):
        targets = ["copilot"]
    else:
        targets = ["brightaxis", "copilot"]

    results = []
    for key in targets:
        env_var, b64_val, ch_title = authorize_channel(key)
        results.append((env_var, b64_val, ch_title))

    # Save local copy for easy copy-paste (gitignored)
    out_txt = "render_youtube_tokens.txt"
    with open(out_txt, "w", encoding="utf-8") as f:
        for env_var, b64_val, ch_title in results:
            f.write(f"# Channel: {ch_title}\n{env_var}={b64_val}\n\n")

    print("\n" + "=" * 70)
    print("🚀 PASTE THESE INTO RENDER -> spikesignals-autoposter -> ENVIRONMENT:")
    print("=" * 70)
    for env_var, b64_val, ch_title in results:
        print(f"\n# Channel: {ch_title}")
        print(f"KEY:   {env_var}")
        print(f"VALUE: {b64_val}")
    print("\n" + "=" * 70)
    print(f"💾 Also saved locally to '{out_txt}' so you can copy-paste cleanly!")
    print("=" * 70)


if __name__ == "__main__":
    main()
