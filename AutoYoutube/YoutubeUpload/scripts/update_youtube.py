#!/usr/bin/env python3
"""Update metadata (title, description, tags, category, privacy) and/or thumbnail of an existing YouTube video."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

from auth_youtube import DEFAULT_CLIENT_SECRET, DEFAULT_TOKEN, authenticate


def update_video(
    video_id: str,
    title: str | None = None,
    description: str | None = None,
    tags: list[str] | None = None,
    category_id: str | None = None,
    privacy_status: str | None = None,
    thumbnail_path: Path | None = None,
    client_secret_path: Path = DEFAULT_CLIENT_SECRET,
    token_path: Path = DEFAULT_TOKEN,
) -> dict:
    if thumbnail_path and not thumbnail_path.exists():
        raise FileNotFoundError(f"Thumbnail file not found: {thumbnail_path}")

    creds = authenticate(client_secret_path=client_secret_path, token_path=token_path)
    youtube = build("youtube", "v3", credentials=creds)

    # Fetch existing snippet & status so unspecified fields are preserved intact
    cur = youtube.videos().list(part="snippet,status", id=video_id).execute()
    items = cur.get("items", [])
    if not items:
        raise RuntimeError(f"Video not found on authorized channel: {video_id}")

    item = items[0]
    cur_snippet = item.get("snippet", {})
    cur_status = item.get("status", {})

    new_snippet = {
        "title": title if title is not None else cur_snippet.get("title", ""),
        "description": description if description is not None else cur_snippet.get("description", ""),
        "categoryId": category_id if category_id is not None else cur_snippet.get("categoryId", "22"),
    }
    if tags is not None:
        new_snippet["tags"] = tags
    elif "tags" in cur_snippet:
        new_snippet["tags"] = cur_snippet["tags"]

    parts = ["snippet"]
    body: dict[str, object] = {"id": video_id, "snippet": new_snippet}

    if privacy_status is not None:
        parts.append("status")
        body["status"] = {
            "privacyStatus": privacy_status,
            "selfDeclaredMadeForKids": cur_status.get("selfDeclaredMadeForKids", False),
        }

    resp = youtube.videos().update(part=",".join(parts), body=body).execute()
    print(f"Updated video ID: {video_id}", flush=True)
    print(f"Title: {resp.get('snippet', {}).get('title', '')}", flush=True)
    print(f"Watch URL: https://youtu.be/{video_id}", flush=True)

    if thumbnail_path:
        thumb_media = MediaFileUpload(str(thumbnail_path))
        youtube.thumbnails().set(videoId=video_id, media_body=thumb_media).execute()
        print(f"Updated thumbnail: {thumbnail_path}", flush=True)

    return resp


def main() -> int:
    parser = argparse.ArgumentParser(description="Update an existing YouTube video via Data API v3.")
    parser.add_argument("--video-id", required=True, help="YouTube video ID (e.g., Fu06BkmNRbI)")
    parser.add_argument("--title", default=None, help="Optional new video title")
    parser.add_argument("--description", default=None, help="Optional new video description text")
    parser.add_argument("--description-file", type=Path, default=None, help="Optional file containing new description")
    parser.add_argument("--tags", default=None, help="Optional comma-separated tags")
    parser.add_argument("--category-id", default=None, help="Optional YouTube category ID (e.g., 22 or 27)")
    parser.add_argument(
        "--privacy",
        choices=["private", "unlisted", "public"],
        default=None,
        help="Optional new privacy status",
    )
    parser.add_argument("--thumbnail", type=Path, default=None, help="Optional custom thumbnail path")
    parser.add_argument("--client-secret", type=Path, default=DEFAULT_CLIENT_SECRET)
    parser.add_argument("--token", type=Path, default=DEFAULT_TOKEN)
    args = parser.parse_args()

    description = args.description
    if args.description_file:
        description = args.description_file.read_text(encoding="utf-8")

    tags = None
    if args.tags is not None:
        tags = [t.strip() for t in args.tags.split(",") if t.strip()]

    resp = update_video(
        video_id=args.video_id,
        title=args.title,
        description=description,
        tags=tags,
        category_id=args.category_id,
        privacy_status=args.privacy,
        thumbnail_path=args.thumbnail,
        client_secret_path=args.client_secret,
        token_path=args.token,
    )
    print(json.dumps({"id": resp.get("id"), "title": resp.get("snippet", {}).get("title")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
