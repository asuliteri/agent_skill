#!/usr/bin/env python3
"""Issue and save a YouTube Data API v3 OAuth 2.0 token (token.json).

Default paths (always under repo root's build/ directory, never committed to Git):
  - client_secret: <repo_root>/build/AutoYoutube/youtube_auth/client_secret.json
  - token:         <repo_root>/build/AutoYoutube/youtube_auth/token.json
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/youtube.force-ssl",
]

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_AUTH_DIR = REPO_ROOT / "build" / "AutoYoutube" / "youtube_auth"
DEFAULT_CLIENT_SECRET = DEFAULT_AUTH_DIR / "client_secret.json"
DEFAULT_TOKEN = DEFAULT_AUTH_DIR / "token.json"


def secure_chmod(path: Path) -> None:
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def authenticate(
    client_secret_path: Path,
    token_path: Path,
    port: int = 8765,
    force_reauth: bool = False,
    open_browser: bool = True,
) -> Credentials:
    creds: Credentials | None = None

    if token_path.exists() and not force_reauth:
        try:
            saved_data = json.loads(token_path.read_text(encoding="utf-8"))
            granted = set(saved_data.get("scopes") or [])
        except Exception:
            granted = set()
        if not set(SCOPES).issubset(granted):
            print(
                f"Existing token is missing required scopes ({set(SCOPES) - granted}); re-authenticating...",
                flush=True,
            )
            creds = None
        else:
            creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token and not force_reauth:
            print("Refreshing existing YouTube OAuth token...", flush=True)
            creds.refresh(Request())
        else:
            if not client_secret_path.exists():
                raise FileNotFoundError(
                    f"client_secret.json not found at: {client_secret_path}"
                )
            secure_chmod(client_secret_path)
            flow = InstalledAppFlow.from_client_secrets_file(
                str(client_secret_path), SCOPES
            )
            print(
                f"Starting local OAuth server on http://localhost:{port}/ ...",
                flush=True,
            )
            creds = flow.run_local_server(
                host="localhost",
                port=port,
                open_browser=open_browser,
                access_type="offline",
                prompt="consent",
                authorization_prompt_message=(
                    "Please authorize YouTube access in your browser:\n{url}\n"
                ),
                success_message=(
                    "YouTube OAuth authentication succeeded! "
                    "You may close this browser tab."
                ),
            )

        token_path.parent.mkdir(parents=True, exist_ok=True)
        token_path.write_text(creds.to_json(), encoding="utf-8")
        secure_chmod(token_path)
        print(f"Saved YouTube OAuth token to: {token_path}", flush=True)

    return creds


def verify_channel(creds: Credentials) -> None:
    youtube = build("youtube", "v3", credentials=creds)
    resp = youtube.channels().list(part="snippet,statistics", mine=True).execute()
    items = resp.get("items", [])
    if not items:
        print(
            "Token is valid, but no YouTube channel was returned for this account "
            "(make sure a YouTube channel exists on this Google account).",
            flush=True,
        )
        return
    for ch in items:
        snippet = ch.get("snippet", {})
        stats = ch.get("statistics", {})
        print(
            f"Verified channel: {snippet.get('title')} "
            f"(id={ch.get('id')}, subscribers={stats.get('subscriberCount', 'hidden')})",
            flush=True,
        )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Authenticate with YouTube Data API v3 and save token.json."
    )
    parser.add_argument(
        "--client-secret",
        type=Path,
        default=DEFAULT_CLIENT_SECRET,
        help=f"Path to client_secret.json (default: {DEFAULT_CLIENT_SECRET})",
    )
    parser.add_argument(
        "--token",
        type=Path,
        default=DEFAULT_TOKEN,
        help=f"Path to save token.json (default: {DEFAULT_TOKEN})",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8765,
        help="Local callback port for OAuth redirect (default: 8765)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Force a new browser OAuth flow even if token.json exists",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not auto-open the system browser; only print the OAuth URL",
    )
    parser.add_argument(
        "--skip-verify",
        action="store_true",
        help="Skip calling channels.list(mine=True) after saving token",
    )
    args = parser.parse_args()

    creds = authenticate(
        client_secret_path=args.client_secret,
        token_path=args.token,
        port=args.port,
        force_reauth=args.force,
        open_browser=not args.no_browser,
    )
    print(f"Has refresh_token: {bool(creds.refresh_token)}", flush=True)
    if not args.skip_verify:
        verify_channel(creds)
    return 0


if __name__ == "__main__":
    sys.exit(main())
