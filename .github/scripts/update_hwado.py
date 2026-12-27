#!/usr/bin/env python3
import json
import sys
from pathlib import Path
from urllib.parse import unquote, urldefrag
from urllib.request import Request, urlopen

SOURCE_URL = "http://www.hwado.net/webtv/catv/51_1_D27B6BD7.php"
TARGET_NAME = "JTBC."
JSON_PATH = Path("koreatv.json")
USER_AGENT = (
    "Mozilla/5.0 (Linux; Android 10; K) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0 Mobile Safari/537.36"
)


def fetch_current_m3u8() -> str:
    request = Request(SOURCE_URL, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=30) as response:
        final_url = response.geturl()

    # The mobile redirect places the temporary playback URL after the # fragment.
    fragment = urldefrag(final_url).fragment
    candidate = unquote(fragment).strip()
    if not candidate.lower().startswith(("http://", "https://")):
        raise RuntimeError("mobile redirect did not contain a playback URL")
    if ".m3u8" not in candidate.lower():
        raise RuntimeError("mobile redirect did not contain an M3U8 URL")
    return candidate


def main() -> int:
    if not JSON_PATH.exists():
        raise RuntimeError(f"missing {JSON_PATH}")

    with JSON_PATH.open("r", encoding="utf-8") as handle:
        channels = json.load(handle)

    current_url = fetch_current_m3u8()
    matches = [item for item in channels if item.get("name") == TARGET_NAME]
    if len(matches) != 1:
        raise RuntimeError(f"expected exactly one {TARGET_NAME!r} channel, found {len(matches)}")

    item = matches[0]
    uris = item.get("uris")
    if not isinstance(uris, list) or not uris:
        raise RuntimeError(f"{TARGET_NAME!r} has no usable uris array")

    if uris[0] == current_url:
        print("JTBC address is unchanged")
        return 0

    item["uris"][0] = current_url
    with JSON_PATH.open("w", encoding="utf-8") as handle:
        json.dump(channels, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    print("JTBC address updated")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"update failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
