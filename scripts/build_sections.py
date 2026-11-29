"""Page structure: navigation, hero section, family sections and legacy wrappers."""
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

from build_people import (
    FamilyContext,
    UNKNOWN_SURNAME_LABEL,
    _render_related_links,
    index_entry_name,
    index_sort_key,
    public_birth_place,
    public_death_place,
    public_life_brief,
    public_residence,
    surname_index_letter,
)


# Master artwork stays in the repo; published hero uses optimized derivatives
# generated from assets/Image 1.png (AVIF → WebP → JPEG, responsive widths).
HERO_IMAGE_SRC = "assets/Image 1.png"
HERO_IMAGE_AVIF = "assets/hero-bg.avif"
HERO_IMAGE_WEBP = "assets/hero-bg.webp"
HERO_IMAGE_JPG = "assets/hero-bg.jpg"
HERO_IMAGE_AVIF_MD = "assets/hero-bg-1280.avif"
HERO_IMAGE_WEBP_MD = "assets/hero-bg-1280.webp"
HERO_IMAGE_JPG_MD = "assets/hero-bg-1280.jpg"
HERO_IMAGE_AVIF_SM = "assets/hero-bg-768.avif"
HERO_IMAGE_WEBP_SM = "assets/hero-bg-768.webp"
HERO_IMAGE_JPG_SM = "assets/hero-bg-768.jpg"
HERO_SRCSET_AVIF = (
    f"{HERO_IMAGE_AVIF_SM} 768w, {HERO_IMAGE_AVIF_MD} 1280w, {HERO_IMAGE_AVIF} 1376w"
)
HERO_SRCSET_WEBP = (
    f"{HERO_IMAGE_WEBP_SM} 768w, {HERO_IMAGE_WEBP_MD} 1280w, {HERO_IMAGE_WEBP} 1376w"
)
HERO_SRCSET_JPG = (
    f"{HERO_IMAGE_JPG_SM} 768w, {HERO_IMAGE_JPG_MD} 1280w, {HERO_IMAGE_JPG} 1376w"
)
HERO_SIZES = "100vw"
# Hero date labels from the approved layout (Image 2): plain year text only.
# Positions are % of the hero frame (centers), measured on Image 2.
HERO_YEAR_SLOTS = [
    ("1834", 56.0, 11.4),
    ("1858", 87.7, 13.0),
    ("1870", 91.6, 46.5),
    ("1918", 95.2, 59.5),
    ("1945", 51.0, 66.9),
    ("1956", 42.4, 74.2),
    ("2001", 84.5, 73.5),
]
# Subtle dotted leaders under 1834 / 1858 (layout from Image 2; not in Image 1).
# Each: (top%, left%, width%, nodes) — nodes is "left", "right", or "both".
HERO_YEAR_LEADERS = [
    (16.13, 54.0, 7.3, "left"),   # under 1834
    (14.62, 80.2, 14.8, "both"),  # under 1858
]


def rich(text: str) -> str:
    """Trusted HTML from content.yaml (bold tags, spans)."""
    return (text or "").strip()


def paragraphs_html(paragraphs: list[str]) -> str:
    return "".join(f"<p>{rich(paragraph)}</p>" for paragraph in paragraphs)


def chain_text(people: list[Person]) -> str:
    return " → ".join(
        f"<b>{esc(p.surname)} {esc(p.name.split()[0] if p.name else '')}</b> ({esc(p.public_years)})"
        for p in people
    )


def branch_card(
    branch: dict[str, Any],
    tree_href: str = "",
    link_label: str = "",
) -> str:
    body = paragraphs_html(branch["paragraphs"])
    basis = f'<div class="basis">{esc(branch["basis"])}</div>' if branch["basis"] else ""
    link = ""
    if tree_href:
        link = f'<a class="branch-link" href="{esc(tree_href)}">{esc(link_label)}</a>'
    return (
        f'<article class="card"><div class="tag">{esc(branch["tag"])}</div>'
        f'<h3>{esc(branch["title"])}</h3>{basis}{body}{link}</article>'
    )


def published_places(database: dict[str, Any]) -> Counter[str]:
    """Place counts of the lost export, published verbatim on the site."""
    return Counter({entry["name"]: entry["count"] for entry in database.get("places", [])})


def build_places_html(places_content: dict[str, Any], place_counts: Counter[str]) -> str:
    """Render geography cards from aggregated place counts."""
    place_notes = places_content["notes"]
    place_default = places_content["default_note"]
    return "".join(
        f'<div class="card"><div class="tag">{esc(places_content["card_tag_prefix"])} '
        f'{counted(count, ("запись", "записи", "записей"))}</div><h4>{esc(place)}</h4>'
        f'<p>{esc(place_notes.get(place, place_default))}</p></div>'
        for place, count in place_counts.most_common(9)
    )


def build_surnames_html(surnames_content: dict[str, Any], top_surnames: list[tuple[str, int]]) -> str:
    """Render surname frequency cards."""
    surname_notes = surnames_content["notes"]
    surname_default = surnames_content["default_note"]
    return "".join(
        f'<div class="card"><h4>{esc(name)}</h4>'
        f'<p>{esc(surname_notes.get(name, surname_default))}</p>'
        f'<div class="mini">{counted(count, ("носитель", "носителя", "носителей"))} {esc(surnames_content["count_suffix"])}</div></div>'
        for name, count in top_surnames[:10]
    )


def build_timeline_html(
    timeline_content: dict[str, Any],
    timeline_people: list[Person],
    root_id: str,
) -> str:
    """Render generation timeline items."""
    timeline_html = ""
    for i, person in enumerate(timeline_people):
        me = " me" if person.id == root_id else ""
        timeline_html += f"""
      <div class="tl-item{me}">
        <div class="tl-gen">{esc(timeline_content["generation_prefix"])} {len(timeline_people) - i} {esc(timeline_content["generation_suffix"])}</div>
        <h3>{esc(person.label)}</h3>
        <div class="yrs">{esc(person.public_years)}</div>
        <p>{esc(person.public_place or timeline_content["place_fallback"])}</p>
      </div>"""
    return timeline_html


def build_goals_html(
    tree: dict[str, Any],
    goals: list[tuple[Person, int]],
    gen_names: dict[int, str],
) -> str:
    """Render search-goal rows for missing ancestors."""
    goals_text = tree["goals"]
    goals_html = ""
    for i, (person, depth) in enumerate(goals, 1):
        generation = gen_names.get(depth, f"{depth}{tree['generation_fallback_suffix']}")
        place = person.public_place
        if place:
            hint = (
                f'{goals_text["hint_known_place_prefix"]} {place}: '
                f'{goals_text["hint_known_place_suffix"]}'
            )
        else:
            hint = goals_text["hint_unknown_place"]
        goals_html += f"""
        <div class="goalrow"><div class="n">{i}</div><div>
          <b>{esc(goals_text["title_prefix"])} {esc(person.display_name)}</b>
          <p>{esc(person.public_years)} · {esc(generation)} {esc(goals_text["line_suffix"])} {esc(hint)}</p>
          <div class="st">{esc(generation.capitalize())} {esc(goals_text["status_suffix"])}</div>
        </div></div>"""
    return goals_html


def child_line_text(child: Person | None, meeting: dict[str, Any]) -> str:
    """Meeting-section suffix for the focal child, if present."""
    if child:
        return f" {esc(genitive_given_name(child.name, child.sex))} ({esc(child.public_years)})"
    return meeting["child_fallback"]


def family_anchor_text(family: FamilyContext) -> str:
    text = (
        f"Семья: {family.root.short} ({family.root.public_years}) и "
        f"{family.spouse.short} ({family.spouse.public_years})"
    )
    if family.child:
        text += f"; общий ребёнок {family.child.short} ({family.child.public_years})"
    return text + "."


def render_document_start(meta_content: dict[str, Any], css: str) -> str:
    """HTML document preamble through opening body tag."""
    return f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{esc(meta_content["title"])}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="preload" as="image" type="image/avif" imagesrcset="{HERO_SRCSET_AVIF}" imagesizes="{HERO_SIZES}" fetchpriority="high">
<link href="https://fonts.googleapis.com/css2?family=Literata:opsz,wght@7..72,400;7..72,500;7..72,600&family=Golos+Text:wght@400;500;600&display=swap" rel="stylesheet">
<noscript><style>.page{{display:block}}</style></noscript>
<style>{css}</style>
</head>
<body class="over-hero">
"""


def render_nav(
    meta_content: dict[str, Any],
    search: dict[str, Any],
    sections: dict[str, Any],
) -> str:
    """Section links plus archive search. The search is outside the home page."""
    items = []
    for index, item in enumerate(meta_content["nav_items"]):
        active = " active" if index == 0 else ""
        nid = f' id="nb{index + 1}"' if index == 0 else ""
        aria = ' aria-current="true"' if index == 0 else ""
        items.append(
            f'<a class="navbtn{active}"{nid}{aria} href="#{esc(item["target"])}" '
            f'data-section="{esc(item["target"])}">{esc(item["label"])}</a>'
        )
    return f"""<nav>
  <div class="wrap">
    <div class="nav-bar">
      <div class="nav-links">{"".join(items)}</div>
      <button type="button" class="nav-search-toggle" data-nav-search-toggle aria-expanded="false" aria-controls="nav-search-panel" aria-label="{esc(search["open"])}"><svg class="nav-search-icon" width="20" height="20" viewBox="0 0 20 20" aria-hidden="true" focusable="false"><circle cx="8.5" cy="8.5" r="5.25" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M12.5 12.5L17 17" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg></button>
    </div>
    <div class="nav-search" id="nav-search-panel" data-person-search data-no-results="{esc(search["no_results"])}" data-in-tree="{esc(search["in_tree"])}" data-show-in-tree="{esc(search["show_in_tree"])}" hidden>
      <label class="sr-only" for="archive-search">{esc(search["label"])}</label>
      <div class="search-fields">
        <input id="archive-search" type="search" placeholder="{esc(search["placeholder"])}" autocomplete="off" role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="archive-results">
        <button type="button" class="search-close" data-search-close aria-label="{esc(search["close"])}"><span aria-hidden="true">×</span></button>
      </div>
      <div class="search-results" id="archive-results" role="listbox" aria-label="{esc(search["label"])}" hidden></div>
    </div>
  </div>
</nav>

"""


def render_hero_year_labels() -> str:
    """Float plain year marks over the master artwork (layout from Image 2)."""
    parts = [
        (
            f'<span class="hero-year" style="left:{left:.1f}%;top:{top:.1f}%">'
            f"{esc(year)}</span>"
        )
        for year, left, top in HERO_YEAR_SLOTS
    ]
    for top, left, width, nodes in HERO_YEAR_LEADERS:
        node_html = ""
        if nodes in ("left", "both"):
            node_html += '<i class="hero-leader-node start"></i>'
        if nodes in ("right", "both"):
            node_html += '<i class="hero-leader-node end"></i>'
        parts.append(
            f'<span class="hero-leader" '
            f'style="top:{top:.2f}%;left:{left:.1f}%;width:{width:.1f}%">'
            f"{node_html}</span>"
        )
    if not parts:
        return ""
    return f'<div class="hero-years" aria-hidden="true">{"".join(parts)}</div>'


def render_hero_section(hero: dict[str, Any]) -> str:
    """Approved hero artwork, typography and year labels, without public statistics."""
    year_labels = render_hero_year_labels()
    return f"""<header class="hero" id="top">
  <div class="hero-art" aria-hidden="true">
    <picture>
      <source type="image/avif" srcset="{HERO_SRCSET_AVIF}" sizes="{HERO_SIZES}">
      <source type="image/webp" srcset="{HERO_SRCSET_WEBP}" sizes="{HERO_SIZES}">
      <img src="{HERO_IMAGE_JPG}" srcset="{HERO_SRCSET_JPG}" sizes="{HERO_SIZES}" alt="" width="1376" height="768" decoding="sync" fetchpriority="high">
    </picture>
    {year_labels}
  </div>
  <div class="wrap hero-grid">
    <div class="hero-copy">
      <h1>{esc(hero["h1"])}</h1>
      <p class="sub">{rich(hero["sub"])}</p>
      <a class="cta-link" href="#{esc(hero["cta_target"])}">{esc(hero["cta"])}</a>
    </div>
  </div>
</header>

"""


def render_lines_section(
    lines: dict[str, Any],
    father_line: list[Person],
    mother_line: list[Person],
    skiba_father: list[Person],
    skiba_mother: list[Person],
) -> str:
    """Four direct-line branch cards."""
    line_cards = "".join(
        line_branch_card(lines["branches"][key], chain_text(chain))
        for key, chain in (
            ("matyukhin_father", father_line[:5]),
            ("astafyev_mother", mother_line[:4]),
            ("skiba_father", skiba_father[:5]),
            ("potashkin_mother", skiba_mother[:5]),
        )
    )
    return f"""<section id="line">
  <div class="wrap">
    <div class="sect-head">
      <div class="label">{esc(lines["label"])}</div>
      <h2>{esc(lines["title"])}</h2>
      <p>{esc(lines["lead"])}</p>
      <div class="hr"></div>
    </div>
    <div class="grid g2" style="margin-bottom:44px">
      {line_cards}
    </div>
  </div>
</section>

"""


def render_alekseevs_section(alekseevs: dict[str, Any]) -> str:
    """Alekseev collateral branch cards."""
    return f"""<section>
  <div class="wrap">
    <div class="sect-head">
      <div class="label">{esc(alekseevs["label"])}</div>
      <h2>{esc(alekseevs["title"])}</h2>
      <p>{rich(alekseevs["lead"])}</p>
      <div class="hr"></div>
    </div>
    <div class="grid g2">
      {alekseev_card(alekseevs["tatar"])}
      {alekseev_card(alekseevs["donbass"])}
    </div>
  </div>
</section>

"""


def render_timeline_section(timeline: dict[str, Any], timeline_html: str) -> str:
    """Generation timeline section wrapper."""
    return f"""<section class="alt" id="timeline">
  <div class="wrap">
    <div class="sect-head">
      <div class="label">{esc(timeline["label"])}</div>
      <h2>{esc(timeline["title"])}</h2>
      <p>{esc(timeline["lead"])}</p>
      <div class="hr"></div>
    </div>
    <div class="tl">{timeline_html}
    </div>
  </div>
</section>

"""


def render_surnames_section(surnames: dict[str, Any], surnames_html: str) -> str:
    """Surname frequency section wrapper."""
    return f"""<section id="surnames">
  <div class="wrap">
    <div class="sect-head">
      <div class="label">{esc(surnames["label"])}</div>
      <h2>{esc(surnames["title"])}</h2>
      <p>{esc(surnames["lead"])}</p>
      <div class="hr"></div>
    </div>
    <div class="grid g2">{surnames_html}</div>
  </div>
</section>

"""


def render_places_section(places: dict[str, Any], places_html: str) -> str:
    """Geography section wrapper."""
    return f"""<section class="alt" id="places">
  <div class="wrap">
    <div class="sect-head">
      <div class="label">{esc(places["label"])}</div>
      <h2>{esc(places["title"])}</h2>
      <p>{esc(places["lead"])}</p>
      <div class="hr"></div>
    </div>
    <div class="grid g3">{places_html}</div>
  </div>
</section>

"""


def render_meeting_section(
    meeting: dict[str, Any],
    root: Person,
    spouse: Person,
    child_suffix: str,
    export_date: str,
    st: dict[str, Any],
) -> str:
    """Marriage meeting point and living-family cards."""
    return f"""<section>
  <div class="wrap">
    <div class="sect-head">
      <div class="label">{esc(meeting["label"])}</div>
      <h2>{esc(meeting["title"])}</h2>
      <p>{rich(meeting["lead_prefix"])} <b>{esc(root.short)}</b> ({esc(root.public_years)}) и <b>{esc(spouse.short)}</b> ({esc(spouse.public_years)}) {esc(meeting["lead_suffix"])}{child_suffix}.</p>
      <div class="hr"></div>
    </div>
    <div class="grid g2">
      <div class="card">
        <div class="tag">{esc(meeting["living"]["tag"])}</div>
        <h3>{esc(meeting["living"]["title"])}</h3>
        <p>{rich(meeting["living"]["body"])}</p>
      </div>
      <div class="card">
        <div class="tag">{esc(meeting["source"]["tag"])}</div>
        <h3>{esc(meeting["source"]["title"])}</h3>
        <p>{esc(meeting["source"]["intro_prefix"])} {esc(export_date)}: {counted(st['people'], ('человек', 'человека', 'человек'))}, {counted(st['families'], ('семейная запись', 'семейные записи', 'семейных записей'))}, {counted(st['with_death'], ('дата', 'даты', 'дат'))} {esc(meeting["source"]["intro_suffix"])}</p>
      </div>
    </div>
  </div>
</section>

"""


def render_sources_section(sources: dict[str, Any], st: dict[str, Any]) -> str:
    """Provenance, gaps, legend and archive guidance."""
    provenance = sources["provenance"]
    missing = sources["missing"]
    legend = sources["legend"]
    archives = sources["archives"]
    return f"""<section class="src" id="sources">
  <div class="wrap">
      <div class="sect-head">
      <div class="label">{esc(sources["label"])}</div>
      <h2>{esc(sources["title"])}</h2>
      <p>{rich(sources["lead"])}</p>
      <div class="hr"></div>
    </div>
    <div class="grid g2">
      <div class="scard">
        <h3>{esc(provenance["title"])}</h3>
        <ul>
          <li>{rich(provenance["data_item"])}</li>
          <li>{rich(provenance["copy_item"])}</li>
        </ul>
        <p style="margin:10px 0">{esc(provenance["birth_intro_prefix"])} {counted(st['people'], ('человека', 'человек', 'человек'))} {esc(provenance["birth_intro_middle"])} {st['with_birth']}. {esc(provenance["birth_intro_suffix"])}</p>
        <ul>
          <li>{rich(provenance["birth_buckets"]["full"])} — {counted(st['birth_full'], ('запись', 'записи', 'записей'))}</li>
          <li>{rich(provenance["birth_buckets"]["year_only"])} — {st['birth_year_only']}; {esc(provenance["birth_buckets"]["month_year"])} — {st['birth_month_year']}</li>
          <li>{rich(provenance["birth_buckets"]["qualified"])} — {st['birth_qualified']}: {esc(provenance["birth_buckets"]["qualified_note"])}</li>
          <li>{rich(provenance["birth_buckets"]["missing"])} — {st['birth_missing']} {plural(st['birth_missing'], ('человек', 'человека', 'человек'))}</li>
        </ul>
      </div>
      <div class="scard">
        <h3>{esc(missing["title"])}</h3>
        <p style="margin-bottom:10px">{rich(missing["intro"])}</p>
        <ul>
          <li><b>{counted(st['matched'], ('запись', 'записи', 'записей'))}</b> {esc(missing["match_suffix"])}</li>
          <li>{rich(missing["match_caveat"])}</li>
          <li>{esc(missing["no_archives"])}</li>
        </ul>
      </div>
      <div class="scard">
        <h3>{esc(legend["title"])}</h3>
        <ul>
          <li>{rich(legend["hypothesis"])}</li>
          <li>{rich(legend["calculated_dates"])}</li>
          <li>{rich(legend["dashed_card"])}</li>
        </ul>
      </div>
      <div class="scard">
        <h3>{esc(archives["title"])}</h3>
        <ul>
          <li>{rich(archives["mokroe"])}</li>
          <li>{rich(archives["valday"])}</li>
          <li>{rich(archives["chistopol"])}</li>
          <li>{rich(archives["slavyanoserbsk"])}</li>
          <li>{rich(archives["khimki"])}</li>
        </ul>
      </div>
    </div>
  </div>
</section>
"""


def render_family_people(section_key: str, listed: list[Person]) -> str:
    """Alphabetical name index. Cards keep display_name; this list does not."""
    items = []
    current_letter = None
    unknown_started = False
    for person in sorted(listed, key=index_sort_key):
        surname = person.surname.strip()
        if not surname:
            if not unknown_started:
                items.append(
                    '<li class="person-index-letter">'
                    f"<span>{esc(UNKNOWN_SURNAME_LABEL)}</span></li>"
                )
                unknown_started = True
        else:
            letter = surname_index_letter(surname)
            if letter != current_letter:
                items.append(
                    f'<li class="person-index-letter"><span>{esc(letter)}</span></li>'
                )
                current_letter = letter
        brief = public_life_brief(person)
        years = f'<span class="person-years">{esc(brief)}</span>' if brief else ""
        items.append(
            f'<li><a href="#person-{esc(person.id)}">'
            f'<span class="person-name">{esc(index_entry_name(person))}</span>{years}</a></li>'
        )
    return f"""<section id="{esc(section_key)}-people">
  <div class="wrap">
    <div class="sect-head">
      <h2>Персоны</h2>
      <div class="hr"></div>
    </div>
    <ul class="person-index">{"".join(items)}</ul>
  </div>
</section>
"""


def render_part_page(
    page_id: str,
    section_key: str,
    section: dict[str, Any],
    inner: str,
    active_part: str,
) -> str:
    """One semantic part of a family section, with shared family navigation."""
    if not inner:
        return ""
    return (
        f'<div class="page" id="{esc(page_id)}">\n'
        f"{render_section_nav(section_key, section, f'#{section_key}-{active_part}')}{inner}</div>\n\n"
    )


def render_home_page(content: dict[str, Any]) -> str:
    """Approved hero, founder note and two equal archive entrances.

    Branch descriptions stay in the family sections. Archive search lives in
    the navigation, not in this page.
    """
    about = content["about"]
    archive = content["archive"]
    entries = "".join(
        f'<a class="card family-entry" href="#{esc(key)}">'
        f'<div class="tag">Семейный раздел</div><h3>{esc(section["title"])}</h3>'
        f'<span class="entry-link">{esc(archive["entry_link"])}</span></a>'
        for key, section in content["sections"].items()
    )
    return (
        '<div class="page visible" id="page1">\n'
        + render_hero_section(content["hero"])
        + f"""<section class="about" id="about">
  <div class="wrap">
    <div class="label">{esc(about["label"])}</div>
    <p class="about-text">{rich(about["text"])}</p>
  </div>
</section>

<section id="archive">
  <div class="wrap">
    <div class="sect-head">
      <div class="label">{esc(archive["label"])}</div>
      <h2>{esc(archive["title"])}</h2>
      <div class="hr"></div>
    </div>
    <div class="grid g2">{entries}</div>
  </div>
</section>
</div>

"""
    )


def render_section_nav(
    section_key: str,
    section: dict[str, Any],
    active_target: str = "",
) -> str:
    """Compact links to semantic parts; photo navigation appears only with materials."""
    links = [
        (f"#{section_key}-branches", "Ветви"),
        (f"#{section_key}-tree", "Древо"),
        (f"#{section_key}-people", "Персоны"),
        (f"#{section_key}-sources", "Документы"),
        (f"#{section_key}-places", "Места"),
    ]
    if section["gallery"]["photos"]:
        links.append((f"#{section_key}-gallery", "Фото"))
    items = []
    for target, label in links:
        active = target == active_target
        class_attr = ' class="active"' if active else ""
        aria_attr = ' aria-current="page"' if active else ""
        items.append(
            f'<a{class_attr} href="{esc(target)}"{aria_attr}>{esc(label)}</a>'
        )
    return f'<div class="section-nav"><div class="wrap">{"".join(items)}</div></div>\n'


def render_family_sources(
    section_key: str,
    sources: dict[str, Any],
    people: dict[str, Person],
    published: set[str],
) -> str:
    documents = []
    for item in sources["items"]:
        meta = " · ".join(esc(value) for value in (item["kind"], item.get("date", "")) if value)
        reference = ""
        if item.get("reference"):
            reference = f'<div class="reference">{esc(item["reference"])}</div>'
        image = ""
        if item.get("image"):
            image = (
                f'<img src="{esc(item["image"]["src"])}" alt="{esc(item["image"]["alt"])}" '
                'loading="lazy">'
            )
        related = _render_related_links(item.get("people", []), people, published)
        related_html = (
            f'<p class="document-related"><b>Связанные персоны:</b> {related}</p>'
            if related else ""
        )
        documents.append(
            f'<article class="document" id="{esc(item["id"])}"><div class="kind">{meta}</div>'
            f'<h3>{esc(item["title"])}</h3>{reference}'
            f'{paragraphs_html(item.get("paragraphs", []))}{related_html}{image}</article>'
        )
    return f"""<section class="src" id="{esc(section_key)}-sources">
  <div class="wrap">
    <div class="sect-head legacy-anchor" id="{esc(section_key)}-timeline">
      <h2>{esc(sources["title"])}</h2>
      <div class="hr"></div>
    </div>
    <div class="documents">{"".join(documents)}</div>
  </div>
</section>

"""


def render_family_places(
    section_key: str,
    places: dict[str, Any],
    documents: dict[str, dict[str, Any]],
    people: dict[str, Person],
    published: set[str],
) -> str:
    items = []
    for item in places["items"]:
        match = item.get("match", item["name"])
        source_ids = [entry["id"] for entry in item.get("people", [])]
        related_ids = [
            pid for pid in source_ids
            if pid in published and pid in people and not people[pid].is_living
        ]
        for pid in published:
            person = people[pid]
            if person.is_living:
                continue
            if match in (public_birth_place(person), public_residence(person), public_death_place(person)):
                related_ids.append(pid)
        # A settlement listed only for living people is itself a place leak.
        living_only = bool(source_ids) and all(
            pid in people and people[pid].is_living for pid in source_ids
        )
        has_documents = any(
            document_id in documents for document_id in item.get("documents", [])
        )
        if living_only and not related_ids and not has_documents:
            continue
        related = _render_related_links(related_ids, people, published)
        related_html = f'<p><b>Персоны:</b> {related}</p>' if related else ""
        document_links = " · ".join(
            f'<a href="#{esc(document_id)}">{esc(documents[document_id]["title"])}</a>'
            for document_id in item.get("documents", [])
            if document_id in documents
        )
        documents_html = f'<p><b>Документы:</b> {document_links}</p>' if document_links else ""
        note_html = f'<p>{esc(item["note"])}</p>' if item.get("note") else ""
        name_html = f'<h3>{esc(item["name"])}</h3>'
        if related_html or documents_html or note_html:
            items.append(
                f'<details class="place-item" id="{esc(item["id"])}">'
                f'<summary>{name_html}</summary>{note_html}{related_html}{documents_html}</details>'
            )
        else:
            items.append(f'<article class="place-item" id="{esc(item["id"])}">{name_html}</article>')
    return f"""<section class="alt" id="{esc(section_key)}-places">
  <div class="wrap">
    <div class="sect-head">
      <h2>{esc(places["title"])}</h2>
      <div class="hr"></div>
    </div>
    <div class="place-list">{"".join(items)}</div>
  </div>
</section>

"""


def render_family_chronicle(section_key: str, chronicle: dict[str, Any]) -> str:
    events = []
    for event in chronicle["events"]:
        place = f'<p>{esc(event["place"])}</p>' if event.get("place") else ""
        events.append(
            f'<div class="tl-item"><div class="tl-gen">{esc(event["date"])}</div>'
            f'<h3>{esc(event["title"])}</h3>{place}</div>'
        )
    return f"""<section id="{esc(section_key)}-timeline">
  <div class="wrap">
    <div class="sect-head">
      <div class="label">{esc(chronicle["label"])}</div>
      <h2>{esc(chronicle["title"])}</h2>
      <div class="hr"></div>
    </div>
    <div class="tl">{"".join(events)}</div>
  </div>
</section>

"""


def render_family_gallery(
    section_key: str,
    gallery: dict[str, Any],
    photo_registry: dict[str, dict[str, Any]],
    people: dict[str, Person],
    published: set[str],
) -> str:
    """Publish referenced photos; an empty list creates neither content nor navigation."""
    if not gallery["photos"]:
        return ""
    figures = []
    for photo_id in gallery["photos"]:
        photo = photo_registry[photo_id]
        meta = " · ".join(
            esc(value) for value in (
                format_date(photo.get("date", "")),
                photo.get("place", ""),
            ) if value
        )
        meta_html = f'<span class="photo-meta">{meta}</span>' if meta else ""
        details_html = (
            f'<span class="photo-details">{esc(photo["details"])}</span>'
            if photo.get("details") else ""
        )
        related = _render_related_links(photo.get("people", []), people, published)
        related_html = (
            f'<span class="photo-related"><b>Связанные персоны:</b> {related}</span>'
            if related else ""
        )
        figures.append(
            f'<figure id="photo-{esc(section_key)}-{esc(photo_id)}">'
            f'<img src="{esc(photo["src"])}" alt="{esc(photo["alt"])}" loading="lazy">'
            f'<figcaption><b>{esc(photo["caption"])}</b>{meta_html}{details_html}{related_html}'
            '</figcaption></figure>'
        )
    return f"""<section class="alt" id="{esc(section_key)}-gallery">
  <div class="wrap">
    <div class="sect-head">
      <h2>{esc(gallery["title"])}</h2>
      <div class="hr"></div>
    </div>
    <div class="gallery-grid">{"".join(figures)}</div>
  </div>
</section>

"""


def render_family_hub(section_key: str, section: dict[str, Any], archive: dict[str, Any]) -> str:
    """Family entrance opens the branches directly, without an empty intermediate page."""
    return f"""<div class="page" id="{esc(section["page_id"])}">
<section class="pagehead" id="{esc(section_key)}">
  <div class="wrap">
    <h1>{esc(section["title"])}</h1>
    <p class="sub">{esc(section["lead"])}</p>
  </div>
</section>
{render_section_nav(section_key, section, f"#{section_key}-branches")}
{render_family_branches(section_key, section, archive)}</div>

"""


def render_family_branches(
    section_key: str,
    section: dict[str, Any],
    archive: dict[str, Any],
) -> str:
    cards = "".join(
        branch_card(branch, f"#{section_key}-tree", archive["tree_link"])
        for branch in section["branches"].values()
    )
    collateral = ""
    if section.get("collateral"):
        extra = section["collateral"]
        extra_cards = "".join(branch_card(item) for item in extra["items"])
        collateral = f"""<div class="collateral">
  <div class="subsection-head">
    <div class="label">{esc(extra["label"])}</div>
    <h3>{esc(extra["title"])}</h3>
    <p>{rich(extra["lead"])}</p>
  </div>
  <div class="grid g2">{extra_cards}</div>
</div>"""
    return f"""<section id="{esc(section_key)}-branches">
  <div class="wrap">
    <div class="sect-head">
      <div class="label">{esc(section["branches_label"])}</div>
      <h2>{esc(section["branches_title"])}</h2>
      <div class="hr"></div>
    </div>
    <div class="grid g2">{cards}</div>
{collateral}
  </div>
</section>
"""


def render_tree_page(
    section_key: str,
    section: dict[str, Any],
    tree: dict[str, Any],
    pedigree_svg: str,
) -> str:
    """One pedigree with local positioning search and independent view controls."""
    search = tree["search"]
    controls = tree["controls"]
    search_id = f"search-{section_key}"
    results_id = f"results-{section_key}"
    return f"""<div class="page page-tree" id="{esc(section["tree_page_id"])}">
<div class="tree-stack" id="{esc(section_key)}-tree">
{render_section_nav(section_key, section, f"#{section_key}-tree")}
<section class="pagehead tree-pagehead">
  <div class="wrap">
    <h1>{esc(section["tree_title"])}</h1>
    <div class="tree-toolbar">
      <div class="tree-search" data-search-tree="{esc(section_key)}" data-no-results="{esc(search["no_results"])}">
        <label class="sr-only" for="{search_id}">{esc(search["label"])}</label>
        <div class="search-fields">
          <input id="{search_id}" type="search" placeholder="{esc(search["placeholder"])}" autocomplete="off" role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="{results_id}">
        </div>
        <div class="search-results" id="{results_id}" role="listbox" aria-label="{esc(search["label"])}" hidden></div>
      </div>
      <div class="tree-controls" data-controls-tree="{esc(section_key)}" role="group" aria-label="{esc(controls["group"])}">
        <button type="button" data-tree-action="zoom-out" aria-label="{esc(controls["zoom_out"])}" title="{esc(controls["zoom_out"])}">−</button>
        <output data-zoom-value aria-live="polite" aria-label="Текущий масштаб">100%</output>
        <button type="button" data-tree-action="zoom-in" aria-label="{esc(controls["zoom_in"])}" title="{esc(controls["zoom_in"])}">+</button>
        <button type="button" class="tree-view-button" data-tree-action="fit" aria-label="{esc(controls["fit"])}" title="{esc(controls["fit"])}"><svg class="tree-control-icon" width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5"/></svg></button>
        <button type="button" class="tree-view-button" data-tree-action="reset" aria-label="{esc(controls["reset"])}" title="{esc(controls["reset"])}"><svg class="tree-control-icon" width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M4 10a8 8 0 1 1 1 7M4 4v6h6"/></svg></button>
        <button type="button" class="tree-view-button" data-tree-action="fullscreen" aria-label="{esc(controls["fullscreen"])}" title="{esc(controls["fullscreen"])}" aria-pressed="false" data-label-enter="{esc(controls["fullscreen"])}" data-label-exit="{esc(controls["exit_fullscreen"])}"><svg class="tree-control-icon" width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M8 3H3v5M3 3l6 6M16 3h5v5M21 3l-6 6M21 16v5h-5M21 21l-6-6M3 16v5h5M3 21l6-6"/></svg></button>
      </div>
    </div>
    <details class="legend">
      <summary>Условные обозначения</summary>
      <div class="legend-items">
        <span><i class="unknown" aria-hidden="true">?</i>{esc(tree["legend"]["unknown"])}</span>
        <span><i class="approx" aria-hidden="true">ок.</i>{esc(tree["legend"]["approx"])}</span>
        <span><i class="ok" aria-hidden="true"></i>{esc(tree["legend"]["ok"])}</span>
        <span><i class="hyp" aria-hidden="true"></i>{esc(tree["legend"]["hyp"])}</span>
        <span><i class="q" aria-hidden="true"></i>{esc(tree["legend"]["q"])}</span>
      </div>
    </details>
  </div>
</section>
<section class="treewrap" tabindex="0" role="region" aria-label="{esc(section["tree_title"])}" data-tree="{esc(section_key)}" data-section-title="{esc(section["title"])}" data-no-results="{esc(search["no_results"])}">
  <div class="tree-stage">{pedigree_svg}</div>
</section>
</div>
</div>

"""


def render_footer(footer: dict[str, Any]) -> str:
    """Site footer: archive name only."""
    return f"""<footer id="contacts">
  <div class="wrap">
    <b>{esc(footer["brand"])}</b>
  </div>
</footer>

"""
