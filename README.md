# Legacy Change Guard

**Legacy Change Guard помогает менять старый код, не ломая его поведение.** Он сравнивает, как проект работал до изменений и после, и показывает доказательства вместо обещания «всё должно быть хорошо».

Подходит для JavaScript/TypeScript и Python: публичных модулей, классов, CLI, локального HTTP API, WSGI и React DOM без реального браузера.

## Что он делает

1. Сохраняет исходное поведение проекта (**baseline**).
2. Создаёт проверки (**guard**) для функций, классов, CLI, HTTP и React DOM.
3. Специально ломает копию кода, чтобы убедиться, что guard замечает проблему (**falsification**).
4. Спрашивает у вас разрешение на изменение основного кода.
5. Сравнивает новую версию (**candidate**) с исходной и выдаёт Markdown/JSON evidence report.

Основной код, зависимости и Git не изменяются автоматически.

## Требования

- Python 3.10 или новее; рекомендуется Python 3.12.
- Node.js 18 или новее; рекомендуется Node.js 20+.
- Для React DOM — уже установленные `react`, `react-dom` и `jsdom` или `happy-dom` в целевом проекте.
- Agent Skills-совместимый клиент. Базовый сценарий проверен в Kimi Code.

## Установка

Скачайте [legacy-change-guard.skill](legacy-change-guard.skill), затем выполните из каталога с архивом:

```bash
python3 legacy-change-guard/scripts/package_skill.py validate --package legacy-change-guard.skill
python3 legacy-change-guard/scripts/package_skill.py install \
  --package legacy-change-guard.skill \
  --destination ./skills
```

После установки runtime находится в `skills/legacy-change-guard/`.

## Первый запуск

Проверьте проект:

```bash
python3 skills/legacy-change-guard/scripts/js_ts_preflight.py \
  --root /path/to/project \
  --interface node_module \
  --target src/index.js
```

Для Python-проекта доступен отдельный preflight:

```bash
python3 skills/legacy-change-guard/scripts/python_preflight.py \
  --root /path/to/python-project \
  --interface python_module \
  --target src/orders.py
```

Подготовьте cases и mutation, затем запустите полный workflow:

```bash
python3 skills/legacy-change-guard/scripts/workflow.py prepare \
  --root /path/to/project \
  --cases /path/to/cases.jsonl \
  --run-dir /path/to/project/.legacy-change-guard/runs/first-guard \
  --interface node_module \
  --target src/index.js \
  --mode full \
  --mutation /path/to/mutation.json
```

Если guard доказан, статус будет `AWAITING_SOURCE_APPROVAL`. Изучите план и только потом разрешите изменение:

```bash
python3 skills/legacy-change-guard/scripts/workflow.py approve \
  --run-dir /path/to/project/.legacy-change-guard/runs/first-guard \
  --action source_edit \
  --approval-id first-refactor \
  --scope "Refactor src/index.js only" \
  --files src/index.js
```

Измените разрешённый файл и проверьте результат:

```bash
python3 skills/legacy-change-guard/scripts/workflow.py candidate \
  --run-dir /path/to/project/.legacy-change-guard/runs/first-guard
```

Идеальный результат: `OBSERVED_EQUIVALENT` — все выполненные cases совпали, guard доказан, baseline не изменился.

## Статусы простыми словами

| Статус | Что это значит |
|---|---|
| `OBSERVED_EQUIVALENT` | Поведение совпало во всех выполненных cases, guard доказан |
| `REGRESSION_DETECTED` | Найдено незапланированное изменение поведения |
| `INTENTIONAL_DIFF` | Изменения есть, и вы явно подтвердили каждое из них |
| `INCONCLUSIVE` | Доказательств недостаточно для надёжного вывода |
| `NOT_RUN` | Проверка не выполнялась |
| `GUARD_UNPROVEN` | Guard не поймал контрольную ошибку, поэтому ему нельзя доверять |

`INCONCLUSIVE`, `NOT_RUN` и `GUARD_UNPROVEN` **не считаются успехом**.

## Подробная документация

- [Руководство пользователя](docs/user-guide.md) — установка, полный пример, все интерфейсы и режимы.
- [PDF-презентация](docs/legacy-change-guard-presentation.pdf) — простое объяснение с кодом и схемами.
- [Agent Skills specification](https://agentskills.io/specification) — формат навыка.

## Ограничения

- Нет поддержки monorepo, реального браузера, screenshots и production-сервисов.
- Новые зависимости и lockfile изменяются только после отдельного разрешения.
- Git-операции не выполняются.
- Совместимость подтверждается только выполненными cases, а не всеми возможными сценариями.
- Проверка других клиентов, кроме Kimi Code, не проводилась.
