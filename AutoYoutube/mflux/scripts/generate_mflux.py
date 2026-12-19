#!/usr/bin/env python3
"""Generate images via a local mflux HTTP API server."""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

DEFAULT_API_URL = os.environ.get("MFLUX_API_URL", "http://192.168.0.223:8765/generate")
DEFAULT_WIDTH = 1280
DEFAULT_HEIGHT = 720
DEFAULT_STEPS = 4
DEFAULT_TIMEOUT = 180

MIME_TO_EXT = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/webp": ".webp",
}


def find_repo_build_dir() -> Path | None:
    """Return <agent_skill>/build if this script lives in the agent_skill repo."""
    script_path = Path(__file__).resolve()
    # Expected layout: <repo_root>/AutoYoutube/mflux/scripts/generate_mflux.py
    if len(script_path.parents) >= 4:
        repo_root = script_path.parents[3]
        if (repo_root / "AGENTS.md").is_file() and (repo_root / "AutoYoutube").is_dir():
            return repo_root / "build"
    return None


def slugify(text: str, max_len: int = 40) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", text).strip("_").lower()
    if not slug:
        slug = "image"
    return slug[:max_len]


def default_output_path(prompt: str, ext: str = ".png") -> Path:
    now = dt.datetime.now()
    date_str = now.strftime("%Y%m%d")
    time_str = now.strftime("%H%M%S")
    filename = f"{time_str}_{slugify(prompt)}{ext}"

    repo_build = find_repo_build_dir()
    cwd = Path.cwd().resolve()
    if repo_build is not None:
        repo_root = repo_build.parent.resolve()
        try:
            cwd.relative_to(repo_root)
            return repo_build / "AutoYoutube" / "mflux" / date_str / filename
        except ValueError:
            pass
    return cwd / "mflux_output" / date_str / filename


def call_mflux(
    *,
    api_url: str,
    prompt: str,
    width: int,
    height: int,
    steps: int,
    fmt: str = "base64",
    seed: int | None = None,
    extra: dict[str, Any] | None = None,
    timeout: int = DEFAULT_TIMEOUT,
) -> tuple[bytes, dict[str, Any]]:
    payload: dict[str, Any] = {
        "prompt": prompt,
        "width": width,
        "height": height,
        "steps": steps,
        "format": fmt,
    }
    if seed is not None:
        payload["seed"] = seed
    if extra:
        payload.update(extra)

    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        api_url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            content_type = resp.headers.get("Content-Type", "")
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"HTTP {exc.code} from {api_url}: {err_body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Failed to connect to {api_url}: {exc.reason}") from exc

    if content_type.startswith("image/"):
        mime = content_type.split(";")[0].strip()
        return raw, {"ok": True, "mime_type": mime}

    try:
        data = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise RuntimeError(
            f"Unexpected non-JSON response ({content_type}): {raw[:300]!r}"
        ) from exc

    if not data.get("ok"):
        raise RuntimeError(f"API returned error response: {json.dumps(data, ensure_ascii=False)}")

    image_b64 = data.get("image_base64")
    if not image_b64:
        raise RuntimeError(
            f"Response missing 'image_base64' field. Keys: {list(data.keys())}"
        )

    img_bytes = base64.b64decode(image_b64)
    meta = {k: v for k, v in data.items() if k != "image_base64"}
    return img_bytes, meta


def generate_one(
    *,
    api_url: str,
    prompt: str,
    output: str | None,
    width: int,
    height: int,
    steps: int,
    fmt: str,
    seed: int | None,
    extra: dict[str, Any] | None,
    timeout: int,
    skip_existing: bool = False,
) -> dict[str, Any]:
    out_path = Path(output).expanduser() if output else None
    if out_path is not None and skip_existing and out_path.is_file() and out_path.stat().st_size > 0:
        return {
            "ok": True,
            "skipped": True,
            "output_path": str(out_path.resolve()),
            "bytes": out_path.stat().st_size,
        }

    img_bytes, meta = call_mflux(
        api_url=api_url,
        prompt=prompt,
        width=width,
        height=height,
        steps=steps,
        fmt=fmt,
        seed=seed,
        extra=extra,
        timeout=timeout,
    )

    mime_type = str(meta.get("mime_type", "image/png"))
    ext = MIME_TO_EXT.get(mime_type, ".png")
    if out_path is None:
        out_path = default_output_path(prompt, ext=ext)
    elif out_path.is_dir() or str(output).endswith(("/", os.sep)):
        out_path = out_path / f"{dt.datetime.now().strftime('%H%M%S')}_{slugify(prompt)}{ext}"

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(img_bytes)

    result = {
        "ok": True,
        "output_path": str(out_path.resolve()),
        "width": width,
        "height": height,
        "steps": steps,
        "bytes": len(img_bytes),
        "mime_type": mime_type,
    }
    for key in ("seed", "elapsed_sec", "worker_mode"):
        if key in meta:
            result[key] = meta[key]
    return result


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate images using local mflux HTTP API.")
    parser.add_argument("--prompt", help="Text prompt for image generation.")
    parser.add_argument("--prompt-file", help="Path to UTF-8 text file containing the prompt.")
    parser.add_argument(
        "--batch-json",
        help="Path to JSON file containing a list of job dicts ({prompt, output, width, height, steps, seed}).",
    )
    parser.add_argument("-o", "--output", help="Output image file path (or directory ending with '/').")
    parser.add_argument("--width", type=int, default=DEFAULT_WIDTH, help=f"Image width (default: {DEFAULT_WIDTH}).")
    parser.add_argument("--height", type=int, default=DEFAULT_HEIGHT, help=f"Image height (default: {DEFAULT_HEIGHT}).")
    parser.add_argument("--steps", type=int, default=DEFAULT_STEPS, help=f"Inference steps (default: {DEFAULT_STEPS}).")
    parser.add_argument("--seed", type=int, default=None, help="Optional random seed.")
    parser.add_argument("--format", default="base64", help="API response format (default: base64).")
    parser.add_argument("--extra-json", help="Optional extra JSON object merged into request payload.")
    parser.add_argument("--url", default=DEFAULT_API_URL, help=f"mflux generate endpoint (default: {DEFAULT_API_URL}).")
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT, help=f"HTTP timeout seconds (default: {DEFAULT_TIMEOUT}).")
    parser.add_argument("--skip-existing", action="store_true", help="Skip generation if output file already exists.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    extra = json.loads(args.extra_json) if args.extra_json else None

    if args.batch_json:
        jobs = json.loads(Path(args.batch_json).read_text(encoding="utf-8"))
        if not isinstance(jobs, list):
            print("Error: --batch-json must contain a JSON array.", file=sys.stderr)
            return 2
        results = []
        for idx, job in enumerate(jobs, start=1):
            job_extra = dict(extra or {})
            if isinstance(job.get("extra"), dict):
                job_extra.update(job["extra"])
            res = generate_one(
                api_url=job.get("url", args.url),
                prompt=job["prompt"],
                output=job.get("output"),
                width=int(job.get("width", args.width)),
                height=int(job.get("height", args.height)),
                steps=int(job.get("steps", args.steps)),
                fmt=str(job.get("format", args.format)),
                seed=job.get("seed", args.seed),
                extra=job_extra or None,
                timeout=int(job.get("timeout", args.timeout)),
                skip_existing=bool(job.get("skip_existing", args.skip_existing)),
            )
            res["index"] = idx
            results.append(res)
            print(
                f"[{idx}/{len(jobs)}] saved {res['output_path']} "
                f"({res.get('elapsed_sec', '?')}s)",
                file=sys.stderr,
            )
        print(json.dumps({"ok": True, "count": len(results), "results": results}, ensure_ascii=False, indent=2))
        return 0

    prompt = args.prompt
    if not prompt and args.prompt_file:
        prompt = Path(args.prompt_file).read_text(encoding="utf-8").strip()
    if not prompt:
        print("Error: provide --prompt, --prompt-file, or --batch-json.", file=sys.stderr)
        return 2

    try:
        result = generate_one(
            api_url=args.url,
            prompt=prompt,
            output=args.output,
            width=args.width,
            height=args.height,
            steps=args.steps,
            fmt=args.format,
            seed=args.seed,
            extra=extra,
            timeout=args.timeout,
            skip_existing=args.skip_existing,
        )
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
