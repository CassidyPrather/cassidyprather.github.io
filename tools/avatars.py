#!/usr/bin/env python3
"""Copy the avatar hall of the wirenook.net VRChat world onto /avatars/.

The avatars, what each carries and how its menu is laid out live in the
cass-avatar repository, which writes them down as it builds: ``docs/`` holds
the feature table and the menus, ``dist/thumbnail/`` a picture and the build's
own numbers for each variant, and the world module's ``pedestals.json`` the
hall itself, in order, with each avatar's name, its line of description and
its id on VRChat. This copies what the page needs out of a checkout of it, so
the site builds without one:

``data/avatars.json``
    One record per pedestal, in the hall's order: its name, description,
    platforms, picture, numbers, features, menu, the cells of the feature
    table, and the VRChat link if it is a public avatar with an id.
``static/images/wirenook/avatars/``
    Each avatar's cut-out at 512 px, the icons its features and menus use,
    and the presence diagram.

The same files the world's hall draws its pictures from (its
``scripts/hall-pictures.py --take``): the cut-outs, the feature table, the
menus, the icons of ``net.wirenook.assets``. Nothing is redrawn here.

It only reads cass-avatar, and rewrites everything it owns each run, so it is
safe to run again whenever the avatars change (the presence diagram in
particular). Read the diff and commit it by hand. ``check`` does the same work
without writing and says what a pull would change.

Usage::

    python tools/avatars.py pull                        # from ../cass-avatar
    python tools/avatars.py pull --from C:/Source/cass-avatar
    python tools/avatars.py check
"""

from __future__ import annotations

import argparse
import io
import json
import logging
import subprocess  # ruff: ignore[suspicious-subprocess-import]
import sys
from pathlib import Path
from typing import Any

from PIL import Image

_logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA = REPO_ROOT / "data" / "avatars.json"
IMAGES = REPO_ROOT / "static" / "images" / "wirenook" / "avatars"
ICONS = IMAGES / "icons"
# Served at this path below static/, which is what data/avatars.json records.
IMAGES_URL = "images/wirenook/avatars"

PEDESTALS = "modules/wirenook-world/Packages/net.wirenook.world/Spec/pedestals.json"
ICON_SOURCES = "modules/wirenook-assets/Packages/net.wirenook.assets/Icons"
DIAGRAM = "modules/adventure-tools/Documentation~/presence-diagram.svg"

PICTURE_SIZE = 512
# An icon with no SVG source (a few are only ever drawn by the build) is
# copied from the build's PNG export at this size instead.
ICON_PNG_SIZE = 96

# The hall's short names for the feature table's columns, where the features'
# own names joined would be too long to stand on end. Copied from
# modules/wirenook-world/scripts/hall-pictures.py (SHORT) so the page and the
# hall call a column the same thing.
SHORT = {
    "locomotion": "Walk and run",
    "megaphone": "Pointer, megaphone, notices",
    "flashlight": "Flashlight",
    "lantern": "Real lantern",
    "contacts": "Reactions, afflictions",
    "contact-kit": "Tester and shield",
    "game-master": "Tragedian's kit",
    "info": "Animation probe",
    "beacon": "Beacon and compass",
}


def _read_json(path: Path) -> Any:  # ruff: ignore[any-type]
    return json.loads(path.read_text(encoding="utf-8"))


def _menu(entries: list[dict] | None, icons: set[str]) -> list[dict]:
    """Keep the menu tree as built, with only what the page shows."""
    out = []
    for entry in entries or []:
        icons.add(entry["icon"])
        item = {"name": entry["name"], "type": entry["type"], "icon": entry["icon"]}
        if entry.get("entries"):
            item["entries"] = _menu(entry["entries"], icons)
        out.append(item)
    return out


def build(source: Path) -> tuple[dict, dict[Path, bytes]]:
    """Everything a pull writes: the data, and each file's bytes by path."""
    features = _read_json(source / "docs" / "features.json")
    menus = {m["slug"]: m["menu"] for m in _read_json(source / "docs" / "menus.json")}
    pedestals = _read_json(source / PEDESTALS)["pedestals"]
    public = {v["slug"]: v for v in features["variants"]}

    icons: set[str] = set()
    files: dict[Path, bytes] = {}

    columns = []
    for column in features["columns"]:
        icons.add(column["icon"])
        columns.append({
            "icon": column["icon"],
            "group": column["group"],
            "label": column["label"],
            "short": SHORT.get(column["icon"], column["label"]),
        })

    avatars = []
    for pedestal in pedestals:
        slug = pedestal["slug"]
        variant = public.get(slug)
        thumb_path = source / "dist" / "thumbnail" / f"{slug}.json"
        thumb = _read_json(thumb_path) if thumb_path.exists() else {}
        record = {
            "slug": slug,
            "label": pedestal["label"],
            "description": pedestal["description"],
            "platforms": (variant or {}).get("platforms", []),
            "cells": (variant or {}).get("cells", {}),
        }
        # A VRChat link only for an avatar that is public (the feature table
        # lists exactly the public variants) and has been uploaded.
        if variant and pedestal.get("id", "").startswith("avtr_"):
            record["url"] = f"https://vrchat.com/home/avatar/{pedestal['id']}"

        cutout = source / "dist" / "thumbnail" / f"{slug}-cutout.png"
        if cutout.exists():
            picture = Image.open(cutout).convert("RGBA")
            picture.thumbnail((PICTURE_SIZE, PICTURE_SIZE), Image.Resampling.LANCZOS)
            buffer = io.BytesIO()
            picture.save(buffer, "PNG", optimize=True)
            files[IMAGES / f"{slug}.png"] = buffer.getvalue()
            record["picture"] = f"{IMAGES_URL}/{slug}.png"
        else:
            _logger.warning("no cut-out for %s at %s", slug, cutout)

        if thumb:
            record["stats"] = {
                "platform": thumb.get("platform"),
                "version": thumb.get("version"),
                "performance": thumb.get("performanceRank"),
                "triangles": thumb.get("triangles"),
                "materials": thumb.get("materialSlots"),
                "bones": thumb.get("bones"),
                "textures": round(thumb.get("textureMegabytes", 0), 1),
            }
            built = thumb.get("features", [])
            record["features"] = [
                {"label": x["label"], "icon": x["icon"]} for x in built
            ]
            icons.update(x["icon"] for x in built)
        else:
            _logger.warning("no build record for %s at %s", slug, thumb_path)
        record["menu"] = _menu(menus.get(slug), icons)
        avatars.append(record)

    icon_files = {}
    for name in sorted(icons):
        svg = source / ICON_SOURCES / f"{name}.svg"
        png = source / "dist" / "features" / "icons" / f"{name}.png"
        if svg.exists():
            files[ICONS / f"{name}.svg"] = svg.read_bytes().replace(b"\r\n", b"\n")
            icon_files[name] = f"{IMAGES_URL}/icons/{name}.svg"
        elif png.exists():
            image = Image.open(png).convert("RGBA")
            image.thumbnail((ICON_PNG_SIZE, ICON_PNG_SIZE), Image.Resampling.LANCZOS)
            buffer = io.BytesIO()
            image.save(buffer, "PNG", optimize=True)
            files[ICONS / f"{name}.png"] = buffer.getvalue()
            icon_files[name] = f"{IMAGES_URL}/icons/{name}.png"
        else:
            _logger.warning("no icon named %s", name)

    diagram = source / DIAGRAM
    data = {"columns": columns, "avatars": avatars, "icons": icon_files}
    if diagram.exists():
        svg = diagram.read_bytes().replace(b"\r\n", b"\n")
        files[IMAGES / "presence-diagram.svg"] = svg
        data["presence"] = f"{IMAGES_URL}/presence-diagram.svg"
    else:
        _logger.warning("no presence diagram at %s", diagram)

    text = json.dumps(data, indent=1, ensure_ascii=False) + "\n"
    files[DATA] = text.encode("utf-8")
    return data, files


def _owned() -> set[Path]:
    """List the files a pull owns and may delete: all it writes under IMAGES."""
    owned = {DATA}
    if IMAGES.exists():
        owned.update(p for p in IMAGES.rglob("*") if p.is_file())
    return owned


def _same_png(path: Path, new: bytes) -> bool:
    """Compare pixels, not bytes.

    A PNG on disk carries the licence stamp tools/images.py adds to it.
    """
    try:
        old = Image.open(path)
        fresh = Image.open(io.BytesIO(new))
    except OSError:
        return False
    if old.size != fresh.size:
        return False
    return old.convert("RGBA").tobytes() == fresh.convert("RGBA").tobytes()


def changes(files: dict[Path, bytes]) -> list[str]:
    report = []
    for path, content in sorted(files.items()):
        rel = path.relative_to(REPO_ROOT).as_posix()
        if not path.exists():
            report.append(f"new      {rel}")
        elif path.suffix == ".png":
            if not _same_png(path, content):
                report.append(f"changed  {rel}")
        elif path.read_bytes() != content:
            report.append(f"changed  {rel}")
    gone = sorted(_owned() - set(files))
    report.extend(f"gone     {path.relative_to(REPO_ROOT).as_posix()}" for path in gone)
    return report


def pull(files: dict[Path, bytes]) -> None:
    for path in _owned() - set(files):
        path.unlink()
    for path, content in files.items():
        if path.suffix == ".png" and path.exists() and _same_png(path, content):
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    # Stamp the new PNGs with the wirenook tier's licence, as every image
    # under static/images/ has to be.
    images = str(REPO_ROOT / "tools" / "images.py")
    subprocess.run(  # ruff: ignore[subprocess-without-shell-equals-true]
        [sys.executable, images, "fix"],
        check=True,
    )


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    commands = (
        ("pull", "copy the avatars in"),
        ("check", "say what a pull would change; write nothing"),
    )
    for name, text in commands:
        sub = subparsers.add_parser(name, help=text)
        sub.add_argument(
            "--from",
            dest="source",
            type=Path,
            default=REPO_ROOT.parent / "cass-avatar",
            help="a cass-avatar checkout (default: ../cass-avatar)",
        )
    args = parser.parse_args()

    source = args.source.resolve()
    if not (source / "docs" / "features.json").exists():
        _logger.error("%s is not a cass-avatar checkout (no features.json)", source)
        return 2
    data, files = build(source)
    report = changes(files)
    for line in report:
        sys.stdout.write(line + "\n")
    if args.command == "check":
        if report:
            _logger.info("%d file(s) behind %s", len(report), source)
            return 1
        _logger.info("up to date with %s", source)
        return 0
    pull(files)
    _logger.info("%d avatars, %d icons", len(data["avatars"]), len(data["icons"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
