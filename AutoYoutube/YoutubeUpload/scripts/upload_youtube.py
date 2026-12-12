#!/usr/bin/env python3
"""Upload a video (and optional thumbnail) to YouTube using saved OAuth token.json."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

from auth_youtube import DEFAULT_CLIENT_SECRET, DEFAULT_TOKEN, authenticate


def upload_video(
    video_path: Path,
    title: str,
    description: str = "",
    tags: list[str] | None = None,
    category_id: str = "22",
    privacy_status: str = "private",
    made_for_kids: bool = False,
    publish_at: str | None = None,
    thumbnail_path: Path | None = None,
    client_secret_path: Path = DEFAULT_CLIENT_SECRET,
    token_path: Path = DEFAULT_TOKEN,
) -> dict:
    if not video_path.exists():
        raise FileNotFoundError(f"Video file not found: {video_path}")
    if thumbnail_path and not thumbnail_path.exists():
        raise FileNotFoundError(f"Thumbnail file not found: {thumbnail_path}")

    creds = authenticate(client_secret_path=client_secret_path, token_path=token_path)
    youtube = build("youtube", "v3", credentials=creds)

    status: dict[str, object] = {
        "privacyStatus": "private" if publish_at else privacy_status,
        "selfDeclaredMadeForKids": made_for_kids,
    }
    if publish_at:
        status["publishAt"] = publish_at

    body = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags or [],
            "categoryId": category_id,
        },
        "status": status,
    }

    media = MediaFileUpload(str(video_path), chunksize=-1, resumable=True)
    request = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media,
    )

    response = None
    while response is None:
        status_chunk, response = request.next_chunk()
        if status_chunk:
            print(f"Upload progress: {int(status_chunk.progress() * 100)}%", flush=True)

    video_id = response["id"]
    print(f"Uploaded video ID: {video_id}", flush=True)
    print(f"Watch URL: https://youtu.be/{video_id}", flush=True)

    if thumbnail_path:
        thumb_media = MediaFileUpload(str(thumbnail_path))
        youtube.thumbnails().set(videoId=video_id, media_body=thumb_media).execute()
        print(f"Uploaded thumbnail: {thumbnail_path}", flush=True)

    return response


def main() -> int:
    parser = argparse.ArgumentParser(description="Upload a video to YouTube via API v3.")
    parser.add_argument("--video", type=Path, required=True, help="Path to video file")
    parser.add_argument("--title", required=True, help="Video title")
    parser.add_argument("--description", default="", help="Video description")
    parser.add_argument(
        "--description-file",
        type=Path,
        help="Optional text file containing the video description",
    )
    parser.add_argument(
        "--tags",
        default="",
        help="Comma-separated list of tags",
    )
    parser.add_argument(
        "--category-id",
        default="22",
        help="YouTube category ID (default: 22 = People & Blogs)",
    )
    parser.add_argument(
        "--privacy",
        choices=["private", "unlisted", "public"],
        default="private",
        help="Privacy status (default: private)",
    )
    parser.add_argument(
        "--publish-at",
        default=None,
        help="Optional ISO-8601 scheduled publish time (forces privacy=private until publish)",
    )
    parser.add_argument(
        "--made-for-kids",
        action="store_true",
        help="Mark video as made for kids",
    )
    parser.add_argument(
        "--thumbnail",
        type=Path,
        default=None,
        help="Optional path to custom thumbnail image (.jpg/.png)",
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
        help=f"Path to token.json (default: {DEFAULT_TOKEN})",
    )
    args = parser.parse_args()

    description = args.description
    if args.description_file:
        description = args.description_file.read_text(encoding="utf-8")

    tags = [t.strip() for t in args.tags.split(",") if t.strip()]

    resp = upload_video(
        video_path=args.video,
        title=args.title,
        description=description,
        tags=tags,
        category_id=args.category_id,
        privacy_status=args.privacy,
        made_for_kids=args.made_for_kids,
        publish_at=args.publish_at,
        thumbnail_path=args.thumbnail,
        client_secret_path=args.client_secret,
        token_path=args.token,
    )
    print(json.dumps({"id": resp.get("id"), "status": resp.get("status")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
