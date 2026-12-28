# Legacy Change Guard: руководство пользователя

Legacy Change Guard — это инструмент для безопасного изменения существующего JavaScript/TypeScript- и Python-кода. Он записывает, как код вёл себя раньше, и доказывает, что после рефакторинга поведение сохранилось или изменилось именно так, как вы разрешили.

## 1. Зачем это нужно

При рефакторинге легко изменить не только структуру кода, но и незаметные правила:

- округление денег;
- порядок скидок;
- значения по умолчанию;
- текст и тип ошибки;
- stdout, stderr и exit code;
- HTTP status и response body;
- текст, атрибуты и состояние DOM после события.

Обычное «поменяй этот файл» не доказывает, что всё остальное осталось прежним. Legacy Change Guard создаёт воспроизводимые доказательства.

### Когда использовать

- Перед рефакторингом legacy-кода.
- При миграции JavaScript → TypeScript.
- Перед изменением публичной функции, CLI, HTTP endpoint или React-компонента.
- Для read-only проверки готового diff.
- Когда нужно остановиться после создания защиты и изменить код самостоятельно.

### Когда не использовать

- Для нового greenfield-проекта.
- Для простого объяснения кода или generic review.
- Для обычного запуска существующих тестов.
- Для реального браузера, screenshots и production API.
- Для monorepo/workspaces.

## 2. Основные понятия

| Термин | Простое объяснение |
|---|---|
| Baseline | Точная неизменяемая копия исходного проекта |
| Candidate | Изменённая версия проекта |
| Case | Один вызов публичного интерфейса с заданными входными данными |
| Guard | Новые проверки, которые записывают поведение cases |
| Falsification | Намеренная ошибка во временной копии, доказывающая, что guard её замечает |
| Evidence | Cases, результаты, команды, exit codes, diff, logs и итоговый статус |

Важно: `OBSERVED_EQUIVALENT` означает эквивалентность **только для выполненных cases**, а не для всех возможных входных данных.

## 3. Требования и установка

Нужны:

- Python 3.10+;
- Node.js 18+;
- Agent Skills-совместимый клиент;
- зависимости целевого проекта, если они нужны его коду.

Скачайте `legacy-change-guard.skill` и выполните из каталога с ним:

```bash
python3 legacy-change-guard/scripts/package_skill.py validate --package legacy-change-guard.skill
python3 legacy-change-guard/scripts/package_skill.py install \
  --package legacy-change-guard.skill \
  --destination ./skills
```

В примерах используется `SKILL_DIR=skills/legacy-change-guard`. В Git Bash задайте:

```bash
SKILL_DIR=skills/legacy-change-guard
```

В PowerShell:

```powershell
$SKILL_DIR = "skills/legacy-change-guard"
```

Проверка установки не требует сети или установки зависимостей целевого проекта.

## 4. Первый проект: модуль сложения

Структура:

```text
project/
├── package.json
└── src/
    └── index.js
```

`package.json`:

```json
{
  "name": "guard-demo",
  "version": "1.0.0",
  "private": true,
  "type": "commonjs",
  "main": "src/index.js",
  "scripts": {}
}
```

`src/index.js`:

```js
module.exports.add = function add(a, b) {
  return a + b;
};
```

### 4.1. Опишите case

Создайте `cases.jsonl`. Каждая строка — отдельный JSON object:

```json
{"schema_version":"1.0","case_id":"demo/add","interface":"node_module","target":{"module":"src/index.js","export":"add","kind":"function","args":[2,3]},"controls":{"timeout_ms":2000,"timezone":"UTC","locale":"en-US","random_seed":7,"fake_time":"2025-01-01T00:00:00.000Z","network":{"mode":"deny","routes":[]},"filesystem":{"reads":[],"writes":[]}},"capture":{"stdout":true,"stderr":true,"output_files":[],"http_headers":[]},"tags":["demo"]}
```

Case вызывает `add(2, 3)` и записывает результат `5`.

### 4.2. Опишите контрольную ошибку

Создайте `mutation.json`:

```json
{
  "control_id": "demo-return-change",
  "description": "Replace addition with subtraction in an external copy",
  "path": "src/index.js",
  "find": "return a + b;",
  "replace": "return a - b;",
  "target_case_ids": ["demo/add"]
}
```

Guard должен заметить `2 - 3 = -1` вместо `2 + 3 = 5`.

### 4.3. Проверьте проект

```bash
python3 $SKILL_DIR/scripts/js_ts_preflight.py \
  --root /path/to/project \
  --interface node_module \
  --target src/index.js
```

Ожидаемый статус: `READY`. Если появился `INCONCLUSIVE`, прочитайте `issues[].question`: обычно нужно уточнить root, interface или target.

### 4.4. Создайте и докажите guard

```bash
python3 $SKILL_DIR/scripts/workflow.py prepare \
  --root /path/to/project \
  --cases /path/to/cases.jsonl \
  --run-dir /path/to/project/.legacy-change-guard/runs/first-guard \
  --interface node_module \
  --target src/index.js \
  --mode full \
  --mutation /path/to/mutation.json
```

Workflow создаст baseline во временном каталоге вне репозитория, выполнит baseline и falsification, но **не изменит основной код**.

Ожидаемый статус: `AWAITING_SOURCE_APPROVAL`.

### 4.5. Разрешите изменение

Сначала изучите `report.md`, список files и ограничения. Затем выполните:

```bash
python3 $SKILL_DIR/scripts/workflow.py approve \
  --run-dir /path/to/project/.legacy-change-guard/runs/first-guard \
  --action source_edit \
  --approval-id first-refactor \
  --scope "Only src/index.js may change" \
  --files src/index.js
```

Approval не меняет код. Он записывает ваше разрешение.

### 4.6. Измените код и сравните

Сделайте эквивалентный рефакторинг:

```js
module.exports.add = function add(a, b) {
  return b + a;
};
```

Запустите:

```bash
python3 $SKILL_DIR/scripts/workflow.py candidate \
  --run-dir /path/to/project/.legacy-change-guard/runs/first-guard
```

Результат: `OBSERVED_EQUIVALENT`.

Если вместо этого написать `return a - b;`, результат будет `REGRESSION_DETECTED` с path `/outcome/value` и before/after values.

## 5. Другие режимы

### Только защита, без изменения кода

```bash
python3 $SKILL_DIR/scripts/workflow.py prepare \
  --root /path/to/project \
  --cases /path/to/cases.jsonl \
  --run-dir /path/to/project/.legacy-change-guard/runs/guard-only \
  --interface node_module \
  --target src/index.js \
  --mode guard-only \
  --mutation /path/to/mutation.json
```

Итог: `NOT_RUN`, но `guard.valid=true`. Candidate в этом режиме не запускается.

### Read-only проверка готового diff

Используйте `--mode read-only` в `prepare`. Approval для source edit не требуется: workflow не меняет candidate, а только сравнивает его с baseline.

### Повторная попытка

После `INCONCLUSIVE`:

```bash
python3 $SKILL_DIR/scripts/workflow.py retry \
  --run-dir /path/to/project/.legacy-change-guard/runs/first-guard \
  --attempt 2 \
  --reason "Check timeout stability"
```

Baseline и candidate получают одинаковый номер attempt. Старые результаты сохраняются. Изменение candidate после первого comparison запрещает retry. Простой повтор не стирает timeout, failure или нестабильность.

## 6. Примеры интерфейсов

### Класс

```json
{
  "module": "src/counter.js",
  "export": "Counter",
  "kind": "class_method",
  "constructor_args": [2],
  "method": "add",
  "args": [3]
}
```

Guard сохраняет return value и состояние instance после вызова. Constructor использует `kind: "constructor"`.

### CLI

```json
{
  "entry": "src/cli.js",
  "args": ["--fail", "alpha"],
  "stdin": "input-data",
  "cwd": ".",
  "env": {"MODE": "test"}
}
```

Записываются stdout, stderr и application exit code. Nonzero exit code — это observation, а не автоматический harness failure.

### HTTP

```json
{
  "module": "src/server.js",
  "export": "createServer",
  "transport": "in_process",
  "method": "POST",
  "path": "/order",
  "headers": {"content-type": "application/json"},
  "body": {"price": 10}
}
```

Server должен быть factory, возвращающей closable server. Разрешён только loopback. Записываются method, path, status, allowlisted headers и JSON/text/binary body.

### React DOM

```json
{
  "module": "src/OrderButton.js",
  "export": "OrderButton",
  "props": {"initial": 0},
  "events": [
    {"target": "#order-button", "type": "click", "payload": {}}
  ]
}
```

Guard выполняет render, snapshot текста/атрибутов/состояния, событие через `act`, следующий snapshot и cleanup. Реальный браузер не запускается. `react`, `react-dom` и `jsdom`/`happy-dom` должны уже существовать в проекте; их установка требует отдельного разрешения.

### Python

Python adapter поддерживает sync/async functions, classes, exceptions, CLI и in-process WSGI. Для Python-проекта используется stdlib `unittest`; существующие `pytest`/`unittest` команды запускаются отдельно.

Preflight:

```bash
python3 $SKILL_DIR/scripts/python_preflight.py \
  --root /path/to/python-project \
  --interface python_module \
  --target src/orders.py
```

Пример target:

```json
{
  "module": "src/orders.py",
  "export": "calculate_order",
  "kind": "function",
  "args": [2, 3]
}
```

Полный workflow использует тот же `workflow.py` с `--interface python_module` и `--adapter python`. При наличии одновременно `package.json` и `pyproject.toml` адаптер нужно выбрать явно. `python_guard.py run` поддерживает `--timeout-seconds` для общего timeout; timeout и failed attempts сохраняются в evidence. Python support также сохраняет `Decimal`, datetime, tuple/set, large integers, bytes, exceptions и circular values через tagged normalization. ASGI и framework-specific HTTP adapters в текущую реализацию не входят.

## 7. Статусы

| Статус | Когда присваивается | Можно ли считать успехом |
|---|---|---|
| `OBSERVED_EQUIVALENT` | Все cases выполнены и равны, guard доказан | Да, с учётом ограничений |
| `REGRESSION_DETECTED` | Есть необъяснённое различие | Нет |
| `INTENTIONAL_DIFF` | Все различия явно одобрены пользователем | Не эквивалентность; принятое intentional change |
| `INCONCLUSIVE` | Timeout, missing data, нестабильность, missing dependency или другая неопределённость | Нет |
| `NOT_RUN` | Проверка не выполнялась | Нет |
| `GUARD_UNPROVEN` | Контрольная ошибка не обнаружена или guard подменён | Нет |

`REGRESSION_DETECTED` имеет приоритет над остальными выводами.

## 8. Намеренные изменения

Если ошибка или текст должен измениться, передайте `--intentional-changes changes.json` в `prepare`:

```json
[
  {
    "id": "error-message",
    "description": "Only the validation message may change",
    "approval_id": "approval-error-message",
    "case_ids": ["demo/add"],
    "paths": ["/outcome/value/message"]
  }
]
```

До candidate запишите разрешение:

```bash
python3 $SKILL_DIR/scripts/workflow.py approve \
  --run-dir /path/to/project/.legacy-change-guard/runs/first-guard \
  --action intentional_diff \
  --approval-id approval-error-message \
  --scope "Approve only the new validation message"
```

Approval работает только для указанных cases и paths. Другая регрессия рядом не скрывается.

## 9. Что находится в evidence report

Каталог `.legacy-change-guard/runs/<run_id>/` содержит:

- `cases.jsonl`;
- guard runtime и `manifest.json`;
- baseline/candidate/falsification results;
- expected baseline results и summaries;
- `commands/*.log` с командами и exit codes;
- `diff.json`;
- `report.json` и `report.md`.

`report.json` включает planned/executed counts, attempts, differences, falsification, approvals, existing tests, `changed_files`, limitations и residual risks.

Проверка:

```bash
python3 $SKILL_DIR/scripts/validate_evidence.py \
  /path/to/project/.legacy-change-guard/runs/first-guard/report.json
```

Поля `valid` и `behavioral_success` различаются: evidence может быть корректным даже при регрессии.

## 10. Безопасность

- Source edit требует proven guard и отдельного approval.
- Package/lockfiles требуют отдельного `dependency_install` или `lockfile` approval.
- Существующие тесты не удаляются и не ослабляются.
- Существующие тесты запускаются отдельно в disposable copy.
- Git commit, push, reset, clean, checkout и branch switching не выполняются.
- Внешняя сеть и production запрещены; используются явные mocks.
- Baseline и каждый case изолированы внешними/временными копиями.
- Подмена frozen guard/cases/expected results даёт `GUARD_UNPROVEN` и записывается в history.

## 11. Частые вопросы

**Guard не запускается. Что проверить?** Выполните `js_ts_preflight.py`, затем проверьте Python, Node.js и наличие entry file.

**Почему `INCONCLUSIVE`?** Посмотрите `limitations`: missing runtime/dependency, timeout, нестабильность, missing pair или изменённый baseline.

**Почему `GUARD_UNPROVEN`?** Guard не поймал контрольную ошибку или был изменён после freeze. Нельзя менять основной код: сначала исправьте guard и повторите baseline/falsification.

**Можно ли обновить expected results под candidate?** Нет. Это не доказательство эквивалентности. Для intentional change нужен approval с конкретными paths.

**Существующие тесты упали, но observations совпали.** Это всё равно `REGRESSION_DETECTED`, если baseline suite проходил.

**Можно ли использовать production API?** Нет, только локальный in-process/loopback HTTP.

**Работает ли офлайн?** Да, если Python, Node.js и зависимости целевого проекта уже установлены.

## 12. Примеры для изучения

В репозитории есть:

- `assets/demo-order-shop/` — модуль, CLI, HTTP и React DOM;
- `assets/demo-order-shop-expected/` — эталонные evidence;
- `assets/oss/big.js/` — реальный OSS-проект с MIT license;
- `assets/oss-big-js-evidence/` — результат малого рефакторинга с 47 456 существующими тестами.

Проверки:

Из корня репозитория:

```bash
python3 legacy-change-guard/scripts/demo_order_shop.py verify \
  --expected legacy-change-guard/assets/demo-order-shop-expected
python3 legacy-change-guard/scripts/oss_big_js.py verify \
  --expected legacy-change-guard/assets/oss-big-js-evidence
```

Эти development-материалы не входят в установочный `.skill` архив.
