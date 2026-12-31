#!/usr/bin/env python3
from concurrent.futures import ThreadPoolExecutor, as_completed
import html
import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import unquote, urldefrag
from urllib.request import Request, urlopen

SOURCES = (
    {
        "url": "http://www.hwado.net/webtv/catv/51_1_D27B6BD7.php",
        "name": "JTBC.",
    },
    {
        "url": "http://www.hwado.net/webtv/public/31_59155AA4.php",
        "name": "SBS.",
    },
    {
        "url": "http://www.hwado.net/webtv/public/23_1_F7E3EBAA.php",
        "name": "MBC.",
    },
    {
        "url": "http://www.hwado.net/webtv/catv/52_440DD7EA.php",
        "name": "채널A.",
    },
    {
        "url": "https://is.gd/ltPQuT",
        "name": "TV조선.",
    },
    {
        "url": "https://www.mbn.co.kr/player/mbnStreamAuth_new_live.mbn?vod_url=https://hls-live.mbn.co.kr/mbn-on-air/600k/playlist.m3u8",
        "name": "MBN.",
    },
    {
        "url": "http://www.hwado.net/webtv/catv/38_1_808CD608.php",
        "name": "동물농장.",
    },
)
KBS_SOURCES = (
    {
        "url": "https://cfpwwwapi.kbs.co.kr/api/v1/landing/live/channel_code/nvod9",
        "name": "인간극장.",
        "kind": "kbs",
    },
    {
        "url": "https://cfpwwwapi.kbs.co.kr/api/v1/landing/live/channel_code/nvod6",
        "name": "1박2일.",
        "kind": "kbs",
    },
    {
        "url": "https://cfpwwwapi.kbs.co.kr/api/v1/landing/live/channel_code/nvod8",
        "name": "역사저널 그날.",
        "kind": "kbs",
    },
    {
        "url": "https://cfpwwwapi.kbs.co.kr/api/v1/landing/live/channel_code/nvod2",
        "name": "태조 왕건.",
        "kind": "kbs",
    },
    {
        "url": "https://cfpwwwapi.kbs.co.kr/api/v1/landing/live/channel_code/nvod10",
        "name": "어린이만화동산.",
        "kind": "kbs",
    },
)
MANAGED_SOURCES = (
    {
        "url": "https://kdrama.ren/api/kbs.php",
        "name": "KBS1.",
        "key": "kbs1",
        "kind": "managed",
    },
    {
        "url": "https://kdrama.ren/api/kbs.php",
        "name": "KBS2.",
        "key": "kbs2",
        "kind": "managed",
    },
    {
        "url": "https://kdrama.ren/api/kbs.php",
        "name": "YTN.",
        "key": "ytn",
        "kind": "managed",
    },
)
ALL_SOURCES = SOURCES + KBS_SOURCES + MANAGED_SOURCES
JSON_PATH = Path("koreatv.json")
USER_AGENT = (
    "Mozilla/5.0 (Linux; Android 10; K) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0 Mobile Safari/537.36"
)


def as_m3u8(candidate: str) -> str | None:
    candidate = html.unescape(unquote(candidate)).strip()
    match = re.search(
        r"https?://[^<>\"'\s]+?\.m3u8(?:\?[^<>\"'\s]*)?",
        candidate,
        flags=re.IGNORECASE,
    )
    if match:
        candidate = match.group(0)
    else:
        candidate = candidate.strip("'\"")
    fragment = urldefrag(candidate).fragment
    if fragment.lower().startswith(("http://", "https://")):
        candidate = fragment
    if candidate.lower().startswith(("http://", "https://")) and ".m3u8" in candidate.lower():
        return candidate
    return None


def fetch_current_m3u8(source_url: str) -> str:
    request = Request(source_url, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=30) as response:
        final_url = response.geturl()
        body = response.read(300_000).decode("utf-8", "ignore")

    candidates = [body, urldefrag(final_url).fragment]
    candidates.extend(
        re.findall(
            r"<meta[^>]+http-equiv\s*=\s*['\"]?refresh['\"]?[^>]+content\s*=\s*['\"]?[^>]*?url\s*=\s*([^'\" >]+)",
            body,
            flags=re.IGNORECASE,
        )
    )
    for candidate in candidates:
        parsed = as_m3u8(candidate)
        if parsed:
            return parsed
    raise RuntimeError("page did not contain a usable M3U8 URL")


def fetch_kbs_m3u8(source_url: str) -> str:
    request = Request(
        source_url,
        headers={
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
            "Referer": "https://webtv.dothome.co.kr/index.php",
        },
    )
    with urlopen(request, timeout=30) as response:
        payload = json.loads(response.read(300_000).decode("utf-8", "ignore"))

    items = payload.get("channel_item") or []
    if not items:
        raise RuntimeError("KBS response has no channel_item")
    service_url = items[0].get("service_url")
    parsed = as_m3u8(service_url or "")
    if not parsed:
        raise RuntimeError("KBS service_url is empty or not an M3U8 URL")
    return parsed


def fetch_managed_m3u8(source: dict) -> str:
    request = Request(source["url"], headers={"Accept": "application/json", "User-Agent": USER_AGENT})
    with urlopen(request, timeout=30) as response:
        payload = json.loads(response.read(100_000).decode("utf-8", "ignore"))
    managed = payload.get("sources") or {}
    entry = managed.get(source["key"]) or {}
    parsed = as_m3u8(entry.get("url") or "")
    if not parsed:
        raise RuntimeError(f"managed source {source['key']!r} is empty or not an M3U8 URL")
    return parsed


def fetch_with_retries(source: dict) -> str:
    last_error = None
    for attempt in range(1, 4):
        try:
            if source.get("kind") == "kbs":
                return fetch_kbs_m3u8(source["url"])
            if source.get("kind") == "managed":
                return fetch_managed_m3u8(source)
            return fetch_current_m3u8(source["url"])
        except Exception as exc:
            last_error = exc
            print(f"{source['name']}: attempt {attempt}/3 failed: {exc}", file=sys.stderr)
            if attempt < 3:
                time.sleep(2)
    raise RuntimeError(str(last_error))


def main() -> int:
    if not JSON_PATH.exists():
        raise RuntimeError(f"missing {JSON_PATH}")

    with JSON_PATH.open("r", encoding="utf-8") as handle:
        channels = json.load(handle)

    changed = []
    failed = {}
    fetched = {}
    with ThreadPoolExecutor(max_workers=len(ALL_SOURCES)) as executor:
        futures = {executor.submit(fetch_with_retries, source): source for source in ALL_SOURCES}
        for future in as_completed(futures):
            source = futures[future]
            try:
                fetched[source["name"]] = future.result()
            except Exception as exc:
                failed[source["name"]] = str(exc)

    for source in ALL_SOURCES:
        if source["name"] not in fetched:
            continue
        try:
            current_url = fetched[source["name"]]
            matches = [item for item in channels if item.get("name") == source["name"]]
            if len(matches) != 1:
                raise RuntimeError(
                    f"expected exactly one {source['name']!r} channel, found {len(matches)}"
                )
            item = matches[0]
            uris = item.get("uris")
            if not isinstance(uris, list):
                raise RuntimeError(f"{source['name']!r} has no usable uris array")
            if not uris or uris[0] != current_url:
                item["uris"] = [current_url]
                changed.append(source["name"])
        except Exception as exc:
            failed[source["name"]] = str(exc)

    print("--- source status ---")
    for source in ALL_SOURCES:
        name = source["name"]
        if name in failed:
            print(f"{name}: failed: {failed[name]}")
        elif name in changed:
            print(f"{name}: updated")
        else:
            print(f"{name}: fetched, unchanged")

    if not changed:
        if failed:
            raise RuntimeError("; ".join(failed))
        print("all playback addresses are unchanged")
        return 0

    with JSON_PATH.open("w", encoding="utf-8") as handle:
        json.dump(channels, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    print("updated: " + ", ".join(changed))
    if failed:
        print(
            "skipped: "
            + "; ".join(f"{name}: {error}" for name, error in failed.items()),
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"update failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
