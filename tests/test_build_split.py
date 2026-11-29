"""Регрессия после дробления build_site.py на модули.

Проверяют публичный контракт импорта (совместимость с прежним единым модулем),
наличие рендереров в целевых модулях и ключевые инварианты собранного HTML
(два SVG-древа, якоря, встроенный поиск, отсутствие дублей и точных дат живых).
"""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_parser import build_in_tmp, load  # noqa: E402

import build_site  # noqa: E402
import build_common  # noqa: E402
import build_content_validation  # noqa: E402
import build_hero  # noqa: E402
import build_page_script  # noqa: E402
import build_people  # noqa: E402
import build_sections  # noqa: E402
import build_trees  # noqa: E402


def test_public_import_contract_is_preserved():
    """Прежний импорт из build_site работает и ссылается на те же функции."""
    from build_site import (
        person_search_text,
        public_life_brief,
        recorded_alternate_surnames,
    )

    assert person_search_text is build_trees.person_search_text
    assert public_life_brief is build_people.public_life_brief
    assert recorded_alternate_surnames is build_people.recorded_alternate_surnames


def test_renderers_live_in_their_target_modules():
    """Каждый домен приземлился в свой модуль, оркестратор остался в build_site."""
    assert callable(build_trees.render_pedigree_svg)
    assert callable(build_hero.render_hero_graph)
    assert callable(build_people.render_person_card)
    assert callable(build_sections.render_family_hub)
    assert callable(build_page_script.render_page_script)
    assert callable(build_content_validation.validate_content)
    assert callable(build_common.esc)
    # Тонкий оркестратор держит пайплайн и вход в сборку.
    assert callable(build_site.build_html)
    assert callable(build_site.main)


def test_full_build_two_svg_and_critical_anchors(tmp_path):
    """Два SVG-древа (page2/page3), якоря персон и семейных частей, встроенный поиск."""
    code, log, html = build_in_tmp(tmp_path)
    assert code == 0, log
    assert html.count('<svg class="pedigree"') == 2
    assert 'id="page2"' in html and 'id="page3"' in html
    assert 'id="person-t01"' in html
    for key in ("matyukhiny", "skiba"):
        assert f'id="{key}-tree"' in html
        for suffix in ("branches", "people", "sources", "places"):
            assert f'id="{key}-{suffix}"' in html
    assert 'id="archive-search"' in html
    # search.js встроен в HTML, а не подключается внешним src.
    assert 'src="assets/search.js"' not in html
    assert "function presentSearchMatches(" in html


def test_search_index_has_no_duplicate_rows(tmp_path):
    """Глобальный индекс — одна строка на человека, без дублей выдачи."""
    code, log, html = build_in_tmp(tmp_path)
    assert code == 0, log
    blob = html.split('id="person-index">', 1)[1].split("</script>", 1)[0]
    records = json.loads(blob)
    ids = [record["id"] for record in records]
    assert len(ids) == len(set(ids))


def test_living_people_stay_year_only_in_built_html(tmp_path):
    """У живых публикуется только год; полная дата в HTML фикстуры не попадает."""
    code, log, html = build_in_tmp(tmp_path)
    assert code == 0, log
    people, _, _ = load()
    living = [person for person in people.values() if person.is_living]
    assert living
    for person in living:
        # Публичная форма — год рождения или пустая строка, без дня/месяца.
        assert re.fullmatch(r"(р\. \d{4})?", person.public_years), person.public_years
        # В HTML попадает ровно эта годовая форма, а не расширенная дата.
        if person.public_years:
            assert person.public_years in html
    assert "ныне живущий" not in html
