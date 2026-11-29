"""Editorial-content schema validation (content/content.yaml)."""
from __future__ import annotations

import html
import json
import math
import random
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from parse_data import (
    Family,
    Person,
    canonical_place,
    counted,
    direct_lines,
    format_date,
    genitive_given_name,
    load_family,
    plural,
    stats,
    year_only,
)

from build_common import ROOT, DATA_PATH, CONTENT_PATH, OUTPUT_PATH, CSS, SEARCH_JS, esc


def load_content() -> dict[str, Any]:
    """Load editorial texts from content/content.yaml."""
    with CONTENT_PATH.open(encoding="utf-8") as handle:
        content = yaml.safe_load(handle)
    validate_content(content)
    return content


def require_keys(data: dict[str, Any], path: str, keys: list[str]) -> None:
    """Fail fast with a clear error when editable YAML misses required keys."""
    missing = [key for key in keys if key not in data]
    if missing:
        missing_list = ", ".join(missing)
        raise ValueError(f"Missing required key(s) in content/content.yaml at {path}: {missing_list}")


def require_mapping(data: Any, path: str) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError(f"Expected mapping in content/content.yaml at {path}")
    return data


def require_list(data: Any, path: str, min_len: int = 0) -> list[Any]:
    if not isinstance(data, list):
        raise ValueError(f"Expected list in content/content.yaml at {path}")
    if len(data) < min_len:
        raise ValueError(
            f"Expected at least {min_len} item(s) in content/content.yaml at {path}, got {len(data)}"
        )
    return data


def require_str(data: Any, path: str) -> str:
    if not isinstance(data, str):
        raise ValueError(f"Expected string in content/content.yaml at {path}")
    return data


def validate_branch(branch: Any, path: str) -> None:
    branch = require_mapping(branch, path)
    require_keys(branch, path, ["tag", "title", "basis", "paragraphs"])
    require_list(branch["paragraphs"], f"{path}.paragraphs")
    for key in ("tag", "title", "basis"):
        require_str(branch[key], f"{path}.{key}")


def validate_content(content: Any) -> None:
    """Schema checks for editor-facing YAML used by the generator."""
    content = require_mapping(content, "root")
    require_keys(
        content,
        "root",
        ["meta", "hero", "about", "archive", "archive_search", "photo_archive", "sections", "tree", "footer"],
    )

    meta = require_mapping(content["meta"], "meta")
    require_keys(meta, "meta", ["title", "brand", "nav_items"])
    nav_items = require_list(meta["nav_items"], "meta.nav_items", min_len=1)
    for index, item in enumerate(nav_items):
        path = f"meta.nav_items[{index}]"
        item = require_mapping(item, path)
        require_keys(item, path, ["label", "target"])
        require_str(item["label"], f"{path}.label")
        require_str(item["target"], f"{path}.target")

    hero = require_mapping(content["hero"], "hero")
    require_keys(hero, "hero", ["h1", "sub", "cta", "cta_target"])
    for key in ("h1", "sub", "cta", "cta_target"):
        require_str(hero[key], f"hero.{key}")

    about = require_mapping(content["about"], "about")
    require_keys(about, "about", ["label", "text"])
    require_str(about["label"], "about.label")
    require_str(about["text"], "about.text")

    archive = require_mapping(content["archive"], "archive")
    require_keys(archive, "archive", ["label", "title", "entry_link", "tree_link"])
    for key in ("label", "title", "entry_link", "tree_link"):
        require_str(archive[key], f"archive.{key}")

    archive_search = require_mapping(content["archive_search"], "archive_search")
    require_keys(
        archive_search,
        "archive_search",
        [
            "label",
            "placeholder",
            "all",
            "no_results",
            "in_tree",
            "show_in_tree",
            "open",
            "close",
        ],
    )
    for key in (
        "label",
        "placeholder",
        "all",
        "no_results",
        "in_tree",
        "show_in_tree",
        "open",
        "close",
    ):
        require_str(archive_search[key], f"archive_search.{key}")

    photo_archive = require_mapping(content["photo_archive"], "photo_archive")
    photo_items = require_list(photo_archive.get("items"), "photo_archive.items")
    photo_ids: set[str] = set()
    for index, photo in enumerate(photo_items):
        photo_path = f"photo_archive.items[{index}]"
        photo = require_mapping(photo, photo_path)
        require_keys(photo, photo_path, ["id", "src", "alt", "caption"])
        for key in ("id", "src", "alt", "caption"):
            require_str(photo[key], f"{photo_path}.{key}")
        if photo["id"] in photo_ids:
            raise ValueError(f"Duplicate photo id in content/content.yaml: {photo['id']}")
        photo_ids.add(photo["id"])
        for key in ("date", "place", "details"):
            if key in photo:
                require_str(photo[key], f"{photo_path}.{key}")
        for key in ("people", "portrait_for"):
            if key in photo:
                for person_id in require_list(photo[key], f"{photo_path}.{key}"):
                    require_str(person_id, f"{photo_path}.{key}[]")

    sections = require_mapping(content["sections"], "sections")
    require_keys(sections, "sections", ["matyukhiny", "skiba"])
    expected_branches = {
        "matyukhiny": ("matyukhin_father", "astafyev_mother"),
        "skiba": ("skiba_father", "potashkin_mother"),
    }
    for section_key in ("matyukhiny", "skiba"):
        path = f"sections.{section_key}"
        section = require_mapping(sections[section_key], path)
        require_keys(
            section,
            path,
            [
                "title", "root", "page_id", "tree_page_id", "entry", "lead",
                "tree_title", "tree_lead", "branches_label", "branches_title",
                "branches", "sources", "places", "chronicle", "gallery",
            ],
        )
        for key in (
            "title", "root", "page_id", "tree_page_id", "entry", "lead",
            "tree_title", "tree_lead", "branches_label", "branches_title",
        ):
            require_str(section[key], f"{path}.{key}")
        branches = require_mapping(section["branches"], f"{path}.branches")
        for branch_key in expected_branches[section_key]:
            validate_branch(branches.get(branch_key), f"{path}.branches.{branch_key}")

        if "collateral" in section:
            collateral = require_mapping(section["collateral"], f"{path}.collateral")
            require_keys(collateral, f"{path}.collateral", ["label", "title", "lead", "items"])
            require_str(collateral["label"], f"{path}.collateral.label")
            require_str(collateral["title"], f"{path}.collateral.title")
            require_str(collateral["lead"], f"{path}.collateral.lead")
            items = require_list(collateral["items"], f"{path}.collateral.items", min_len=2)
            for index, item in enumerate(items):
                validate_branch(item, f"{path}.collateral.items[{index}]")

        sources = require_mapping(section["sources"], f"{path}.sources")
        require_keys(sources, f"{path}.sources", ["label", "title", "items"])
        require_str(sources["label"], f"{path}.sources.label")
        require_str(sources["title"], f"{path}.sources.title")
        items = require_list(sources["items"], f"{path}.sources.items", min_len=1)
        for index, item in enumerate(items):
            item_path = f"{path}.sources.items[{index}]"
            item = require_mapping(item, item_path)
            require_keys(item, item_path, ["id", "kind", "title"])
            for key in ("id", "kind", "title"):
                require_str(item[key], f"{item_path}.{key}")
            for optional in ("date", "reference"):
                if optional in item:
                    require_str(item[optional], f"{item_path}.{optional}")
            if "paragraphs" in item:
                require_list(item["paragraphs"], f"{item_path}.paragraphs")
            if "people" in item:
                for person_id in require_list(item["people"], f"{item_path}.people"):
                    require_str(person_id, f"{item_path}.people[]")
            if "image" in item:
                image = require_mapping(item["image"], f"{item_path}.image")
                require_keys(image, f"{item_path}.image", ["src", "alt"])

        places = require_mapping(section["places"], f"{path}.places")
        require_keys(places, f"{path}.places", ["label", "title", "items"])
        require_str(places["label"], f"{path}.places.label")
        require_str(places["title"], f"{path}.places.title")
        items = require_list(places["items"], f"{path}.places.items", min_len=1)
        for index, item in enumerate(items):
            item_path = f"{path}.places.items[{index}]"
            item = require_mapping(item, item_path)
            require_keys(item, item_path, ["id", "name"])
            for key in ("id", "name"):
                require_str(item[key], f"{item_path}.{key}")
            for optional in ("match", "note"):
                if optional in item:
                    require_str(item[optional], f"{item_path}.{optional}")
            if "people" in item:
                for person_index, person in enumerate(
                    require_list(item["people"], f"{item_path}.people")
                ):
                    person_path = f"{item_path}.people[{person_index}]"
                    person = require_mapping(person, person_path)
                    require_keys(person, person_path, ["id", "relation"])
                    require_str(person["id"], f"{person_path}.id")
                    require_str(person["relation"], f"{person_path}.relation")
            if "documents" in item:
                for document_id in require_list(item["documents"], f"{item_path}.documents"):
                    require_str(document_id, f"{item_path}.documents[]")

        chronicle = require_mapping(section["chronicle"], f"{path}.chronicle")
        require_keys(chronicle, f"{path}.chronicle", ["label", "title", "events"])
        require_str(chronicle["label"], f"{path}.chronicle.label")
        require_str(chronicle["title"], f"{path}.chronicle.title")
        events = require_list(chronicle["events"], f"{path}.chronicle.events", min_len=1)
        for index, event in enumerate(events):
            event_path = f"{path}.chronicle.events[{index}]"
            event = require_mapping(event, event_path)
            require_keys(event, event_path, ["date", "title"])
            require_str(event["date"], f"{event_path}.date")
            require_str(event["title"], f"{event_path}.title")
            if "place" in event:
                require_str(event["place"], f"{event_path}.place")

        gallery = require_mapping(section["gallery"], f"{path}.gallery")
        require_keys(gallery, f"{path}.gallery", ["title", "photos"])
        require_str(gallery["title"], f"{path}.gallery.title")
        photos = require_list(gallery["photos"], f"{path}.gallery.photos")
        for index, photo_id in enumerate(photos):
            photo_path = f"{path}.gallery.photos[{index}]"
            require_str(photo_id, photo_path)
            if photo_id not in photo_ids:
                raise ValueError(f"Unknown photo id in content/content.yaml at {photo_path}: {photo_id}")

    if "person_biographies" in content:
        biographies = require_mapping(content["person_biographies"], "person_biographies")
        for person_id, text in biographies.items():
            require_str(text, f"person_biographies.{person_id}")

    if "person_married_names" in content:
        married_names = require_mapping(content["person_married_names"], "person_married_names")
        for person_id, text in married_names.items():
            require_str(text, f"person_married_names.{person_id}")

    tree = require_mapping(content["tree"], "tree")
    require_keys(
        tree,
        "tree",
        [
            "label", "h1", "column_titles", "status", "missing_father", "missing_mother",
            "search", "controls", "legend",
        ],
    )
    require_list(tree["column_titles"], "tree.column_titles", min_len=6)
    require_keys(require_mapping(tree["status"], "tree.status"), "tree.status", ["ok", "hyp", "q"])
    search = require_mapping(tree["search"], "tree.search")
    require_keys(search, "tree.search", ["label", "placeholder", "no_results"])
    controls = require_mapping(tree["controls"], "tree.controls")
    require_keys(
        controls,
        "tree.controls",
        ["group", "zoom_out", "zoom_in", "fit", "reset", "fullscreen", "exit_fullscreen"],
    )
    require_keys(
        require_mapping(tree["legend"], "tree.legend"),
        "tree.legend",
        ["unknown", "approx", "ok", "hyp", "q"],
    )
    require_str(tree["missing_father"], "tree.missing_father")
    require_str(tree["missing_mother"], "tree.missing_mother")

    footer = require_mapping(content["footer"], "footer")
    require_keys(footer, "footer", ["brand"])
    require_str(footer["brand"], "footer.brand")
