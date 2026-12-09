"""Тесты загрузчика YAML-данных (parse_data.py) и приватного предохранителя.

Все данные — вымышленные (tests/fixtures/minimal.yaml); реальные ПДн в тестах
запрещены политикой проекта (см. docs/architecture.md). Якорная логика
идентификаторов прежней выгрузки (@I155@/@F59@) упразднена вместе с ней — см. ADR
«Отказ от внешнего формата в пользу YAML» (ведётся локально).
"""

import shutil
import subprocess
import sys
from pathlib import Path

import yaml

import pytest

from build_people import _birth_sort_key, person_sort_key, index_entry_name, index_sort_key, surname_index_letter  
from build_site import person_search_text, public_life_brief, recorded_alternate_surnames
from parse_data import Person, direct_lines, format_date, load_family, year_only

REPO = Path(__file__).resolve().parents[1]
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "minimal.yaml"


def load(path=FIXTURE):
    return load_family(path)


def test_person_list_sorts_by_visible_display_name():
    """Список «Персоны» идёт по видимому ФИО, а не по полю surname отдельно."""
    people = {
        "m1": Person(id="m1", givn="Андрей", surn="Матюхин", sex="M", deceased=True),
        "f1": Person(id="f1", givn="Александра", surn="Матюхина", sex="F", deceased=True),
        "m2": Person(id="m2", givn="Борис", surn="Матюхин", sex="M", deceased=True),
    }
    ordered = sorted(people, key=lambda pid: person_sort_key(pid, people))
    assert [people[pid].display_name for pid in ordered] == [
        "Александра Матюхина",
        "Андрей Матюхин",
        "Борис Матюхин",
    ]


def _people_block(html: str, section_key: str) -> str:
    return html.split(f'id="{section_key}-people"', 1)[1].split("</section>", 1)[0]


def _marked_texts(block: str, marker: str) -> list[str]:
    found = []
    start = 0
    while True:
        pos = block.find(marker, start)
        if pos < 0:
            return found
        pos += len(marker)
        found.append(block[pos:block.find("<", pos)])
        start = pos


def test_fixture_index_sorts_surname_given_patronymic():
    """Указатель фикстуры: фамилия, имя, отчество. Карточка остаётся «имя фамилия»."""
    people, _, _ = load()
    ordered = sorted(people.values(), key=index_sort_key)
    assert [index_entry_name(person) for person in ordered] == [
        "Примеров Петр",
        "Примерова Мария Архиповна",
        "Тестов Архип",
        "Тестов Иван Сергеевич",
        "Тестов Петр Петрович",
        "Тестов Сергей Иванович",
        "Тестова Анна Сергеевна",
        "Тестова Надежда Петровна",
    ]
    assert people["t01"].display_name == "Сергей Иванович Тестов"
    assert index_sort_key(people["t01"])[0] == 0

def test_surname_index_letter_fold_and_blank():
    """Проверка, что буква фамилии складывается правильно и пустая фамилия возвращает пустую строку."""
    assert surname_index_letter("Ёлкин") == "Е"
    assert surname_index_letter("Иванов") == "И"
    assert surname_index_letter("") == ""
    assert surname_index_letter("   ") == ""

def test_person_index_letters_and_unknown_surname(tmp_path):
    """Буквы фамилии, фамилия первой и группа без фамилии в конце обоих разделов."""
    data = fixture_data()
    data["persons"].extend([
        {
            "id": "t20",
            "surname": "Горелов",
            "name": "",
            "sex": "M",
            "deceased": True,
            "status": "ok",
            "father": "t01",
            "mother": "t02",
        },
        {
            "id": "t21",
            "name": "Борис Петрович",
            "sex": "M",
            "deceased": True,
            "status": "ok",
            "father": "t01",
            "mother": "t02",
        },
        {
            "id": "t22",
            "name": "Агафья",
            "sex": "F",
            "deceased": True,
            "status": "ok",
            "father": "t01",
            "mother": "t02",
        },
        {
            "id": "t23",
            "surname": "Алексеев",
            "name": "",
            "sex": "M",
            "deceased": True,
            "status": "ok",
            "father": "t04",
            "mother": "t05",
        },
        {
            "id": "t24",
            "surname": "Тестов",
            "name": "Борис Алексеевич",
            "sex": "M",
            "deceased": True,
            "status": "ok",
            "father": "t01",
            "mother": "t02",
        },
        {
            "id": "t25",
            "surname": "Тестов",
            "name": "Борис Васильевич",
            "sex": "M",
            "deceased": True,
            "status": "ok",
            "father": "t01",
            "mother": "t02",
        },
    ])
    code, log, html = build_in_tmp(tmp_path, data=data)
    assert code == 0, log
    matyukhiny = _people_block(html, "matyukhiny")
    skiba = _people_block(html, "skiba")
    assert _marked_texts(matyukhiny, 'class="person-index-letter"><span>') == [
        "А", "Г", "П", "Т", "Фамилия неизвестна",
    ]
    assert _marked_texts(skiba, 'class="person-index-letter"><span>') == [
        "Г", "П", "Т", "Фамилия неизвестна",
    ]
    assert _marked_texts(matyukhiny, 'class="person-name">') == [
        "Алексеев",
        "Горелов",
        "Примерова Мария Архиповна",
        "Тестов Архип",
        "Тестов Борис Алексеевич",
        "Тестов Борис Васильевич",
        "Тестов Иван Сергеевич",
        "Тестов Петр Петрович",
        "Тестов Сергей Иванович",
        "Тестова Анна Сергеевна",
        "Тестова Надежда Петровна",
        "Агафья",
        "Борис Петрович",
    ]
    assert _marked_texts(skiba, 'class="person-name">') == [
        "Горелов",
        "Примеров Петр",
        "Тестов Борис Алексеевич",
        "Тестов Борис Васильевич",
        "Тестов Сергей Иванович",
        "Тестова Анна Сергеевна",
        "Тестова Надежда Петровна",
        "Агафья",
        "Борис Петрович",
    ]
    assert "<h1>Сергей Иванович Тестов</h1>" in html
    assert "<h1>Горелов</h1>" in html
    assert "<h1>Агафья</h1>" in html
    assert "<h1>Борис Петрович</h1>" in html


def fixture_data():
    return yaml.safe_load(FIXTURE.read_text(encoding="utf-8"))


def build_in_tmp(tmp_path, with_data=True, data=None, content=None):
    """Полная сборка в изолированной копии нужных файлов; возвращает (exit_code, stderr, html).

    Копируем только то, что читает build_site.py (скрипты, site.css, search.js,
    content.yaml), а не весь репозиторий: тяжёлые изображения, index.html,
    docs/ и тесты сборке не нужны, а их копирование замедляет прогон и
    заполняет диск (включая рекурсивные временные каталоги pytest).
    """
    dst = tmp_path / "repo"
    (dst / "scripts").mkdir(parents=True, exist_ok=True)
    (dst / "assets").mkdir(parents=True, exist_ok=True)
    (dst / "content").mkdir(parents=True, exist_ok=True)
    for src in (REPO / "scripts").glob("*.py"):
        shutil.copy(src, dst / "scripts" / src.name)
    shutil.copy(REPO / "assets" / "site.css", dst / "assets" / "site.css")
    shutil.copy(REPO / "assets" / "search.js", dst / "assets" / "search.js")
    shutil.copy(REPO / "content" / "content.yaml", dst / "content" / "content.yaml")
    (dst / "data").mkdir(exist_ok=True)
    if content is not None:
        (dst / "content" / "content.yaml").write_text(
            yaml.safe_dump(content, allow_unicode=True), encoding="utf-8"
        )
    if data is not None:
        (dst / "data" / "family.yaml").write_text(
            yaml.safe_dump(data, allow_unicode=True), encoding="utf-8"
        )
    elif with_data:
        shutil.copy(FIXTURE, dst / "data" / "family.yaml")
    else:
        # В рабочей копии data/family.yaml может лежать локально — для
        # негативного сценария убираем и его.
        (dst / "data" / "family.yaml").unlink(missing_ok=True)
    proc = subprocess.run(
        [sys.executable, "-X", "utf8", str(dst / "scripts" / "build_site.py")],
        capture_output=True, text=True, encoding="utf-8", cwd=dst, timeout=300,
    )
    html = ""
    if proc.returncode == 0:
        html = (dst / "index.html").read_text(encoding="utf-8")
    return proc.returncode, proc.stderr + proc.stdout, html


# --- Загрузка фикстуры и структура модели ------------------------------------


def test_fixture_loads():
    """Тест 1: фикстура читается, все персон и семьи на месте."""
    people, families, meta = load()
    assert set(people) == {f"t0{i}" for i in range(1, 9)}
    assert people["t01"].surname == "Тестов"
    assert meta["root"] == "t01"
    assert meta["date"] == "17 июля 2026"


def test_parent_cycle_through_mother_is_rejected(tmp_path):
    data = fixture_data()
    # t01 -> mother t05 -> father t01; father-first traversal used to miss it.
    next(person for person in data["persons"] if person["id"] == "t05")["father"] = "t01"
    code, log, _ = build_in_tmp(tmp_path, data=data)
    assert code != 0
    assert "цикл в ссылках отец/мать" in log


def test_duplicate_explicit_parent_pair_is_rejected(tmp_path):
    data = fixture_data()
    data["families"].append({"husb": "t01", "wife": "t02", "chil": []})
    code, log, _ = build_in_tmp(tmp_path, data=data)
    assert code != 0
    assert "повторяется пара супругов" in log


def test_parent_links_become_families():
    """Ссылки отец/мать собираются в семьи: общие родители — общая famc-семья."""
    people, families, _ = load()
    # t04+t05 — родители корня t01
    fam = families[people["t01"].famc]
    assert fam.husb == "t04" and fam.wife == "t05" and "t01" in fam.chil
    # якорная семья объединена с автоматической: t03 в той же семье, что t01/t02
    anchor = people["t01"].fams[0]
    assert families[anchor].husb == "t01" and families[anchor].wife == "t02"
    assert families[anchor].chil == ["t03"]
    # t08 — отец t02 без матери: семья с пустой женой
    fam2 = families[people["t02"].famc]
    assert fam2.husb == "t08" and fam2.wife == ""


def test_direct_lines_walk_the_chain():
    """Прямая отцовская линия корня доходит до предка без дат."""
    people, families, meta = load()
    line = [p.id for p in direct_lines(meta["root"], people, families)["father"]]
    assert line == ["t01", "t04", "t06", "t07"]


def test_date_shape_and_hypothesis_status_are_independent():
    """Квалификатор даты не создаёт гипотезу о личности или родственной связи."""
    people, _, _ = load()
    assert people["t04"].birth_precision == "year"
    assert not people["t04"].is_reconstructed
    assert people["t06"].is_reconstructed          # «ок. 1910»
    assert people["t07"].is_reconstructed          # дат нет вовсе
    assert people["t06"].is_hypothesis             # явный status: hyp
    approximate = Person(id="ok-date", birt="ок. 1910", deceased=True, status="ok")
    assert approximate.is_reconstructed
    assert not approximate.is_hypothesis


def test_glued_month_and_year_are_expanded_only_for_display():
    """Склейка месяца и года становится полным названием месяца без смены даты."""
    assert format_date("ма1919") == "март 1919"
    assert format_date("мар. 1919") == "март 1919"
    assert format_date("ок. 1818") == "ок. 1818"
    assert format_date("дек. 1919") == "декабрь 1919"

def test_year_only_blank_and_match():
    """Пустая строка и строка без года возвращают пустую строку, иначе — год."""
    assert year_only("") == ""
    assert year_only("   ") == ""
    assert year_only("1990") == "1990"
    assert year_only("без года") == ""
    assert year_only("ок. 1818") == "1818"
    assert year_only("ок. 18") == ""
    assert year_only("ок. 1818 г.") == "1818"
    assert year_only("ок. 1818-1820") == "1818"
    assert year_only("ок. 1818/1820") == "1818"
    assert year_only("ок. 1818–1820") == "1818"

    
@pytest.mark.parametrize(("stored", "expected"), [
    ("25 марта 1960", "25 марта 1960"),
    ("ноя. 1892", "ноябрь 1892"),
    ("1919", "1919"),
    ("ок. 25 февраля 1912", "ок. 25 февраля 1912"),
    ("после 7 января 1956", "после 7 января 1956"),
    ("до 1827", "до 1827"),
    ("между 1814 и 1815", "между 1814 и 1815"),
    ("зима 1961", "зима 1961"),
])
def test_date_display_preserves_supported_source_forms(stored, expected):
    assert format_date(stored) == expected


def test_birth_range_is_not_split_into_birth_and_death():
    person = Person(id="range", birt="1810–1812", deceased=True)
    assert person.public_years == "р. 1810–1812"
    assert public_life_brief(person) == "р. 1810–1812"


def test_search_uses_recorded_and_gendered_surname_forms():
    """Двойная фамилия ищется целиком и по компонентам, без гибридных форм."""
    person = Person(id="names", givn="Григорий", surn="Захаров/Алексеев", sex="M")
    search = person_search_text(person)
    assert "Захаров/Алексеев" in search
    assert "Захарова" in search and "Алексеева" in search
    assert "Захаров/Алексеева" not in search


# --- Приватность -------------------------------------------------------------


def test_living_year_only_stays_public():
    """Год рождения живого разрешён политикой публикации."""
    people, _, _ = load()
    assert people["t01"].is_living
    assert people["t01"].public_years == "р. 1971"
    assert people["t01"].public_place == ""


def test_living_exact_date_rejected(tmp_path):
    """Приватный предохранитель: точная дата живого отклоняется при загрузке."""
    data = fixture_data()
    data["persons"][0]["birth"] = "17 апреля 1975"
    bad = tmp_path / "bad.yaml"
    bad.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    with pytest.raises(SystemExit) as excinfo:
        load(bad)
    assert "только год" in str(excinfo.value)


def test_living_place_rejected(tmp_path):
    """Живым место рождения не публикуется — загрузка падает с ошибкой."""
    data = fixture_data()
    data["persons"][0]["place"] = "город Тестов"
    bad = tmp_path / "bad.yaml"
    bad.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    with pytest.raises(SystemExit) as excinfo:
        load(bad)
    assert "место" in str(excinfo.value)


def test_dangling_parent_reference_rejected(tmp_path):
    """Ссылка на несуществующего родителя — понятная ошибка, не тихая потеря."""
    data = fixture_data()
    data["persons"][3]["father"] = "t99"
    bad = tmp_path / "bad.yaml"
    bad.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    with pytest.raises(SystemExit) as excinfo:
        load(bad)
    assert "t99" in str(excinfo.value)


def test_fail_safe_no_dates_treated_as_living():
    """Нет ни года рождения, ни отметки о смерти → считаем живым."""
    ghost = Person(id="@GHOST@")
    assert ghost.is_living
    assert ghost.public_years == ""
    assert public_life_brief(ghost) == ""
    assert ghost.public_place == ""


def test_deceased_without_dates_has_no_public_placeholder():
    person = Person(id="unknown-dates", deceased=True)
    assert person.years == ""
    assert person.public_years == ""
    assert public_life_brief(person) == ""


def test_deceased_precision_preserved():
    """У умерших полные даты остаются в модели (фильтр касается только живых)."""
    people, _, _ = load()
    dead = people["t04"]
    assert not dead.is_living
    assert dead.public_years == dead.years == "1940 – 2010"


# --- Интеграционные: полная сборка ------------------------------------------


def test_build_on_fixture(tmp_path):
    """Сборка на фикстуре: HTML цел, точные даты живых не утекли."""
    code, log, html = build_in_tmp(tmp_path)
    assert code == 0, log
    assert html.count('<svg class="pedigree"') == 2
    assert 'id="page2"' in html
    assert 'id="page3"' in html
    assert "р. 1971" in html                 # год живого корня разрешён политикой
    assert "р. 2001" in html                 # год живого ребёнка-якоря тоже
    assert "Гипотеза" in html                # бейдж гипотезы рендерится
    assert "мать не найдена" in html         # заглушка для отсутствующей матери t02
    assert "Древо прямых предков" in html


def test_tree_controls_and_public_search_are_built_for_both_trees(tmp_path):
    """У каждого древа есть поиск, область поиска и четыре независимых действия."""
    code, log, html = build_in_tmp(tmp_path)
    assert code == 0, log
    assert html.count('data-search-tree=') == 2
    assert 'data-controls-tree="matyukhiny"' in html
    assert 'data-controls-tree="skiba"' in html
    for action in ("zoom-out", "zoom-in", "fit", "reset"):
        assert html.count(f'data-tree-action="{action}"') == 2
    assert 'data-tree="matyukhiny"' in html and 'data-tree="skiba"' in html
    assert html.count("Поиск по персонам на этом древе") == 4
    assert ">Люди<" not in html
    assert 'id="pedigree-t01"' in html and 'id="pedigree-skiba-t01"' in html
    assert 'data-years="р. 1971"' in html
    assert "touch-action:none" in html
    assert "startPinch" in html


def test_search_excludes_people_outside_public_trees(tmp_path):
    """Персона вне обоих SVG не попадает даже в скрытый поисковый индекс."""
    data = fixture_data()
    data["persons"].append({
        "id": "t99", "surname": "Непубличный", "name": "Человек",
        "birth": "1900", "deceased": True, "status": "ok",
    })
    code, log, html = build_in_tmp(tmp_path, data=data)
    assert code == 0, log
    assert "Непубличный" not in html


def test_search_does_not_publish_private_notes(tmp_path):
    """В data-search и data-years нет note и иных закрытых полей живого человека."""
    data = fixture_data()
    data["persons"][0]["note"] = "Закрытая служебная пометка"
    code, log, html = build_in_tmp(tmp_path, data=data)
    assert code == 0, log
    assert "Закрытая служебная пометка" not in html


def test_recorded_alternate_surnames_use_only_written_forms():
    """Скобки и косая черта — уже записанные фамилии, не девичья фамилия из отчества."""
    maidenish = Person(id="alt1", givn="Зинаида", surn="Захарченкова(Захарченко?)", sex="F")
    assert recorded_alternate_surnames(maidenish) == ["Захарченко?"]
    compound = Person(id="alt2", givn="Григорий", surn="Захаров/Алексеев", sex="M")
    assert recorded_alternate_surnames(compound) == ["Захаров", "Алексеев"]
    several = Person(id="alt3", givn="Марта", surn="Чернова (Перова, Кузнецова)", sex="F")
    assert recorded_alternate_surnames(several) == ["Перова", "Кузнецова"]
    patronymic = Person(id="alt4", givn="Спиридон Ермилович(Ермолаевич)", surn="Захаров", sex="M")
    assert recorded_alternate_surnames(patronymic) == []


def test_home_cover_keeps_hero_and_drops_branch_blurbs(tmp_path):
    """Главная — обложка: первый экран и текст об основателе, без описания ветвей."""
    code, log, html = build_in_tmp(tmp_path)
    assert code == 0, log
    page = html.split('id="page1"', 1)[1].split('id="page-matyukhiny"', 1)[0]
    assert 'href="#top" data-section="top">Главная</a>' in html
    assert '<div class="label">О проекте</div>' in page
    assert "if (window.location.hash === '#top') resolveRoute();" in html
    assert "Структура поколений" in page
    assert "Реконструкция<br>в пространстве и времени" in page
    assert "Исследовать архив" in page
    assert "Исследование семейной истории начал Эдуард Алексеевич Скиба в начале 2000-х годов." in page
    assert "Его работу продолжили дочь и внучка." in page
    assert "Мокрое, Дмитров и Долгопрудный." not in page
    assert "Донбасс, Валдай и Татария." not in page
    assert "Хроника" not in page
    assert 'type="search"' not in page


def test_family_parts_keep_direct_links_and_replace_chronicle_page(tmp_path):
    """Пять компактных частей; старая ссылка хроники ведёт к документам без длинной ленты."""
    code, log, html = build_in_tmp(tmp_path)
    assert code == 0, log
    for key in ("matyukhiny", "skiba"):
        assert f'id="{key}"' in html
        for suffix in ("branches", "tree", "people", "sources", "places"):
            assert f'id="{key}-{suffix}"' in html
            assert f'href="#{key}-{suffix}"' in html
        hub = html.split(f'id="page-{key}"', 1)[1].split(f'id="page-{key}-people"', 1)[0]
        assert f'id="{key}-branches"' in hub
        assert f'id="page-{key}-branches"' not in html
        assert f'id="{key}-timeline"' in html
        assert f'id="page-{key}-timeline"' not in html
        assert f'<section id="{key}-timeline">' not in html
        assert f'href="#{key}-timeline"' not in html
        assert f'id="{key}-gallery"' not in html
        assert f'<a class="active" href="#{key}-branches" aria-current="page">Ветви</a>' in html
        assert f'<a class="active" href="#{key}-tree" aria-current="page">Древо</a>' in html
        assert f'<a href="#{key}-people">Персоны</a>' in html
        assert f'<a class="active" href="#{key}-people" aria-current="page">Персоны</a>' in html
        assert f'<a href="#{key}-sources">Документы</a>' in html
        assert f'<a href="#{key}-places">Места</a>' in html
        assert f'href="#{key}-branches">Родовые ветви</a>' not in html
        assert f'href="#{key}-tree">Генеалогическое древо</a>' not in html
        assert f'href="#{key}-places">Географический указатель</a>' not in html
    assert "Значимые события" not in html
    assert "Связь семьи из ревизской сказки 1834 года" in html
    assert "В семейном архиве представлены две ветви Алексеевых." in html
    assert "Первая (Донбасс) относится к отцовской линии Надежды Скиба, вторая (Татария) — к материнской." in html
    assert "Родственная связь между этими семьями не установлена." in html
    assert "Географические обозначения используются исключительно для различения семейных ветвей и не подразумевают национальную принадлежность." in html
    assert '<div class="label">ВАЖНО</div>' in html
    assert "<h3>Алексеевы (Донбасс)</h3>" in html
    assert "<h3>Захаровы-Алексеевы (Татария)</h3>" in html
    assert "Скибы" not in html
    for wording in ("татарская ветвь", "татарские Алексеевы", "Алексеевы донбасские", "самостоятельный род"):
        assert wording not in html
    assert "Архивные направления" not in html
    assert "Родина Надежды Астафьевой" not in html
    assert "Здесь родились Григорий Скиба" not in html
    assert "В записи прямой линии указаны" not in html
    assert 'id="page2"' in html and 'id="page3"' in html


def test_empty_photo_archive_has_no_public_sections_or_menu(tmp_path):
    code, log, html = build_in_tmp(tmp_path)
    assert code == 0, log
    assert ">Фото</a>" not in html
    assert 'id="page-matyukhiny-gallery"' not in html
    assert 'id="page-skiba-gallery"' not in html
    assert 'data-person-photo-slot hidden' in html


def test_shared_photo_supports_sections_people_and_portraits(tmp_path):
    content = yaml.safe_load((REPO / "content" / "content.yaml").read_text(encoding="utf-8"))
    content["photo_archive"]["items"] = [{
        "id": "shared-photo",
        "src": "assets/fixture-photo.jpg",
        "alt": "Вымышленная семейная фотография",
        "caption": "Синтетический снимок",
        "date": "ма1919",
        "place": "Тестовое место",
        "people": ["t01", "t02"],
        "portrait_for": ["t01", "t02"],
        "details": "Дополнительное описание фикстуры",
    }]
    for section in content["sections"].values():
        section["gallery"]["photos"] = ["shared-photo"]

    code, log, html = build_in_tmp(tmp_path, content=content)
    assert code == 0, log
    for key in ("matyukhiny", "skiba"):
        assert f'id="page-{key}-gallery"' in html
        assert f'id="{key}-gallery"' in html
        assert f'href="#{key}-gallery">Фото</a>' in html
        assert f'id="photo-{key}-shared-photo"' in html
        assert f'id="{key}-sources"' in html
    assert html.count('src="assets/fixture-photo.jpg"') == 4
    assert "Синтетический снимок" in html
    assert "март 1919" in html and "ма1919" not in html
    assert "Тестовое место" in html
    assert "Дополнительное описание фикстуры" in html
    assert "Связанные персоны:" in html
    for pid in ("t01", "t02"):
        card = html.split(f'id="person-{pid}"', 1)[1].split("</article>", 1)[0]
        assert 'src="assets/fixture-photo.jpg"' in card
        assert 'data-person-photo-slot hidden' not in card


def test_person_card_id_and_collateral_sibling(tmp_path):
    """Карточка адресуется id персоны. Брат вне древа публикуется, человек без связей — нет."""
    data = fixture_data()
    data["persons"].append({
        "id": "t09",
        "surname": "Тестов",
        "name": "Павел Иванович",
        "birth": "1942",
        "death": "2001",
        "sex": "M",
        "deceased": True,
        "status": "ok",
        "father": "t04",
        "mother": "t05",
        "place": "город Примерск",
    })
    data["persons"].append({
        "id": "t99",
        "surname": "Непубличный",
        "name": "Человек",
        "birth": "1900",
        "deceased": True,
        "status": "ok",
    })
    code, log, html = build_in_tmp(tmp_path, data=data)
    assert code == 0, log
    assert 'id="person-t01"' in html
    assert "Показать в древе" in html
    assert 'id="person-t09"' in html
    assert 'href="#person-t09"' in html
    assert "город Примерск" in html
    assert 'id="pedigree-t09"' not in html
    assert 'id="pedigree-skiba-t09"' not in html
    assert "Непубличный" not in html
    card = html.split('id="person-t01"', 1)[1].split('id="person-', 1)[0]
    assert "1971" in card
    assert "Место рождения" not in card
    assert "Смерть" not in card
    assert "Закрытая" not in card
    assert "Показать в древе" in card
    assert 'href="#person-t04"' in card
    assert 'data-card-id="pedigree-t01"' in card
    bare = html.split('id="person-t07"', 1)[1].split('id="person-', 1)[0]
    assert "даты неизвестны" not in bare
    assert "<dt></dt>" not in html
    sibling = html.split('id="person-t09"', 1)[1].split('id="person-', 1)[0]
    assert "Показать в древе" not in sibling
    assert "город Примерск" in sibling


def test_birth_sort_uses_year_then_month_and_day_and_puts_unknown_last():
    """Дети и братья: от прошлого к настоящему; без года рождения — в конец."""
    dated = [
        Person(id="late-year", birt="1 октября 1931", deceased=True),
        Person(id="year-only", birt="1913", deceased=True),
        Person(id="approx", birt="ок. 1928", deceased=True),
        Person(id="early-day", birt="2 января 1919", deceased=True),
        Person(id="late-day", birt="15 декабря 1919", deceased=True),
        Person(id="abbr", birt="ноя. 1892", deceased=True),
        Person(id="glued", birt="ма1919", deceased=True),
        Person(id="none", deceased=True),
        Person(id="death-only", deat="1990", deceased=True),
    ]
    ordered = [person.id for person in sorted(dated, key=lambda person: _birth_sort_key(person, dated.index(person)))]
    assert ordered == [
        "abbr",
        "year-only",
        "early-day",
        "glued",
        "late-day",
        "approx",
        "late-year",
        "none",
        "death-only",
    ]


def test_person_card_compact_relatives_child_order_and_navigation(tmp_path):
    """P3: дети по старшинству, супруг в нужном числе, даты только в шапке."""
    data = fixture_data()
    data["persons"].extend([
        {"id": "c01", "name": "Младший", "birth": "2003", "deceased": True},
        {"id": "c02", "name": "Старший", "birth": "2000", "deceased": True},
        {"id": "c03", "name": "Без даты", "deceased": True},
        {"id": "c04", "name": "Тоже без даты", "deceased": True},
        {"id": "t12", "name": "Вторая Супруга", "birth": "1975", "deceased": True},
        {"id": "s31", "name": "Поздний", "birth": "1 октября 1931", "death": "1996", "deceased": True, "father": "t04", "mother": "t05"},
        {"id": "s13", "name": "Ранний", "birth": "1913", "deceased": True, "father": "t04", "mother": "t05"},
        {"id": "s28", "name": "Примерно", "birth": "ок. 1928", "deceased": True, "father": "t04", "mother": "t05"},
        {"id": "s19a", "name": "Январский", "birth": "2 января 1919", "deceased": True, "father": "t04", "mother": "t05"},
        {"id": "s19b", "name": "Декабрьский", "birth": "15 декабря 1919", "deceased": True, "father": "t04", "mother": "t05"},
        {"id": "s00", "name": "Без года", "deceased": True, "father": "t04", "mother": "t05"},
    ])
    data["families"][0]["chil"] = ["t03", "c01", "c02", "c04", "c03"]
    data["families"].append({"husb": "t01", "wife": "t12", "chil": []})
    code, log, html = build_in_tmp(tmp_path, data=data)
    assert code == 0, log

    card = html.split('id="person-t01"', 1)[1].split("</article>", 1)[0]
    ordered = [card.index(f'href="#person-{pid}"') for pid in ("c02", "t03", "c01", "c04", "c03")]
    assert ordered == sorted(ordered)
    siblings = card.split("<dt>Братья и сёстры</dt>", 1)[1].split("</ul>", 1)[0]
    sibling_order = [
        siblings.index(f'href="#person-{pid}"')
        for pid in ("s13", "s19a", "s19b", "s28", "s31", "s00")
    ]
    assert sibling_order == sorted(sibling_order)
    assert '<dt>Супруги</dt>' in card
    assert 'class="person-life">р. 1971</p>' in card
    assert card.count("1971") == 1
    assert "<dt>Рождение</dt>" not in card and "<dt>Смерть</dt>" not in card
    assert 'class="person-relatives"' in card
    assert 'class="relative-name"' in card and 'class="relative-years"' in card
    assert 'data-person-photo-slot hidden' in card
    assert "<img" not in card and "<dd></dd>" not in card
    assert 'data-person-back' in card
    assert "function configurePersonBack(" in html
    assert "function restoreNavSearchResults(" in html

    one_spouse = html.split('id="person-t04"', 1)[1].split("</article>", 1)[0]
    # Метка берётся от пола супруга: у t04 (M) жена t05 (F) — «Супруга».
    assert "<dt>Супруга</dt>" in one_spouse
    assert "<dt>Супруг</dt>" not in one_spouse
    assert "<dt>Супруги</dt>" not in one_spouse
    # У t05 (F) супруг t04 (M) — «Супруг»; проверка обеих карточек отсекает
    # ветку «всем ставить „Супруга“».
    other_spouse = html.split('id="person-t05"', 1)[1].split("</article>", 1)[0]
    assert "<dt>Супруг</dt>" in other_spouse
    assert "<dt>Супруга</dt>" not in other_spouse


def test_public_search_index_links_cards_and_keeps_private_fields_out(tmp_path):
    """Глобальный индекс: публичные люди, альтернативная фамилия, без мест и заметок."""
    data = fixture_data()
    data["persons"].append({
        "id": "t09",
        "surname": "Захаров/Алексеев",
        "name": "Григорий",
        "birth": "1912",
        "death": "1988",
        "sex": "M",
        "deceased": True,
        "status": "ok",
        "father": "t04",
        "mother": "t05",
        "place": "город Примерск",
        "note": "Закрытая служебная пометка",
    })
    code, log, html = build_in_tmp(tmp_path, data=data)
    assert code == 0, log
    page = html.split('id="page1"', 1)[1].split('id="page-matyukhiny"', 1)[0]
    assert 'type="search"' not in page
    assert 'id="archive-search"' in html
    assert 'data-person-search' in html
    blob = html.split('id="person-index">', 1)[1].split("</script>", 1)[0]
    import json
    records = json.loads(blob)
    by_id = {item["id"]: item for item in records}
    assert "t99" not in by_id
    assert "t09" in by_id
    assert "t01" in by_id
    allowed = {"id", "name", "search", "years", "sections", "trees"}
    assert set(by_id["t01"]) == allowed
    assert by_id["t01"]["years"] == "р. 1971"
    assert "Закрытая служебная пометка" not in html
    assert "Примерск" not in blob
    assert "Закрытая служебная пометка" not in blob
    assert "Захаров" in by_id["t09"]["search"]
    assert "Алексеев" in by_id["t09"]["search"]
    assert by_id["t09"]["trees"] == []
    assert any(tree["card"] == "pedigree-t01" for tree in by_id["t01"]["trees"])
    card = html.split('id="person-t09"', 1)[1].split('id="person-', 1)[0]
    assert 'href="#person-t01"' in card
    assert "Показать в древе" not in card
    assert "Место рождения" in card
    assert "город Примерск" in card
    css = (REPO / "assets" / "site.css").read_text(encoding="utf-8")
    face = css.split(".pedigree .fr{")[1].split("}")[0]
    assert "var(" not in face
    assert "#24262D" in face
    assert "forced-color-adjust:none" in css
    assert "color-scheme:light" in css
    assert "applyTreeScale(view, 1)" in html
    assert 'fill="#F8F9FB"' not in html
    assert 'fill="#F0EFF3"' in html
    assert 'fill="#B8B8C0"' not in html
    assert 'fill="#22252B"' not in html
    assert 'stroke="#C9B4F2"' in html
    assert 'fill="#EFF1F4"' in html
    assert '<text class="t2" fill="#111216"' in html
    assert '<text class="t3" fill="#F0EFF3"' in html
    assert "filter:contrast(1)" in css
    assert "ныне живущий" not in html
    assert ".pedigree .bx.me .fr,.pedigree .bx.selected .fr" in css
    assert ".pedigree .bx.search-hit .fr" in css
    assert "#C9B4F2" in css and "#DCCAFF" in css


def test_search_script_is_inlined_with_shared_results_helper(tmp_path):
    """Поиск встроен в index.html: оба входа, общая выдача, разные строки, живой без места."""
    code, log, html = build_in_tmp(tmp_path)
    assert code == 0, log
    assert 'id="archive-search"' in html
    assert html.count('data-search-tree=') == 2
    assert 'src="assets/search.js"' not in html
    assert "function presentSearchMatches(" in html
    assert "function renderSearchResults(" in html
    assert "function renderNavResults(" in html
    render_tree = html.split("function renderSearchResults(", 1)[1].split(
        "function renderNavResults(", 1
    )[0]
    render_nav = html.split("function renderNavResults(", 1)[1].split(
        "function bindSearchKeys(", 1
    )[0]
    assert "presentSearchMatches(" in render_tree
    assert "presentSearchMatches(" in render_nav
    assert "button.className = 'search-result'" in render_tree
    assert "open.className = 'result-open'" not in render_tree
    assert "treeLink.className = 'result-tree'" not in render_tree
    assert "open.className = 'result-main'" in render_nav
    assert "treeLink.className = 'result-tree'" in render_nav
    assert "search-result-nav" in render_nav
    assert "button.className = 'search-result'" not in render_nav
    assert "setNavSearchOpen" in html
    assert 'id="archive-scope"' not in html
    assert 'id="scope-matyukhiny"' not in html
    assert 'id="scope-skiba"' not in html
    assert 'data-nav-search-toggle' in html
    assert 'data-search-close' in html
    assert "matchPeople(input.value, 'all', localTree)" in render_tree
    assert "applyTreeScale(view, 1)" in html
    assert "card.classList.add('search-hit')" in html
    blob = html.split('id="person-index">', 1)[1].split("</script>", 1)[0]
    import json
    living = next(item for item in json.loads(blob) if item["id"] == "t01")
    assert living["years"] == "р. 1971"
    assert "place" not in living
    assert set(living) == {"id", "name", "search", "years", "sections", "trees"}


def test_nav_global_search_one_row_per_person_and_dual_tree_markup(tmp_path):
    """Глобальный поиск: без scope, одна строка на человека, две ссылки в древо в разметке."""
    code, log, html = build_in_tmp(tmp_path)
    assert code == 0, log
    blob = html.split('id="person-index">', 1)[1].split("</script>", 1)[0]
    import json
    records = json.loads(blob)
    by_id = {item["id"]: item for item in records}
    assert len(records) == len(by_id)
    dual = by_id["t02"]
    assert len(dual["sections"]) == 2
    assert len(dual["trees"]) == 2
    nav_html = html.split("<nav>", 1)[1].split("</nav>", 1)[0]
    assert "archive-scope" not in nav_html
    assert "Весь архив" not in nav_html
    assert "nav-search" in nav_html
    assert nav_html.count('hidden') >= 1
    assert 'data-show-in-tree="Показать в древе"' in nav_html
    assert "function archiveSectionLabel(" in html
    assert "titles.length > 1 ? 'Разделы архива: ' : 'Раздел архива: '" in html
    assert "titles.join(', ')" in html
    assert "person.trees.length === 1 ? showInTreeLabel : showInTreeLabel + ' · ' + tree.title" in html
    css = (REPO / "assets" / "site.css").read_text(encoding="utf-8")
    assert ".search-result-nav" in css
    assert "flex-direction:column" in css.split(".search-result-nav", 1)[1].split("}", 1)[0]


def test_tree_detail_levels_hide_dates_before_given_names(tmp_path):
    code, log, html = build_in_tmp(tmp_path)
    assert code == 0, log
    assert "function treeDetailLevel(scale)" in html
    assert "if (scale < 0.18) return 'compact';" in html
    assert "if (scale < 0.55) return 'names';" in html
    assert "treeDetailLevel(next)" in html
    css = (REPO / "assets" / "site.css").read_text(encoding="utf-8")
    names_rules = css.split('.treewrap[data-detail="names"]', 1)[1].split(".legend", 1)[0]
    assert '.pedigree .t3' in names_rules
    assert '.pedigree .bdg' in names_rules
    compact_rules = css.split('.treewrap[data-detail="compact"]', 1)[1].split(".legend", 1)[0]
    assert '.pedigree .t2' in compact_rules
    assert '.pedigree .t3' in compact_rules


def test_build_fails_cleanly_without_data(tmp_path):
    """Нет data/family.yaml → exit 1, понятное сообщение, без трейсбека."""
    code, log, _ = build_in_tmp(tmp_path, with_data=False)
    assert code == 1
    assert "Ошибка" in log
    assert "Traceback" not in log


def test_build_fails_cleanly_with_broken_content(tmp_path):
    """Испорченный content/content.yaml → exit 1, «Ошибка: …», без трейсбека.

    Ошибки редакционного слоя выходят в том же формате, что и ошибки
    data/family.yaml, — через sys.exit в build_site.main(), без трейсбека
    ValueError/yaml.YAMLError из load_content().
    """
    code, log, _ = build_in_tmp(tmp_path, content={"meta": {"title": "Тест"}})
    assert code == 1
    assert "Ошибка" in log
    assert "Traceback" not in log
