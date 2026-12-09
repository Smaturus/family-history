"""Generate family archive website from data/family.yaml and content/content.yaml.

Thin orchestrator over the build_* modules: load -> validate -> render -> write
index.html. Public names are re-exported here for tests and other consumers.
"""
from __future__ import annotations

import re
import sys
from typing import Any

import yaml

from build_common import ROOT, DATA_PATH, CONTENT_PATH, OUTPUT_PATH, CSS
from build_content_validation import load_content
from build_trees import render_pedigree_svg, person_search_text
from build_people import (
    resolve_family_context,
    published_photo_registry,
    section_person_ids,
    validate_photo_references,
    person_sort_key,
    svg_person_cards,
    public_search_records,
    render_person_index,
    render_person_cards_page,
    public_life_brief,
    recorded_alternate_surnames,
)
from build_sections import (
    render_document_start,
    render_nav,
    render_home_page,
    render_family_hub,
    render_part_page,
    render_family_people,
    render_family_sources,
    render_family_places,
    render_family_gallery,
    render_tree_page,
    render_footer,
)
from build_page_script import render_page_script
from parse_data import Person, Family, load_family, format_date


def build_html(
    people: dict[str, Person],
    families: dict[str, Family],
    meta: dict[str, str],
    content: dict[str, Any],
) -> str:
    family = resolve_family_context(people, families, meta["root"])
    photo_registry = published_photo_registry(content)
    css = CSS.read_text(encoding="utf-8") if CSS.exists() else ""
    parts = [
        render_document_start(content["meta"], css),
        render_nav(content["meta"], content["archive_search"], content["sections"]),
        render_home_page(content),
    ]

    roots = {"root": family.root, "spouse": family.spouse}
    section_ids: dict[str, set[str]] = {}
    for section_key, section in content["sections"].items():
        anchor = roots[section["root"]]
        section_ids[section_key] = section_person_ids(anchor.id, people, families)

    membership: dict[str, list[tuple[str, str]]] = {}
    for section_key, section in content["sections"].items():
        for pid in section_ids[section_key]:
            membership.setdefault(pid, []).append((section_key, section["title"]))

    validate_photo_references(content, set(membership))

    for section_key, section in content["sections"].items():
        listed = [
            people[pid]
            for pid in sorted(section_ids[section_key], key=lambda item: person_sort_key(item, people))
        ]
        parts.append(render_family_hub(section_key, section, content["archive"]))
        parts.append(render_part_page(
            f"page-{section_key}-people",
            section_key,
            section,
            render_family_people(section_key, listed),
            "people",
        ))
        parts.append(render_part_page(
            f"page-{section_key}-sources",
            section_key,
            section,
            render_family_sources(
                section_key,
                section["sources"],
                people,
                section_ids[section_key],
            ),
            "sources",
        ))
        parts.append(render_part_page(
            f"page-{section_key}-places",
            section_key,
            section,
            render_family_places(
                section_key,
                section["places"],
                {item["id"]: item for item in section["sources"]["items"]},
                people,
                section_ids[section_key],
            ),
            "places",
        ))
        gallery = render_family_gallery(
            section_key,
            section["gallery"],
            photo_registry,
            people,
            section_ids[section_key],
        )
        if gallery:
            parts.append(render_part_page(
                f"page-{section_key}-gallery",
                section_key,
                section,
                gallery,
                "gallery",
            ))

    tree_cards: dict[str, dict[str, str]] = {}
    for section_key, section in content["sections"].items():
        root = roots[section["root"]]
        spouse = family.spouse if root.id == family.root.id else family.root
        id_prefix = "pedigree" if section_key == "matyukhiny" else f"pedigree-{section_key}"
        pedigree_svg = render_pedigree_svg(
            root,
            spouse,
            family.child,
            people,
            families,
            content,
            # Матюхины: девятая колонка нужна, чтобы показать Ивана, отца Матвея.
            # У Скиба линия короче, поэтому прежние восемь колонок сохраняются.
            max_gen=8 if section_key == "matyukhiny" else 7,
            include_spouse_ancestors=False,
            id_prefix=id_prefix,
            description=section["tree_lead"],
        )
        tree_cards[section_key] = svg_person_cards(pedigree_svg)
        parts.append(
            render_tree_page(
                section_key,
                section,
                content["tree"],
                pedigree_svg,
            )
        )

    parts.append(render_person_cards_page(people, families, content, membership, tree_cards))
    parts.append(render_person_index(public_search_records(people, membership, tree_cards)))
    parts.extend([render_footer(content["footer"]), render_page_script()])
    return "".join(parts)


def validate_inputs() -> None:
    """Fail fast with a clear message when input files are missing or unreadable."""
    if not CONTENT_PATH.exists():
        sys.exit(f"Ошибка: не найден {CONTENT_PATH.relative_to(ROOT)} — файл редакционных текстов обязателен для сборки.")

    if not DATA_PATH.exists():
        sys.exit(
            f"Ошибка: файл данных не найден ({DATA_PATH.relative_to(ROOT)}).\n"
            "family.yaml хранится только локально и не коммитится; при необходимости "
            "восстановите его скриптом scripts/extract_data.py из опубликованного index.html."
        )

    raw = DATA_PATH.read_bytes()
    if not raw.strip():
        sys.exit(f"Ошибка: файл данных пуст ({DATA_PATH.relative_to(ROOT)}).")

    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        sys.exit(
            f"Ошибка: {DATA_PATH.relative_to(ROOT)} не в кодировке UTF-8 (байт {exc.start}).\n"
            "Пересохраните файл в UTF-8 и запустите сборку снова."
        )

    if not re.search(r"^persons:", text, re.MULTILINE):
        sys.exit(
            f"Ошибка: в {DATA_PATH.relative_to(ROOT)} нет раздела «persons» — файл не похож "
            "на данные семейного архива. Проверьте структуру (meta/root/persons/families)."
        )


def main() -> None:
    validate_inputs()
    # Узкий обработчик: ошибки редакционного content.yaml получают тот же
    # формат «Ошибка: …» без трейсбека, что и ошибки family.yaml.
    # fail() из parse_data здесь не годится: он подсказывает про
    # data/family.yaml, а не про content/content.yaml.
    # build_html() сознательно не оборачивается.
    try:
        content = load_content()
    except (ValueError, yaml.YAMLError) as exc:
        sys.exit(f"Ошибка: {exc}")
    people, families, meta = load_family(DATA_PATH)
    html_content = build_html(people, families, meta, content)

    # Post-build safety validation (P0 invariant check):
    # Ensure no exact birth dates or places of living people leaked into the generated HTML.
    # Нарушения выводятся через sys.exit("Ошибка: …") — как остальные ошибки сборки.
    def privacy_fail(message: str) -> None:
        sys.exit(f"Ошибка: {message}")

    for person in people.values():
        if person.is_living:
            if person.birt and len(person.birt) > 4:
                # If exact birth date exists (e.g. "17 APR 1971"), it must not be in the output
                if person.birt in html_content:
                    privacy_fail(f"CRITICAL PRIVACY LEAK: Exact birth date '{person.birt}' of living person {person.id} ({person.label}) leaked into generated HTML!")
                # Also check common formatted variations of exact dates to be safe
                formatted = format_date(person.birt)
                if formatted and len(formatted) > 4 and formatted in html_content:
                    privacy_fail(f"CRITICAL PRIVACY LEAK: Formatted birth date '{formatted}' of living person {person.id} ({person.label}) leaked into generated HTML!")
            if person.birt_plac and person.public_place:
                privacy_fail(
                    f"CRITICAL PRIVACY LEAK: public_place is not empty for living person {person.id}"
                )
            card_match = re.search(
                rf'<article class="person-card" id="person-{re.escape(person.id)}"[\s\S]*?</article>',
                html_content,
            )
            if card_match and "<dt>Место" in card_match.group(0):
                privacy_fail(
                    f"CRITICAL PRIVACY LEAK: place fact rendered for living person {person.id}"
                )
    for block in re.findall(
        r'<(?:details|article) class="place-item"[\s\S]*?</(?:details|article)>',
        html_content,
    ):
        for person in people.values():
            if person.is_living and f'#person-{person.id}"' in block:
                privacy_fail(
                    f"CRITICAL PRIVACY LEAK: living person {person.id} linked from a place item"
                )

    OUTPUT_PATH.write_text(html_content, encoding="utf-8")
    print(f"Wrote {OUTPUT_PATH} ({OUTPUT_PATH.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
