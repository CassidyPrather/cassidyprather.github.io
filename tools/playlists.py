#!/usr/bin/env python3
"""Publish the playlists in ``data/playlists.toml`` for the VRChat world's theater.

VRChat will not let a world make a video URL out of a string while it runs:
every URL it can play is baked in when it is built, or typed by a player. So
the world bakes, for each playlist, one URL per position --
``https://wirenook.net/vrc/tv/<key>/<n>/``, a *slot* -- and this script makes
each slot a page that sends whoever opens it to the video at that position in
the playlist as it is on YouTube today. VRChat's resolver (yt-dlp) follows the
page's meta refresh, so a slot plays whatever is in that place now. Beside the
slots, ``playlists.json`` lists every playlist's videos with their titles, for
the world to read with its string loader and show. docs/vrc-tv.md has the
format, and why the world is built this way.

Everything this writes goes under ``static/vrc/tv/``, which is not committed:
the deploy runs ``pull`` before Hugo, and ``check`` runs every hour to start a
deploy when YouTube and the published copy disagree. The slot pages are
written here rather than by a Hugo template because ``hugo --minify`` drops the
quotes round ``http-equiv="refresh"``, and the pattern yt-dlp looks for has
them.

The videos are read from the playlist's own page and its continuations, the
way the page itself loads them, with no API key: the first hundred come in the
page, the rest a hundred at a time.

Usage::

    python tools/playlists.py pull                     # write static/vrc/tv/
    python tools/playlists.py pull --fallback URL      # ...keeping URL's copy of
                                                       # any playlist YouTube
                                                       # would not give
    python tools/playlists.py check                    # compare with the live
                                                       # copy; write nothing
    python tools/playlists.py check --github           # ...as CI output
"""

from __future__ import annotations

import argparse
import html
import json
import logging
import os
import re
import shutil
import sys
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

_logger = logging.getLogger("playlists")

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "playlists.toml"
OUT = ROOT / "static" / "vrc" / "tv"

# Where the published copy lives; what `check` compares with and `pull
# --fallback` falls back to in CI.
LIVE = "https://wirenook.net/vrc/tv/playlists.json"

# The format of playlists.json. Bump on any change a world already uploaded
# could misread; adding a field is not one.
VERSION = 1

# How many videos are read from one playlist at most. A world bakes far fewer
# slots than this; it is a guard against a loop, not a limit anyone should meet.
MAX_ITEMS = 1000

KEY = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
PLAYLIST_ID = re.compile(r"^[A-Za-z0-9_-]{10,}$")
VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")

USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0"
# English titles and no consent interstitial, wherever the run happens to be.
YT_HEADERS = {
    "Accept-Language": "en-US,en;q=0.8",
    "Cookie": "SOCS=CAI; CONSENT=YES+1",
}
# What YouTube shows in place of a video it will not play.
GONE = frozenset({"[Private video]", "[Deleted video]"})


@dataclass(frozen=True)
class Playlist:
    """One ``[[playlist]]`` from the data file."""

    key: str
    label: str
    id: str


class PlaylistError(Exception):
    """A playlist could not be read from YouTube."""


# ------------------------------------------------------------------ input


def load() -> tuple[str, list[Playlist]]:
    """Read the data file.

    :return: The slot base URL and the playlists that have an id.
    :raises ValueError: When an entry is malformed or two share a key.
    """
    data = tomllib.loads(DATA.read_text(encoding="utf-8"))
    base = data["base"]
    if not base.startswith("https://") or not base.endswith("/"):
        msg = f"base must be an https URL ending in /, not {base!r}"
        raise ValueError(msg)
    playlists: list[Playlist] = []
    seen: set[str] = set()
    for entry in data.get("playlist", []):
        key, label, pid = (
            entry.get("key", ""),
            entry.get("label", ""),
            entry.get("id", ""),
        )
        if not pid:
            continue  # a placeholder
        if not KEY.match(key):
            msg = f"key {key!r} is not lowercase letters, digits and hyphens"
            raise ValueError(msg)
        if key in seen:
            msg = f"two playlists share the key {key!r}"
            raise ValueError(msg)
        if not PLAYLIST_ID.match(pid):
            msg = f"{key}: {pid!r} is not a playlist id (the part after list=)"
            raise ValueError(msg)
        seen.add(key)
        playlists.append(Playlist(key=key, label=label or key, id=pid))
    return base, playlists


# ------------------------------------------------------------------ fetch


def fetch(
    url: str, *, data: bytes | None = None, headers: dict[str, str] | None = None
) -> str:
    """GET (or POST, given ``data``) a URL and return the body as text.

    :param url: Absolute https URL.
    :param data: Request body; makes this a POST.
    :param headers: Extra request headers.
    :return: The decoded response body.
    :raises urllib.error.URLError: When every attempt fails.
    """
    if not url.startswith("https://"):
        msg = f"refusing to fetch non-https URL {url!r}"
        raise ValueError(msg)
    # The scheme is checked above, which is the whole of what this rule is for.
    request = urllib.request.Request(  # ruff: ignore[suspicious-url-open-usage]
        url,
        data=data,
        headers={"User-Agent": USER_AGENT, **(headers or {})},
    )
    delay = 2.0
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:  # ruff: ignore[suspicious-url-open-usage]
                charset = response.headers.get_content_charset() or "utf-8"
                return response.read().decode(charset, errors="replace")
        except urllib.error.HTTPError as error:
            # A 4xx other than rate limiting will not get better by asking again.
            if (error.code < 500 and error.code != 429) or attempt == 3:
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == 3:
                raise
        _logger.debug("retrying %s in %.0fs", url, delay)
        time.sleep(delay)
        delay *= 2
    msg = "unreachable"
    raise AssertionError(msg)


def _json_after(text: str, marker: str) -> dict:
    """Decode the JSON object that starts right after ``marker`` in ``text``.

    :raises PlaylistError: When the marker is not there.
    """
    at = text.find(marker)
    if at < 0:
        msg = f"no {marker.strip()!r} in the page"
        raise PlaylistError(msg)
    value, _ = json.JSONDecoder().raw_decode(text, at + len(marker))
    return value


def _walk(node: object) -> list[dict]:
    """List every dict in a JSON tree, parents before children, in document order."""
    found: list[dict] = []
    stack = [node]
    while stack:
        here = stack.pop()
        if isinstance(here, dict):
            found.append(here)
            stack.extend(reversed(list(here.values())))
        elif isinstance(here, list):
            stack.extend(reversed(here))
    return found


def _items(tree: object) -> tuple[list[tuple[str, str]], str | None]:
    """Read the videos in one batch of a playlist, and the token for the next.

    The entries are the direct members of one list -- ``contents`` in the
    page, ``continuationItems`` in a continuation -- whose last member, when
    there are more, is the continuation. Only that list is read: the last
    batch also carries shelves of other playlists, nested a level deeper,
    with continuations of their own.

    YouTube has sent a playlist's entries in two shapes: ``lockupViewModel``
    (2025 on) and ``playlistVideoRenderer`` (before). Both are read.

    :return: ``(video id, title)`` pairs in playlist order, and the
        continuation token, or None at the end.
    """
    for node in _walk(tree):
        for name in ("contents", "continuationItems"):
            members = node.get(name)
            if not isinstance(members, list):
                continue
            items: list[tuple[str, str]] = []
            token = None
            for member in members:
                if not isinstance(member, dict):
                    continue
                if (lockup := member.get("lockupViewModel")) is not None:
                    if lockup.get("contentType") == "LOCKUP_CONTENT_TYPE_VIDEO":
                        meta = lockup.get("metadata", {}).get(
                            "lockupMetadataViewModel", {}
                        )
                        items.append((
                            lockup.get("contentId", ""),
                            meta.get("title", {}).get("content", ""),
                        ))
                elif (renderer := member.get("playlistVideoRenderer")) is not None:
                    title = renderer.get("title", {})
                    runs = "".join(run.get("text", "") for run in title.get("runs", []))
                    items.append((
                        renderer.get("videoId", ""),
                        title.get("simpleText") or runs,
                    ))
                elif (
                    "continuationItemViewModel" in member
                    or "continuationItemRenderer" in member
                ):
                    for inner in _walk(member):
                        command = inner.get("continuationCommand")
                        if isinstance(command, dict) and "token" in command:
                            token = command["token"]
                            break
            if items:
                return items, token
    return [], None


def read_playlist(playlist_id: str) -> list[dict[str, str]]:
    """Read a playlist's videos from YouTube, in the playlist's order.

    :param playlist_id: The id after ``list=``.
    :return: ``{"id", "title"}`` for each video, unplayable ones left out.
    :raises PlaylistError: When the page has no playlist in it.
    """
    query = urllib.parse.urlencode({"list": playlist_id, "hl": "en"})
    page = fetch(f"https://www.youtube.com/playlist?{query}", headers=YT_HEADERS)
    initial = _json_after(page, "var ytInitialData = ")
    if "contents" not in initial:
        alerts = [
            n["text"]
            for n in _walk(initial.get("alerts", []))
            if isinstance(n.get("text"), str)
        ]
        msg = f"YouTube has no playlist {playlist_id}" + (
            f": {alerts[0]}" if alerts else ""
        )
        raise PlaylistError(msg)
    items, token = _items(initial["contents"])

    key = re.search(r'"INNERTUBE_API_KEY":"([^"]+)"', page)
    version = re.search(r'"INNERTUBE_CLIENT_VERSION":"([^"]+)"', page)
    while token and len(items) < MAX_ITEMS:
        if not version:
            msg = "the page has more videos but no client version to ask for them with"
            raise PlaylistError(msg)
        body = {
            "context": {
                "client": {
                    "clientName": "WEB",
                    "clientVersion": version.group(1),
                    "hl": "en",
                }
            },
            "continuation": token,
        }
        url = "https://www.youtube.com/youtubei/v1/browse?prettyPrint=false"
        if key:
            url += f"&key={key.group(1)}"
        more = json.loads(
            fetch(
                url,
                data=json.dumps(body).encode(),
                headers={**YT_HEADERS, "Content-Type": "application/json"},
            )
        )
        batch, token = _items(more.get("onResponseReceivedActions", []))
        if not batch:
            break
        items.extend(batch)

    videos: list[dict[str, str]] = []
    for video_id, title in items[:MAX_ITEMS]:
        if VIDEO_ID.match(video_id) and title not in GONE:
            videos.append({"id": video_id, "title": title})
    return videos


# ------------------------------------------------------------------ output


def watch_url(video_id: str) -> str:
    """Return the plain watch URL: no ``list=``, which only slows yt-dlp down."""
    return f"https://www.youtube.com/watch?v={video_id}"


def document(
    base: str, playlists: list[Playlist], videos: dict[str, list[dict[str, str]]]
) -> dict:
    """Build playlists.json as a dict. docs/vrc-tv.md has the format."""
    return {
        "version": VERSION,
        "updated": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "playlists": [
            {
                "key": p.key,
                "label": p.label,
                "id": p.id,
                "url": f"https://www.youtube.com/playlist?list={p.id}",
                "slots": f"{base}{p.key}/",
                "count": len(videos[p.key]),
                "items": [
                    {
                        "n": n,
                        "id": video["id"],
                        "title": video["title"],
                        "slot": f"{base}{p.key}/{n}/",
                    }
                    for n, video in enumerate(videos[p.key], start=1)
                ],
            }
            for p in playlists
        ],
    }


def slot_page(video_id: str, title: str) -> str:
    """Make a slot: a page that goes to one video and nothing else.

    The meta refresh is written exactly as yt-dlp's generic extractor matches
    it -- double quotes, ``http-equiv`` before ``content``, ``0; url=`` -- and
    the page has no iframe, so that refresh is the only thing yt-dlp finds.
    A browser gets there by the same refresh.
    """
    url = html.escape(watch_url(video_id))
    name = html.escape(title)
    return (
        "<!doctype html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="robots" content="noindex">\n'
        f'<meta http-equiv="refresh" content="0; url={url}">\n'
        f"<title>{name}</title>\n"
        "</head>\n"
        f'<body><a href="{url}">{name}</a></body>\n'
        "</html>\n"
    )


def write(doc: dict) -> int:
    """Replace ``static/vrc/tv/`` with playlists.json and the slot pages.

    :return: How many slot pages were written.
    """
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    (OUT / "playlists.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    pages = 0
    for playlist in doc["playlists"]:
        for item in playlist["items"]:
            folder = OUT / playlist["key"] / str(item["n"])
            folder.mkdir(parents=True)
            (folder / "index.html").write_text(
                slot_page(item["id"], item["title"]), encoding="utf-8", newline="\n"
            )
            pages += 1
    return pages


# ------------------------------------------------------------------ commands


def read_all(
    playlists: list[Playlist], *, github: bool
) -> tuple[dict[str, list[dict[str, str]]], list[str]]:
    """Read every playlist, carrying on past the ones that fail.

    :return: The videos by key, and the keys that could not be read.
    """
    videos: dict[str, list[dict[str, str]]] = {}
    failed: list[str] = []
    for playlist in playlists:
        try:
            videos[playlist.key] = read_playlist(playlist.id)
        except (
            PlaylistError,
            urllib.error.URLError,
            TimeoutError,
            ValueError,
        ) as error:
            failed.append(playlist.key)
            _say(f"{playlist.key}: {error}", github=github, level="warning")
        else:
            _logger.info("%s: %d videos", playlist.key, len(videos[playlist.key]))
    return videos, failed


def read_live(url: str) -> dict | None:
    """Read the published playlists.json, or None if there is none."""
    try:
        return json.loads(fetch(url))
    except (urllib.error.URLError, TimeoutError, ValueError) as error:
        _logger.info("no published copy at %s (%s)", url, error)
        return None


def _live_videos(live: dict | None, playlist: Playlist) -> list[dict[str, str]] | None:
    """Return one playlist's videos as the published copy has them, if it does."""
    for entry in (live or {}).get("playlists", []):
        if entry.get("key") == playlist.key and entry.get("id") == playlist.id:
            return [
                {"id": item["id"], "title": item["title"]}
                for item in entry.get("items", [])
            ]
    return None


def pull(fallback: str | None, *, github: bool) -> int:
    """Write static/vrc/tv/ from YouTube.

    A playlist YouTube will not give is kept as the published copy has it, if
    ``fallback`` names one, and left empty otherwise; either way the run goes
    on, so that a bad hour on YouTube's side never holds a deploy up.
    """
    base, playlists = load()
    videos, failed = read_all(playlists, github=github)
    live = read_live(fallback) if failed and fallback else None
    for key in failed:
        playlist = next(p for p in playlists if p.key == key)
        kept = _live_videos(live, playlist)
        videos[key] = kept or []
        how = (
            f"kept the published {len(kept)}" if kept is not None else "published empty"
        )
        _say(f"{key}: could not be read; {how}", github=github, level="warning")
    pages = write(document(base, playlists, videos))
    _logger.info(
        "wrote %s: %d playlists, %d slots",
        OUT.relative_to(ROOT).as_posix(),
        len(playlists),
        pages,
    )
    return 0


def _comparable(doc: dict | None) -> list:
    """Reduce a playlists.json to what a deploy would change: all but the time."""
    if doc is None:
        return []
    return [
        [p["key"], p["label"], p["id"], [[i["id"], i["title"]] for i in p["items"]]]
        for p in doc.get("playlists", [])
    ]


def check(live_url: str, *, github: bool) -> int:
    """Say whether YouTube and the published copy disagree. Writes nothing.

    With ``--github``, sets the step output ``changed`` to ``true`` or
    ``false``. Exits 1 only when a playlist could not be read: that is the
    case to look at, since a deploy would carry the old copy forward.
    """
    base, playlists = load()
    videos, failed = read_all(playlists, github=github)
    live = read_live(live_url)
    if failed:
        # Compare the rest as if the unreadable ones had not changed.
        for key in failed:
            playlist = next(p for p in playlists if p.key == key)
            videos[key] = _live_videos(live, playlist) or []
    fresh = document(base, playlists, videos)
    changed = _comparable(fresh) != _comparable(live)

    lines: list[str] = []
    old = {entry[0]: entry for entry in _comparable(live)}
    for key, label, pid, items in _comparable(fresh):
        before = old.pop(key, None)
        if before is None:
            lines.append(f"{key}: new, {len(items)} videos")
        elif before != [key, label, pid, items]:
            gone = {i[0] for i in before[3]} - {i[0] for i in items}
            added = {i[0] for i in items} - {i[0] for i in before[3]}
            lines.append(
                f"{key}: {len(added)} added, {len(gone)} removed, {len(items)} now"
            )
    lines.extend(f"{key}: removed" for key in old)
    verdict = "; ".join(lines) if changed else "the published playlists are current"
    sys.stdout.write(f"{verdict}\n")
    if github:
        if output := os.environ.get("GITHUB_OUTPUT"):
            with Path(output).open("a", encoding="utf-8") as handle:
                handle.write(f"changed={'true' if changed else 'false'}\n")
        if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
            with Path(summary).open("a", encoding="utf-8") as handle:
                handle.write(f"### Playlists\n\n{verdict}\n")
    return 1 if failed else 0


def _say(message: str, *, github: bool, level: str) -> None:
    """Log a message, and annotate the run with it in CI."""
    _logger.warning("%s", message)
    if github:
        sys.stdout.write(f"::{level} title=Playlists::{message}\n")


def main() -> int:
    """Command-line entry point."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n\n", maxsplit=1)[0],
        epilog=__doc__.split("Usage::", maxsplit=1)[1],
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    pull_parser = subparsers.add_parser(
        "pull", help="write static/vrc/tv/ from YouTube"
    )
    pull_parser.add_argument(
        "--fallback",
        help="a published playlists.json to keep unreadable playlists from",
    )
    pull_parser.add_argument(
        "--github", action="store_true", help="annotate a GitHub Actions run"
    )
    check_parser = subparsers.add_parser(
        "check", help="compare YouTube with the published copy"
    )
    check_parser.add_argument(
        "--live", default=LIVE, help=f"the published playlists.json (default {LIVE})"
    )
    check_parser.add_argument(
        "--github", action="store_true", help="set the `changed` step output"
    )
    args = parser.parse_args()
    if args.command == "pull":
        return pull(args.fallback, github=args.github)
    return check(args.live, github=args.github)


if __name__ == "__main__":
    sys.exit(main())
