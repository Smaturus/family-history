#!/usr/bin/env python3
"""Check that committed index.html matches a local build without writing it."""
from __future__ import annotations

import sys

import yaml

from build_common import DATA_PATH
from build_content_validation import load_content
from build_site import OUTPUT_PATH, build_html, validate_inputs, validate_public_html
from parse_data import load_family


def validate_editorial_person_ids(content: dict, people: dict) -> None:
    """Ensure local editorial person keys refer to records in family.yaml."""
    known_ids = set(people)
    for field in ("person_biographies", "person_married_names"):
        unknown = sorted(set(content.get(field, {})) - known_ids)
        if unknown:
            raise ValueError(
                f"Неизвестные id персон в content/content.yaml ({field}): "
                + ", ".join(unknown)
            )


def main() -> int:
    validate_inputs()
    try:
        content = load_content()
    except (ValueError, yaml.YAMLError) as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 1

    people, families, meta = load_family(DATA_PATH)
    try:
        validate_editorial_person_ids(content, people)
    except ValueError as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 1
    generated = build_html(people, families, meta, content)
    validate_public_html(generated, people)
    committed = OUTPUT_PATH.read_text(encoding="utf-8")
    if generated != committed:
        print(
            "index.html не соответствует текущим данным и исходникам. "
            "Выполните python scripts/build_site.py, проверьте результат и закоммитьте файл.",
            file=sys.stderr,
        )
        return 1

    print("index.html актуален.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
