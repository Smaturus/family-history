# Family history — правила для GitHub Copilot

## Рабочая копия

Единственная допустимая рабочая копия:

`D:\Family tree\family-history`

Репозиторий: https://github.com/Smaturus/family-history  
Ветка по умолчанию: `master`  
Система: Windows, PowerShell.

Перед любыми правками, коммитом или push выполни и прочитай:

```powershell
git rev-parse --show-toplevel
git status -sb
git branch -vv
```

Если toplevel **не** `D:/Family tree/family-history` (или `D:\Family tree\family-history`) — **СТОП**.  
Не правь файлы, не коммить, не пушь. Напиши, что нужно открыть именно эту папку и выбрать isolation **Workspace / Current folder**, не Worktree.

Запрещены пути:

- `C:\Users\smatu\.copilot\repos\copilot-worktrees\...`
- любое другое `copilot-worktrees`
- зеркало `C:\Users\smatu\.copilot\repos\family-history` как место правок (только `D:\Family tree\family-history`)

Не создавай ветки со случайными именами (`smaturus-*`, `carnival`, `animated-*`, `legendary-*` и т.п.), если пользователь явно не попросил имя ветки или PR.

## Изоляция сессии

Для задач с уже существующими локальными правками всегда работай в **текущей папке (Workspace)**, не в новом Git worktree.  
Новый worktree не содержит незакоммиченные файлы пользователя и ломает коммит/push.

## Коммит и push

- Коммит и push только после явной команды пользователя.
- Не force-push в `master`.
- Не `--no-verify`, не `--amend`, если пользователь не просил.
- В коммит не класть: `data/family.yaml`, `.env`, credentials, `*.pem`, секреты.
- После изменений генератора/контента/стилей:

```powershell
python scripts/build_site.py
python -m pytest tests/ -q
```

## Что править

Исходники: `scripts/`, `assets/`, `content/`, `tests/`, `docs/`, `README.md`.  
Собранный `index.html` — только если он реально обновился сборкой и входит в задачу.
