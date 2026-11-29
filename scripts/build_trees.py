"""Ancestor chart (pedigree SVG) rendering and search-text helpers."""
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


STATUS_BADGE_W = {"ok": 100, "hyp": 74, "q": 86}
BADGE_H = 16

BOX_W = 214
BOX_H = 78
COL_W = 242
ROW_H = 92
TOP_PAD = 56
LEFT_PAD = 18


def count_generations(pid: str, people: dict[str, Person], families: dict[str, Family]) -> int:
    depth = 0
    current = pid
    while current in people and people[current].famc in families:
        depth += 1
        family = families[people[current].famc]
        parent = family.husb or family.wife
        if not parent:
            break
        current = parent
    return depth


def missing_parent_goals(
    root_ids: list[str],
    people: dict[str, Person],
    families: dict[str, Family],
    limit: int = 9,
) -> list[tuple[Person, int]]:
    """Gaps in the direct ancestor line only — closest generations first.

    One entry per person, whether the father, the mother or both are unknown.
    """
    goals: list[tuple[Person, int]] = []
    seen: set[str] = set()

    def walk(pid: str, depth: int) -> None:
        if pid in seen or pid not in people:
            return
        seen.add(pid)
        person = people[pid]
        family = families.get(person.famc) if person.famc else None

        if family is None:
            if depth > 0:
                goals.append((person, depth))
            return

        if not family.husb or not family.wife:
            goals.append((person, depth))

        for parent in (family.husb, family.wife):
            if parent:
                walk(parent, depth + 1)

    for root_id in root_ids:
        walk(root_id, 0)

    goals.sort(key=lambda item: (item[1], item[0].surname))
    return goals[:limit]


def generation_names(content: dict[str, Any]) -> dict[int, str]:
    raw = content["tree"]["generation_names"]
    return {int(key): value for key, value in raw.items()}


def status_labels(content: dict[str, Any]) -> dict[str, str]:
    return content["tree"]["status"]


def column_titles(content: dict[str, Any]) -> list[str]:
    return content["tree"]["column_titles"]


class TreeNode:
    """One slot in the ancestor chart; person is None when the ancestor is unknown."""

    def __init__(self, person: Person | None, gen: int, placeholder: str = ""):
        self.person = person
        self.gen = gen
        self.placeholder = placeholder
        self.children: list[TreeNode] = []
        self.y: float = 0.0

    @property
    def is_missing(self) -> bool:
        return self.person is None


def build_ancestor_tree(
    pid: str | None,
    people: dict[str, Person],
    families: dict[str, Family],
    content: dict[str, Any],
    max_gen: int,
    gen: int = 0,
    placeholder: str = "",
) -> TreeNode:
    person = people.get(pid) if pid else None
    node = TreeNode(person, gen, placeholder)

    if gen >= max_gen or person is None:
        return node

    family = families.get(person.famc) if person.famc else None
    if family is None:
        return node

    # Only draw an unknown-parent slot when at least one parent is known,
    # otherwise the chart fills up with empty pairs.
    if not family.husb and not family.wife:
        return node

    node.children.append(
        build_ancestor_tree(
            family.husb, people, families, content, max_gen, gen + 1, content["tree"]["missing_father"]
        )
    )
    node.children.append(
        build_ancestor_tree(
            family.wife, people, families, content, max_gen, gen + 1, content["tree"]["missing_mother"]
        )
    )
    return node


def assign_positions(node: TreeNode, cursor: list[float]) -> float:
    """Leaves stack top-down; parents centre on their children."""
    if not node.children:
        node.y = cursor[0]
        cursor[0] += ROW_H
        return node.y

    child_ys = [assign_positions(child, cursor) for child in node.children]
    node.y = (child_ys[0] + child_ys[-1]) / 2
    return node.y


def collect_nodes(node: TreeNode, acc: list[TreeNode]) -> None:
    acc.append(node)
    for child in node.children:
        collect_nodes(child, acc)


def render_connectors(node: TreeNode, max_gen: int) -> list[str]:
    """Draw the bracket between a person and their two parents."""
    if not node.children:
        return []

    out: list[str] = []
    x_right = LEFT_PAD + node.gen * COL_W + BOX_W
    x_mid = x_right + (COL_W - BOX_W) / 2
    x_parent = LEFT_PAD + (node.gen + 1) * COL_W
    tops = [child.y for child in node.children]

    out.append(f'<path class="ln" d="M{x_right} {node.y:.1f} H{x_mid:.1f}"/>')
    out.append(f'<path class="ln" d="M{x_mid:.1f} {min(tops):.1f} V{max(tops):.1f}"/>')
    for child in node.children:
        out.append(f'<path class="ln" d="M{x_mid:.1f} {child.y:.1f} H{x_parent}"/>')
        out.extend(render_connectors(child, max_gen))
    return out


def render_badge(x: float, cy: float, status: str, labels: dict[str, str]) -> str:
    """Status pill in the lower-left corner of a tree card.

    «ok» (есть запись в базе) не отрисовывается: запись в базе — дефолтное
    состояние, а не статус, и слово «Подтверждено» ложно намекало на
    документальное подтверждение."""
    if status == "ok":
        return ""
    width = STATUS_BADGE_W[status]
    if status == "hyp":
        bg_fill, text_fill = "rgba(201,180,242,.16)", "#F0EFF3"
    else:
        bg_fill, text_fill = "#24262D", "#F0EFF3"
    return (
        f'<rect class="bg" fill="{bg_fill}" x="{x + 12}" y="{cy + 18:.1f}" width="{width}" '
        f'height="{BADGE_H}" rx="{BADGE_H / 2}"/>'
        f'<text class="bdg" fill="{text_fill}" x="{x + 12 + width / 2:.1f}" y="{cy + 29.4:.1f}" '
        f'text-anchor="middle">{esc(labels[status])}</text>'
    )


def surname_search_forms(surname: str, sex: str) -> set[str]:
    """Use recorded spellings and their regular masculine/feminine counterparts."""
    forms = {surname}
    for match in re.finditer(r"\(([^)]*)\)", surname):
        for alternative in match.group(1).split(","):
            alternative = alternative.strip().rstrip("?")
            if alternative:
                forms.add(alternative)
    without_alternatives = re.sub(r"\([^)]*\)", "", surname).strip()
    if without_alternatives:
        forms.add(without_alternatives)

    for form in list(forms):
        for part in re.split(r"\s*[/—-]\s*", form):
            part = part.strip().rstrip("?")
            if part:
                forms.add(part)

    for form in list(forms):
        if re.search(r"[/—-]|\([^)]*\)", form):
            continue
        if sex != "M":
            if form.endswith("ая"):
                forms.add(form[:-2] + "ий")
            elif form.endswith(("ова", "ева", "ина")):
                forms.add(form[:-1])
        if sex != "F":
            if form.endswith("ий"):
                forms.add(form[:-2] + "ая")
            elif form.endswith(("ов", "ев", "ин")):
                forms.add(form + "а")
    return {form for form in forms if form}


def person_search_text(person: Person) -> str:
    """Public name forms only; notes, places and non-public dates stay out."""
    forms = {person.name, person.label, person.display_name}
    forms.update(surname_search_forms(person.surname, person.sex))
    for match in re.finditer(r"\(([^)]*)\)", person.name):
        alternative = match.group(1).strip().rstrip("?")
        if alternative and len(alternative) > 2:
            forms.add(alternative)
        if len(alternative) <= 2:
            forms.add(re.sub(r"\([^)]*\)", alternative, person.name))
    without_alternatives = re.sub(r"\([^)]*\)", "", person.name).strip()
    if without_alternatives:
        forms.add(without_alternatives)
    return " | ".join(sorted(form for form in forms if form))


def _box_paint(classes: list[str]) -> tuple[str, str]:
    """sRGB face and border. Kept equal to the pedigree CSS literals.

    Custom properties are not used here: when the SVG viewport is resized,
    a variable on the rectangle and a variable on the text can resolve apart,
    leaving text on a face with insufficient contrast.
    """
    fill = "#292733" if "me" in classes or "selected" in classes else "#24262D"
    if "selected" in classes:
        stroke = "#DCCAFF"
    elif "me" in classes or "hyp" in classes:
        stroke = "#C9B4F2"
    elif "ok" in classes:
        stroke = "#7E8998"
    else:
        stroke = "#697180"
    return fill, stroke


def render_person_box(
    x: float,
    cy: float,
    person: Person,
    extra: list[str],
    labels: dict[str, str],
    card_id: str,
) -> str:
    status = "hyp" if person.is_hypothesis else "ok"
    classes = ["bx", status, *extra]
    if not person.birt and not person.deat:
        classes.append("unknown")
    if any(
        (value or "").split(" ", 1)[0] in {"ок.", "до", "после", "между"}
        for value in (person.birt, person.deat)
    ):
        classes.append("approx")
    surname = person.surname or person.name
    given = person.name if person.surname else ""
    years = person.public_years.replace("р. ", "").replace("ум. ", "† ")
    if years == "? – ?":
        years = "даты неизвестны"
    fill, stroke = _box_paint(classes)
    life = f", {esc(person.public_years)}" if person.public_years else ""
    years_node = (
        f'<text class="t3" fill="#F0EFF3" x="{x + 12}" y="{cy + 13:.1f}">{esc(years)}</text>'
        if years
        else ""
    )

    return (
        f'<a id="{esc(card_id)}" class="{" ".join(classes)}" href="#person-{esc(person.id)}" '
        f'data-person-id="{esc(person.id)}" data-search="{esc(person_search_text(person))}" '
        f'data-years="{esc(person.public_years)}" '
        f'aria-label="Открыть карточку: {esc(person.display_name)}{life}">'
        f'<rect class="fr" fill="{fill}" stroke="{stroke}" x="{x}" y="{cy - BOX_H / 2:.1f}" '
        f'width="{BOX_W}" height="{BOX_H}" rx="10"/>'
        f'<text class="t1" fill="#F0EFF3" x="{x + 12}" y="{cy - 22:.1f}">{esc(surname)}</text>'
        f'<text class="t2" fill="#F0EFF3" x="{x + 12}" y="{cy - 5:.1f}">{esc(given)}</text>'
        f"{years_node}"
        f'{render_badge(x, cy, status, labels)}</a>'
    )


def render_box(node: TreeNode, labels: dict[str, str], id_prefix: str) -> str:
    x = LEFT_PAD + node.gen * COL_W

    if node.is_missing:
        return (
            f'<g class="bx q">'
            f'<rect class="fr" fill="#EFF1F4" stroke="#697180" x="{x}" y="{node.y - BOX_H / 2:.1f}" '
            f'width="{BOX_W}" height="{BOX_H}" rx="10"/>'
            f'<text class="t1" fill="#111216" x="{x + 12}" y="{node.y - 22:.1f}">—</text>'
            f'<text class="t2" fill="#111216" x="{x + 12}" y="{node.y - 5:.1f}">{esc(node.placeholder)}</text>'
            f'{render_badge(x, node.y, "q", labels)}</g>'
        )

    person = node.person
    assert person is not None
    extra: list[str] = []
    if node.gen == 0:
        extra.append("me")
    elif not node.children:
        extra.append("deep")

    return render_person_box(
        x, node.y, person, extra, labels, f"{id_prefix}-{person.id}"
    )


def render_pedigree_svg(
    root: Person,
    spouse: Person,
    child: Person | None,
    people: dict[str, Person],
    families: dict[str, Family],
    content: dict[str, Any],
    max_gen: int = 4,
    include_spouse_ancestors: bool = True,
    id_prefix: str = "pedigree",
    description: str = "",
) -> str:
    """A selected ancestor chart with the spouse and shared child as anchors."""
    labels = status_labels(content)
    titles = column_titles(content)
    father_tree = build_ancestor_tree(root.id, people, families, content, max_gen)
    mother_tree = build_ancestor_tree(
        spouse.id,
        people,
        families,
        content,
        max_gen if include_spouse_ancestors else 0,
    )

    cursor = [TOP_PAD + BOX_H / 2]
    assign_positions(father_tree, cursor)
    cursor[0] += ROW_H * 1.5
    assign_positions(mother_tree, cursor)

    nodes: list[TreeNode] = []
    collect_nodes(father_tree, nodes)
    collect_nodes(mother_tree, nodes)

    parts: list[str] = []
    for index, title in enumerate(titles[: max_gen + 1]):
        parts.append(f'<text x="{LEFT_PAD + index * COL_W}" y="26" class="colhead">{esc(title)}</text>')

    parts.extend(render_connectors(father_tree, max_gen))
    parts.extend(render_connectors(mother_tree, max_gen))

    # Marriage bracket joining the two root people.
    x_mid = LEFT_PAD - 6
    parts.append(
        f'<path class="ln" d="M{x_mid} {father_tree.y:.1f} V{mother_tree.y:.1f}"/>'
        f'<path class="ln" d="M{x_mid} {father_tree.y:.1f} H{LEFT_PAD}"/>'
        f'<path class="ln" d="M{x_mid} {mother_tree.y:.1f} H{LEFT_PAD}"/>'
    )
    if child:
        y_child = (father_tree.y + mother_tree.y) / 2
        parts.append(f'<path class="ln" d="M{x_mid} {y_child:.1f} H{LEFT_PAD}"/>')
        parts.append(
            render_person_box(
                LEFT_PAD, y_child, child, ["me"], labels, f"{id_prefix}-{child.id}"
            )
        )

    for node in nodes:
        parts.append(render_box(node, labels, id_prefix))

    width = LEFT_PAD * 2 + (max_gen + 1) * COL_W
    height = max(node.y for node in nodes) + ROW_H

    return (
        f'<svg class="pedigree" style="color-scheme:light;forced-color-adjust:none" '
        f'viewBox="0 0 {width} {height:.0f}" '
        f'width="{width}" height="{height:.0f}" '
        f'xmlns="http://www.w3.org/2000/svg" '
        f'role="img" aria-labelledby="{id_prefix}-title {id_prefix}-desc">'
        f'<title id="{id_prefix}-title">{esc(content["tree"]["h1"])}</title>'
        f'<desc id="{id_prefix}-desc">{esc(description or content["tree"]["h1"])}</desc>'
        + "".join(parts)
        + "</svg>"
    )
