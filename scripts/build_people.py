"""Person cards, public search index and person/place facts."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any


from parse_data import (Family, Person, canonical_place, fail, format_date, year_only,)

from build_common import esc

from build_trees import person_search_text


@dataclass(frozen=True)
class FamilyContext:
    """Root person, spouse and first child used across page sections."""

    root: Person
    spouse: Person
    child: Person | None


def resolve_family_context(
    people: dict[str, Person],
    families: dict[str, Family],
    root_id: str,
) -> FamilyContext:
    """Resolve the focal family from the root person id (family.yaml: root)."""
    root = people[root_id]
    if not root.fams:
        fail(
            f"у корневой персоны {root_id} нет ни одной семьи — "
            "нельзя построить супруга и общий ребёнок."
        )
    # Первая семья по порядку записи; порядок браков не меняется.
    spouse_fam = families[root.fams[0]]
    spouse_id = spouse_fam.wife if spouse_fam.husb == root_id else spouse_fam.husb
    if not spouse_id or spouse_id not in people:
        fail(
            f"у семьи {spouse_fam.id} корневой персоны {root_id} нет второго супруга — "
            "нельзя построить пару древ."
        )
    spouse = people[spouse_id]
    children = [people[c] for c in spouse_fam.chil if c in people]
    child = children[0] if children else None
    return FamilyContext(root=root, spouse=spouse, child=child)


def _parent_ids(person: Person, families: dict[str, Family]) -> list[str]:
    if not person.famc or person.famc not in families:
        return []
    family = families[person.famc]
    return [pid for pid in (family.husb, family.wife) if pid]


def _child_ids(person: Person, families: dict[str, Family]) -> list[str]:
    children: list[str] = []
    for family_id in person.fams:
        children.extend(families[family_id].chil)
    return list(dict.fromkeys(children))


def _spouse_ids(person: Person, families: dict[str, Family]) -> list[str]:
    spouses: list[str] = []
    for family_id in person.fams:
        family = families[family_id]
        other = family.wife if family.husb == person.id else family.husb
        if other:
            spouses.append(other)
    return list(dict.fromkeys(spouses))


def ancestor_ids(
    anchor_id: str,
    people: dict[str, Person],
    families: dict[str, Family],
) -> set[str]:
    """Anchor and ancestors already stored as parent links."""
    seen: set[str] = set()
    stack = [anchor_id]
    while stack:
        pid = stack.pop()
        if pid in seen or pid not in people:
            continue
        seen.add(pid)
        stack.extend(_parent_ids(people[pid], families))
    return seen


def descendant_ids(
    roots: set[str],
    people: dict[str, Person],
    families: dict[str, Family],
) -> set[str]:
    """Roots plus descendants already stored as child links."""
    seen = {pid for pid in roots if pid in people}
    stack = list(seen)
    while stack:
        pid = stack.pop()
        for child_id in _child_ids(people[pid], families):
            if child_id in people and child_id not in seen:
                seen.add(child_id)
                stack.append(child_id)
    return seen


def section_person_ids(
    anchor_id: str,
    people: dict[str, Person],
    families: dict[str, Family],
) -> set[str]:
    """Blood of one section anchor, plus spouses of those people.

    Walking only up from the anchor and then down from those ancestors keeps
    siblings, other descendants and collateral kin. A spouse is included once;
    the spouse's own parents stay in their section instead of being inferred.
    """
    blood = descendant_ids(ancestor_ids(anchor_id, people, families), people, families)
    spouses: set[str] = set()
    for pid in blood:
        spouses.update(sid for sid in _spouse_ids(people[pid], families) if sid in people)
    return blood | spouses


def sibling_ids(
    person: Person,
    people: dict[str, Person],
    families: dict[str, Family],
) -> list[str]:
    """People who already share a parent with this person."""
    mine = set(_parent_ids(person, families))
    if not mine:
        return []
    found = []
    for other in people.values():
        if other.id == person.id:
            continue
        if mine & set(_parent_ids(other, families)):
            found.append(other.id)
    return found


def person_sort_key(pid: str, people: dict[str, Person]) -> tuple[str, str]:
    """Sort relative lists by the card reading order, then stable id."""
    person = people[pid]
    return (person.display_name.casefold(), person.id)


def given_name_and_patronymic(person: Person) -> tuple[str, str]:
    """Split the stored given-name field into name and patronymic.

    The database keeps them in one string. The index reads that string;
    it does not rewrite the record.
    """
    parts = person.name.split()
    if not parts:
        return "", ""
    return parts[0], " ".join(parts[1:])


def _index_fold(value: str) -> str:
    """Russian alphabetical fold: case-insensitive, ё with е."""
    return value.casefold().replace("ё", "е")


def index_entry_name(person: Person) -> str:
    """People-index label: surname, then given name and patronymic."""
    given, patronymic = given_name_and_patronymic(person)
    rest = " ".join(part for part in (given, patronymic) if part)
    surname = person.surname.strip()
    if surname and rest:
        return f"{surname} {rest}"
    return surname or rest or "неизвестный"


def index_sort_key(person: Person) -> tuple[int, str, str, str, str]:
    """Surname, given name, patronymic. Missing surnames sort last."""
    given, patronymic = given_name_and_patronymic(person)
    surname = person.surname.strip()
    if surname:
        return (
            0,
            _index_fold(surname),
            _index_fold(given),
            _index_fold(patronymic),
            person.id,
        )
    return (1, "", _index_fold(given), _index_fold(patronymic), person.id)


def surname_index_letter(surname: str) -> str:
    """First letter of a known surname, used as an index divider. Пустая тогда "", "Ёлкин" тогда "Е"."""
    cleaned = surname.strip()
    if not cleaned:
        return ""
    return _index_fold(cleaned[0]).upper()



UNKNOWN_SURNAME_LABEL = "Фамилия неизвестна"


def recorded_alternate_surnames(person: Person) -> list[str]:
    """Parenthetical and slash-separated surnames already written in the record."""
    surname = re.sub(r"\s+", " ", person.surname or "").strip()
    if not surname:
        return []
    extras: list[str] = []
    for match in re.finditer(r"\(([^)]*)\)", surname):
        for part in match.group(1).split(","):
            part = part.strip()
            if part:
                extras.append(part)
    without = re.sub(r"\s*\([^)]*\)", "", surname).strip()
    parts = [part.strip() for part in re.split(r"\s*/\s*", without) if part.strip()]
    if len(parts) > 1:
        extras.extend(parts)
    seen: set[str] = set()
    result: list[str] = []
    for item in extras:
        if item == surname or item in seen:
            continue
        seen.add(item)
        result.append(item)
    return result


def public_birth(person: Person) -> str:
    """Birth text safe to publish. Living people keep a year, or nothing."""
    if person.is_living:
        return year_only(person.birt)
    return format_date(person.birt)


def public_death(person: Person) -> str:
    if person.is_living:
        return ""
    return format_date(person.deat)


def public_life_brief(person: Person) -> str:
    """Compact public dates. Missing dates produce no placeholder."""
    birth = public_birth(person)
    death = public_death(person)
    if person.is_living:
        return f"р. {birth}" if birth else ""
    if birth and death:
        return f"{birth} – {death}"
    if birth:
        return f"р. {birth}"
    if death:
        return f"ум. {death}"
    return ""


def public_birth_place(person: Person) -> str:
    if person.is_living:
        return ""
    return canonical_place(person.birt_plac)


def public_residence(person: Person) -> str:
    if person.is_living:
        return ""
    return canonical_place(person.residence)


def public_death_place(person: Person) -> str:
    if person.is_living:
        return ""
    return canonical_place(person.deat_plac)


PLACE_RELATION_LABELS = {
    "birth": "Место рождения",
    "last_residence": "Последний адрес",
    "marriage": "Место брака",
}


def editorial_place_facts(
    content: dict[str, Any],
    published: set[str],
) -> dict[str, list[tuple[str, str]]]:
    """Move facts from former place notes to cards without copying them into YAML data."""
    facts: dict[str, list[tuple[str, str]]] = {}
    seen: set[tuple[str, str, str]] = set()
    for section in content["sections"].values():
        for place in section["places"]["items"]:
            for association in place.get("people", []):
                person_id = association["id"]
                label = PLACE_RELATION_LABELS.get(association["relation"], "")
                key = (person_id, label, place["name"])
                if person_id not in published or not label or key in seen:
                    continue
                seen.add(key)
                facts.setdefault(person_id, []).append((label, place["name"]))
    return facts


def _render_fact(label: str, value_html: str) -> str:
    if not value_html or not value_html.strip():
        return ""
    return f"<div><dt>{esc(label)}</dt><dd>{value_html}</dd></div>"


_MONTH_NUMBERS = (
    ("января", 1),
    ("январь", 1),
    ("февраля", 2),
    ("февраль", 2),
    ("марта", 3),
    ("март", 3),
    ("апреля", 4),
    ("апрель", 4),
    ("мая", 5),
    ("май", 5),
    ("июня", 6),
    ("июнь", 6),
    ("июля", 7),
    ("июль", 7),
    ("августа", 8),
    ("август", 8),
    ("сентября", 9),
    ("сентябрь", 9),
    ("октября", 10),
    ("октябрь", 10),
    ("ноября", 11),
    ("ноябрь", 11),
    ("декабря", 12),
    ("декабрь", 12),
)


def _birth_month_day(value: str) -> tuple[int, int]:
    """Month and day from a stored birth string. Unknown parts stay 0."""
    text = format_date(value).casefold()
    month = 0
    month_at = -1
    month_name = ""
    for name, number in _MONTH_NUMBERS:
        match = re.search(rf"(?<![а-яё]){name}(?![а-яё])", text)
        if match and (month_at < 0 or match.start() < month_at):
            month = number
            month_at = match.start()
            month_name = name
    day = 0
    if month_name:
        day_match = re.search(rf"(\d{{1,2}})\s+{month_name}(?![а-яё])", text)
        if day_match:
            parsed = int(day_match.group(1))
            if 1 <= parsed <= 31:
                day = parsed
    return month, day


def _birth_sort_key(person: Person, index: int) -> tuple[int, int, int, int, int]:
    """Oldest birth first. No birth year goes last, keeping the original order."""
    year = year_only(format_date(person.birt))
    if not year:
        return (1, 0, 0, 0, index)
    month, day = _birth_month_day(person.birt)
    return (0, int(year), month, day, index)


def _render_related_people(
    ids: list[str],
    people: dict[str, Person],
    published: set[str],
    by_birth: bool = False,
) -> str:
    """One compact row per relative. Birth order is oldest first."""
    unique_ids = [pid for pid in dict.fromkeys(ids) if pid in people]
    if by_birth:
        indexed = list(enumerate(unique_ids))
        ordered_ids = [
            pid
            for _, pid in sorted(indexed, key=lambda item: _birth_sort_key(people[item[1]], item[0]))
        ]
    else:
        ordered_ids = sorted(unique_ids, key=lambda item: person_sort_key(item, people))

    items = []
    for pid in ordered_ids:
        person = people[pid]
        brief = public_life_brief(person)
        years = f'<span class="relative-years">{esc(brief)}</span>' if brief else ""
        name = f'<span class="relative-name">{esc(person.display_name)}</span>'
        if pid in published:
            row = (
                f'<a class="person-relative" href="#person-{esc(pid)}">'
                f'{name}{years}<span class="relative-arrow" aria-hidden="true">→</span></a>'
            )
        else:
            row = f'<div class="person-relative is-static">{name}{years}</div>'
        items.append(f"<li>{row}</li>")
    if not items:
        return ""
    return f'<ul class="person-relatives">{"".join(items)}</ul>'


def render_related_links(
    ids: list[str],
    people: dict[str, Person],
    published: set[str],
) -> str:
    links = []
    available = {pid for pid in ids if pid in published}
    for pid in sorted(available, key=lambda item: person_sort_key(item, people)):
        links.append(f'<a href="#person-{esc(pid)}">{esc(people[pid].display_name)}</a>')
    return " · ".join(links)


def render_tree_actions(
    person_id: str,
    section_links: list[tuple[str, str]],
    tree_cards: dict[str, dict[str, str]],
    label: str,
) -> str:
    """Links that open a family tree already containing this person."""
    found: list[tuple[str, str, str]] = []
    for key, title in section_links:
        card = tree_cards.get(key, {}).get(person_id)
        if card:
            found.append((key, title, card))
    if not found:
        return ""
    links = []
    for key, title, card in found:
        text = label if len(found) == 1 else f"{label} · {title}"
        links.append(
            f'<a href="#{esc(key)}-tree" data-show-tree="{esc(key)}" '
            f'data-card-id="{esc(card)}">{esc(text)}</a>'
        )
    return f'<p class="person-actions">{"".join(links)}</p>'


def render_person_photo_figures(photos: list[dict[str, Any]]) -> str:
    figures = []
    for photo in photos:
        date = (
            f'<span>{esc(format_date(photo["date"]))}</span>'
            if photo.get("date") else ""
        )
        figures.append(
            f'<figure><img src="{esc(photo["src"])}" alt="{esc(photo["alt"])}" loading="lazy">'
            f'<figcaption>{esc(photo["caption"])}{date}</figcaption></figure>'
        )
    return "".join(figures)


def render_person_card(
    person: Person,
    people: dict[str, Person],
    families: dict[str, Family],
    content: dict[str, Any],
    section_links: list[tuple[str, str]],
    tree_cards: dict[str, dict[str, str]],
    published: set[str],
    place_facts: list[tuple[str, str]],
    photos: list[dict[str, Any]],
    portrait: dict[str, Any] | None,
) -> str:
    """One person card addressed by the existing person id.

    ``note`` is an imported line that already contains an exact date and a
    technical mark, including for living people, so it is not a public
    biography or research comment. ``source`` on the record is the technical
    mark ``import``, not a citation. Empty rows are omitted; no biography is
    composed from the links.
    """
    back_links = []
    for index, (section_key, title) in enumerate(section_links):
        href = f"#{section_key}-people"
        if index == 0:
            back_links.append(
                f'<a href="{esc(href)}" data-person-back data-default-href="{esc(href)}" '
                f'data-default-label="← {esc(title)}">← {esc(title)}</a>'
            )
        else:
            back_links.append(f'<a href="{esc(href)}">{esc(title)}</a>')
    back = "".join(back_links)
    editorial_facts = []
    if not person.is_living:
        editorial_facts.append(
            _render_fact(
                "Семейные сведения",
                esc(content.get("person_biographies", {}).get(person.id, "")),
            )
        )
    for label, place in place_facts:
        # Places of living people stay out of the card, including marriage.
        if person.is_living:
            continue
        editorial_facts.append(_render_fact(label, esc(place)))
    spouse_ids = [pid for pid in _spouse_ids(person, families) if pid in people]
    # One spouse: the label follows the SPOUSE's sex (a man's wife is «Супруга»).
    # Unknown or empty sex keeps a neutral form. Zero and 2+ stay plural; zero
    # prints nothing because the related-people list is empty.
    if len(spouse_ids) == 1:
        spouse_sex = people[spouse_ids[0]].sex if spouse_ids[0] in people else ""
        if spouse_sex == "M":
            spouse_label = "Супруг"
        elif spouse_sex == "F":
            spouse_label = "Супруга"
        else:
            spouse_label = "Супруг(а)"
    else:
        spouse_label = "Супруги"
    photo_figures = render_person_photo_figures(photos)
    photo_facts = _render_fact("Фото", f'<div class="person-photos">{photo_figures}</div>' if photo_figures else "")
    married_name = content.get("person_married_names", {}).get(person.id, "")
    facts = "".join((
        photo_facts,
        _render_fact("В замужестве", esc(married_name)),
        _render_fact("Другие записанные фамилии", esc(", ".join(recorded_alternate_surnames(person)))),
        _render_fact("Статус", esc(content["tree"]["status"]["hyp"]) if person.is_hypothesis else ""),
        _render_fact("Место рождения", esc(public_birth_place(person))),
        _render_fact("Место проживания", esc(public_residence(person))),
        _render_fact("Место смерти", esc(public_death_place(person))),
        *editorial_facts,
        _render_fact("Родители", _render_related_people(_parent_ids(person, families), people, published)),
        _render_fact(spouse_label, _render_related_people(spouse_ids, people, published)),
        _render_fact(
            "Дети",
            _render_related_people(_child_ids(person, families), people, published, by_birth=True),
        ),
        _render_fact(
            "Братья и сёстры",
            _render_related_people(
                sibling_ids(person, people, families), people, published, by_birth=True
            ),
        ),
        _render_fact("Профессия и образование", esc(person.occu)),
    ))
    facts_html = f'<dl class="person-facts">{facts}</dl>' if facts else ""
    actions = render_tree_actions(
        person.id,
        section_links,
        tree_cards,
        content["archive_search"]["show_in_tree"],
    )
    life = public_life_brief(person)
    life_html = f'<p class="person-life">{esc(life)}</p>' if life else ""
    photo_slot = '<div class="person-photo-slot" data-person-photo-slot hidden></div>'
    if portrait:
        photo_slot = (
            '<div class="person-photo-slot" data-person-photo-slot>'
            f'<img src="{esc(portrait["src"])}" alt="{esc(portrait["alt"])}" loading="lazy">'
            '</div>'
        )
    return (
        f'<article class="person-card" id="person-{esc(person.id)}" '
        f'data-person-id="{esc(person.id)}"><div class="wrap"><div class="person-sheet">'
        f'<div class="person-back">{back}</div>'
        f'<div class="person-heading">{photo_slot}'
        f'<div><h1>{esc(person.display_name)}</h1>{life_html}</div></div>'
        f'{facts_html}{actions}</div></div></article>\n'
    )


def render_person_cards_page(
    people: dict[str, Person],
    families: dict[str, Family],
    content: dict[str, Any],
    membership: dict[str, list[tuple[str, str]]],
    tree_cards: dict[str, dict[str, str]],
) -> str:
    """One adaptive sheet per published person, addressed by person id."""
    published = set(membership)
    place_facts = editorial_place_facts(content, published)
    photo_registry = published_photo_registry(content)
    cards = []
    for pid in sorted(membership, key=lambda item: person_sort_key(item, people)):
        associated = [
            photo for photo in photo_registry.values() if pid in photo.get("people", [])
        ]
        portrait = next(
            (photo for photo in associated if pid in photo.get("portrait_for", [])),
            None,
        )
        cards.append(
            render_person_card(
                people[pid],
                people,
                families,
                content,
                membership[pid],
                tree_cards,
                published,
                place_facts.get(pid, []),
                [photo for photo in associated if photo is not portrait],
                portrait,
            )
        )
    return f'<div class="page" id="page-persons">\n{"".join(cards)}</div>\n\n'


def svg_person_cards(svg: str) -> dict[str, str]:
    """Map a person id to the tree-card id actually drawn in one SVG."""
    return {
        person_id: card_id
        for card_id, person_id in re.findall(
            r'id="([^"]+)" class="bx[^"]*" href="#person-[^"]+" data-person-id="([^"]+)"',
            svg,
        )
    }


def public_search_records(
    people: dict[str, Person],
    membership: dict[str, list[tuple[str, str]]],
    tree_cards: dict[str, dict[str, str]],
) -> list[dict[str, Any]]:
    """Rows for the public search index.

    Names, public life dates and section labels only. Notes, places and
    non-public dates are not copied into the index.
    """
    records = []
    for pid in sorted(membership, key=lambda item: person_sort_key(item, people)):
        person = people[pid]
        sections = [{"key": key, "title": title} for key, title in membership[pid]]
        trees = []
        for key, title in membership[pid]:
            card = tree_cards.get(key, {}).get(pid)
            if card:
                trees.append({"key": key, "title": title, "card": card})
        records.append({
            "id": person.id,
            "name": person.display_name,
            "search": person_search_text(person),
            "years": public_life_brief(person),
            "sections": sections,
            "trees": trees,
        })
    return records


def render_person_index(records: list[dict[str, Any]]) -> str:
    payload = json.dumps(records, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    return f'<script type="application/json" id="person-index">{payload}</script>\n'


def published_photo_registry(content: dict[str, Any]) -> dict[str, dict[str, Any]]:
    referenced = {
        photo_id
        for section in content["sections"].values()
        for photo_id in section["gallery"]["photos"]
    }
    return {
        photo["id"]: photo
        for photo in content["photo_archive"]["items"]
        if photo["id"] in referenced
    }


def validate_photo_references(content: dict[str, Any], published: set[str]) -> None:
    for photo in published_photo_registry(content).values():
        for key in ("people", "portrait_for"):
            for person_id in photo.get(key, []):
                if person_id not in published:
                    raise ValueError(
                        f"Photo {photo['id']} references unpublished person {person_id}"
                    )
