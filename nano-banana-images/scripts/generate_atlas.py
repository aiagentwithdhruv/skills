#!/usr/bin/env python3
"""Generate one Nano Banana 2 Lite image through Atlas Cloud.

The generation POST is attempted exactly once. Only prediction GET requests use
bounded retry/backoff for transient transport and HTTP failures.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit


API_BASE = "https://api.atlascloud.ai/api/v1"
MODEL = "google/nano-banana-2-lite/text-to-image"
USER_AGENT = "Mozilla/5.0 Atlas-Nano-Banana-Skill/1.0"
TRANSIENT_HTTP_CODES = {429, 500, 502, 503, 504}


def _request_json(request: urllib.request.Request, timeout: int) -> dict:
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def load_prompt(path: Path) -> tuple[str, dict]:
    """Load a Dense Narrative prompt document without mutating it."""
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise ValueError("prompt JSON must be an object")
    if document.get("image_input"):
        raise ValueError(
            "Atlas text-to-image does not accept image_input; use a compatible Atlas edit model instead"
        )
    parameters = document.get("api_parameters") or {}
    if not isinstance(parameters, dict):
        raise ValueError("api_parameters must be an object")
    prompt_document = {
        key: value
        for key, value in document.items()
        if key not in {"image_input", "api_parameters"}
    }
    return json.dumps(prompt_document, ensure_ascii=False), parameters


def submit_once(api_key: str, payload: dict, timeout: int) -> dict:
    """Submit one generation request without automatic retry."""
    request = urllib.request.Request(
        f"{API_BASE}/model/generateImage",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        },
    )
    return _request_json(request, timeout)


def poll_prediction(
    api_key: str,
    prediction_id: str,
    *,
    timeout: int,
    max_attempts: int,
    initial_delay: float,
    max_delay: float,
) -> dict:
    """Poll prediction GET with bounded transient-error backoff."""
    delay = initial_delay
    last_error = None
    for attempt in range(1, max_attempts + 1):
        if attempt > 1:
            time.sleep(delay)
        request = urllib.request.Request(
            f"{API_BASE}/model/prediction/{prediction_id}",
            method="GET",
            headers={
                "Authorization": f"Bearer {api_key}",
                "User-Agent": USER_AGENT,
            },
        )
        try:
            body = _request_json(request, timeout)
            if str(body.get("code")) not in {"0", "200"}:
                raise RuntimeError(body.get("message") or "prediction query failed")
            prediction = body.get("data") or {}
            status = prediction.get("status")
            if status == "completed":
                return prediction
            if status in {"failed", "timeout"}:
                raise RuntimeError(prediction.get("error") or status)
            last_error = f"prediction status remained {status!r}"
        except urllib.error.HTTPError as exc:
            if exc.code not in TRANSIENT_HTTP_CODES:
                raise
            last_error = f"HTTP {exc.code}"
            delay = min(delay * 2, max_delay)
        except urllib.error.URLError as exc:
            last_error = str(exc.reason)
            delay = min(delay * 2, max_delay)
    raise TimeoutError(f"prediction did not complete after {max_attempts} GET attempts: {last_error}")


def download_output(url: str, output: Path, timeout: int) -> None:
    """Download one HTTPS output without retry."""
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.netloc:
        raise ValueError("Atlas output URL must be HTTPS")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        content = response.read()
    if not content:
        raise ValueError("Atlas returned an empty image")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(content)


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate a Nano Banana 2 Lite image via Atlas Cloud")
    parser.add_argument("prompt_json", type=Path, help="Dense Narrative prompt JSON file")
    parser.add_argument("output", type=Path, help="Output image path")
    parser.add_argument("aspect_ratio", nargs="?", default="auto")
    parser.add_argument("--timeout", type=int, default=120)
    parser.add_argument("--max-poll-attempts", type=int, default=60)
    args = parser.parse_args()

    api_key = os.environ.get("ATLASCLOUD_API_KEY", "").strip()
    if not api_key:
        print("ERROR: ATLASCLOUD_API_KEY is not set", file=sys.stderr)
        return 2
    if not args.prompt_json.is_file():
        print(f"ERROR: prompt JSON not found: {args.prompt_json}", file=sys.stderr)
        return 2

    try:
        prompt, parameters = load_prompt(args.prompt_json)
        payload = {
            "model": MODEL,
            "prompt": prompt,
            "aspect_ratio": parameters.get("aspect_ratio", args.aspect_ratio),
            "resolution": "1k",
            "thinking_level": parameters.get("thinking_level", "default"),
        }
        # Never wrap this call in a retry loop: an ambiguous POST may still be billable.
        submitted = submit_once(api_key, payload, args.timeout)
        if str(submitted.get("code")) not in {"0", "200"}:
            raise RuntimeError(submitted.get("message") or "generation submission failed")
        prediction = submitted.get("data") or {}
        prediction_id = prediction.get("id")
        if not prediction_id:
            raise RuntimeError("Atlas did not return a prediction id")
        if prediction.get("status") != "completed" or not prediction.get("outputs"):
            prediction = poll_prediction(
                api_key,
                prediction_id,
                timeout=args.timeout,
                max_attempts=args.max_poll_attempts,
                initial_delay=2.0,
                max_delay=10.0,
            )
        outputs = prediction.get("outputs") or []
        if not outputs:
            raise RuntimeError("completed prediction did not contain an output URL")
        download_output(outputs[0], args.output, args.timeout)
    except (OSError, ValueError, RuntimeError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(json.dumps({"ok": True, "path": str(args.output), "provider": "atlas", "model": MODEL}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
