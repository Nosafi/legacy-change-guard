# legacy-change-guard — этап 1: контракты и границы MVP

Статус: **утверждён пользователем**. Это нормативный reference для реализации MVP.

Нормативные термины «должен», «запрещено», «можно» обязательны для реализации. Все машиночитаемые ключи, enum-значения и имена статусов не переводятся. Человекочитаемые отчёты могут быть на русском или английском языке.

## 1. Термины и единая модель выполнения

- **Baseline** — точная неизменяемая копия исходного состояния проекта, выбранного пользователем. Если рабочая копия содержит незакоммиченные изменения, они входят в baseline; `HEAD` не считается baseline по умолчанию.
- **Candidate** — состояние проекта после подтверждённого пользователем изменения основного кода.
- **Case** — декларативное описание одного взаимодействия с публичной границей проекта.
- **Guard** — новые guard-owned тесты и harness, которые воспроизводят cases и фиксируют наблюдаемое поведение. Существующие тесты проекта в guard не входят и запускаются отдельно.
- **Falsification pass** — контролируемая регрессия только во временной копии исходника или в специальном fixture, доказывающая, что guard способен обнаружить различие.
- **Observation** — нормализованные наблюдаемые результаты case, а не заранее написанное ожидание разработчика.
- **Evidence** — комплект входных cases, результатов запусков, команд, exit codes, diff, falsification results, ограничений и остаточных рисков.

Последовательность обязательна: inventory → preflight → выбор границы → immutable baseline → cases/guard → baseline run → проверка и falsification guard → подтверждение изменения пользователем → candidate → candidate run → comparison → evidence report. Read-only проверка готового diff не выполняет изменение candidate, но сохраняет требования к baseline, запускам и evidence.

Guard-owned артефакты размещаются в `.legacy-change-guard/` внутри целевого проекта. Неизменяемый baseline и falsification-копии размещаются во временном каталоге вне репозитория. Skill не изменяет `.gitignore` автоматически.

## 2. Границы MVP

### 2.1. Поддерживаемые проекты и сценарии

MVP поддерживает один автономный JavaScript/TypeScript-проект с одним корневым `package.json` и один автономный Python-проект с `pyproject.toml`/setup metadata или requirements, доступным runtime и уже настроенным toolchain. TypeScript выполняется только через существующие compiler/loader/scripts проекта; Python guards используют stdlib `unittest`.

| Интерфейс | Поддерживаемая граница | Обязательные наблюдения |
|---|---|---|
| `node_module` | Публичные функции, методы и классы CommonJS/ESM, включая sync, async и rejected promises | Return value либо ошибка, stdout, stderr и объявленные выходные файлы |
| `python_module` | Публичные Python functions, constructors, methods и async functions | Return value либо exception, stdout, stderr и объявленные выходные файлы |
| `cli` | Локальный CLI-процесс с arguments, stdin, environment и cwd | stdout, stderr, exit code, ошибка запуска и объявленные выходные файлы |
| `http` | Локальный in-process или loopback HTTP API | method, path, status, явно выбранные response headers, response body и ошибки |
| `react_dom` | React DOM в существующем DOM test environment | render, атрибуты, текст, события, состояние после события, ошибки и cleanup |

Для всех интерфейсов сохраняются planned/executed counts, timeout, teardown, seed/fake time при наличии, timezone, locale и контролируемые mocks. Реальные внешние сетевые запросы запрещены; сеть заменяется явными mocks. Существующие команды тестирования, сборки и typecheck обнаруживаются и используются без переписывания. Новые guard-тесты используют `node:test` и запускаются отдельно.

Пример поддерживаемой задачи: «Перед рефакторингом `calculateOrder` зафиксируй текущие return values и ошибки, затем сравни поведение после изменения».

### 2.2. Исключения

MVP не поддерживает:

- monorepo, workspaces и проекты с неоднозначным корнем пакета;
- реальный браузер, browser E2E, screenshots, layout и визуальное сравнение;
- production-сервисы, удалённые API и реальные внешние сетевые вызовы;
- автоматическую установку зависимостей и автоматическое изменение lockfile;
- неявную смену test runner или добавление нового TypeScript loader;
- произвольные внутренние функции как публичную границу без явного выбора пользователя;
- доказательство абсолютной эквивалентности: вывод ограничивается выполненными cases и задокументированными рисками.

Если необходимая runtime/dependency отсутствует, skill запрашивает разрешение на конкретное действие. При отказе возвращается `INCONCLUSIVE`, основной код и lockfile не изменяются. Неподдерживаемая граница не подменяется более удобной границей без согласования.

## 3. Триггеры скилла

### 3.1. Положительные триггеры

Skill должен активироваться, когда пользователь хочет сохранить или сравнить существующее наблюдаемое поведение legacy-кода вокруг изменения:

- characterization tests или behavior snapshot перед рефакторингом;
- безопасный рефакторинг без изменения публичного поведения;
- baseline/candidate comparison или regression guard;
- проверка готового diff на непреднамеренные изменения поведения;
- доказательство, что тесты способны поймать регрессию;
- остановка после создания защиты перед самостоятельным изменением кода;
- намеренное изменение поведения с одновременной проверкой отсутствия соседних регрессий.

Примеры запросов: «Сохрани поведение этого legacy CLI при рефакторинге», «Создай защиту и остановись до правок», «Проверь этот diff на регрессии, ничего не меняя».

### 3.2. Отрицательные триггеры

Skill не должен активироваться для:

- greenfield-разработки или написания обычных тестов для нового поведения;
- простого объяснения кода, архитектуры или ошибки;
- generic code review без сравнения поведения;
- обычного запуска существующих тестов, сборки или lint;
- добавления функциональности без задачи контроля соседнего поведения;
- performance benchmark без behavioral comparison;
- browser E2E, screenshots или production testing;
- routine dependency update, formatting или Git-операции.

Примеры неактивации: «Объясни этот модуль», «Запусти тесты», «Добавь новый endpoint», «Напиши тесты для нового компонента».

### 3.3. Неоднозначные запросы

Если намерение относится к сохранению поведения, но неизвестны граница, baseline, допустимые intentional diffs или режим read-only, skill задаёт конкретный вопрос. Если ответ недоступен либо конфигурация остаётся неоднозначной, итог — `INCONCLUSIVE`; произвольный выбор и изменения проекта запрещены.

Пример: «Сделай этот модуль безопаснее» недостаточен для активации полного workflow; нужно уточнить, требуется ли рефакторинг с сохранением поведения.

## 4. Статусы результата

Статусы присваиваются итогу отчёта и отдельным comparison cases. `GUARD_UNPROVEN` относится к итогу/guard, а не к отдельному наблюдению. Технический результат запуска (`COMPLETED`, `FAILED`, `TIMEOUT`, `NOT_RUN`) является отдельным полем и не подменяет итоговый статус.

| Статус | Однозначный критерий | Пример |
|---|---|---|
| `OBSERVED_EQUIVALENT` | Есть минимум один planned case; guard заморожен и доказан falsification; каждый planned case полностью выполнен на baseline и candidate; evidence полон; нормализованные observations всех cases равны; нестабильных и незапущенных cases нет | Одинаковые return value и ошибка для всех cases, контрольная регрессия обнаружена |
| `REGRESSION_DETECTED` | Минимум один надёжно выполненный baseline/candidate pair содержит воспроизводимое различие, не покрытое explicit intentional-change approval. Этот статус имеет приоритет над всеми остальными выводами | Изменился порядок скидок без объявления такого изменения |
| `INTENTIONAL_DIFF` | Все условия `OBSERVED_EQUIVALENT` выполнены, кроме равенства: есть минимум одно различие, каждое различие связано с отдельным явным описанием и подтверждением пользователя, а необъяснённых различий нет | Пользователь объявил новый текст ошибки; остальные каналы и cases совпали |
| `INCONCLUSIVE` | Нет доказанной необъяснённой регрессии, но невозможно выполнить условия другого терминального вывода: неоднозначный проект/baseline, отсутствует runtime/dependency, отказ пользователя, timeout, ноль выполненных cases, неполный pair, неполное evidence или нестабильность. Falsification при этом либо не запускался, либо не даёт основания для `GUARD_UNPROVEN` | DOM dependency отсутствует, установка не разрешена |
| `NOT_RUN` | Ни один baseline/candidate case не был запущен и не выполнялся анализ, который мог бы дать другой вывод: пользователь остановил работу до запуска либо граница неподдерживается. Неоднозначный preflight относится к `INCONCLUSIVE`, а не к этому статусу | Пользователь запросил только inventory и остановил workflow |
| `GUARD_UNPROVEN` | Обязательный falsification control был выполнен, но guard не обнаружил контрольную регрессию, либо доказанный guard/cases изменены без повторного доказательства. Нет необъяснённой регрессии с более высоким приоритетом | Контрольное изменение формата ошибки не поймано comparer/guard |

Правила агрегирования применяются сверху вниз:

1. Есть необъяснённая регрессия → `REGRESSION_DETECTED`.
2. Иначе обязательный falsification control не обнаружен или доказательство guard инвалидировано → `GUARD_UNPROVEN`.
3. Иначе есть неоднозначность, нестабильность, timeout, неполный pair, невыполненный planned case или неполное evidence → `INCONCLUSIVE`.
4. Иначе есть различия, и все они явно подтверждены как intentional → `INTENTIONAL_DIFF`.
5. Иначе все cases выполнены и равны, guard доказан → `OBSERVED_EQUIVALENT`.
6. `NOT_RUN` допустим только при отсутствии любых baseline/candidate запусков и отсутствии оснований для `INCONCLUSIVE`.

Повторный запуск не стирает исходное расхождение. Все attempts сохраняются; если результаты case различаются между attempts без объяснения, case нестабилен и итог не может быть успешным. Нулевое число executed cases, отсутствие falsification и технический exit code 0 сами по себе не являются успехом.

## 5. JSONL-контракт входных cases

### 5.1. Транспорт и общие поля

Файл `.legacy-change-guard/cases.jsonl` имеет кодировку UTF-8. Каждая непустая строка — самостоятельный JSON object без comments, trailing commas и внешнего array. Порядок строк не влияет на comparison; `case_id` уникален. Неизвестная major-версия схемы, дубликат ID или невалидная строка делают guard непригодным и приводят к `INCONCLUSIVE` до изменения основного кода.

Обязательные поля case:

| Поле | Тип | Правило |
|---|---|---|
| `schema_version` | string | Для MVP только `"1.0"` |
| `case_id` | string | Стабильный непустой ID; разрешены ASCII letters, digits, `.`, `_`, `-`, `/` |
| `interface` | enum | `node_module`, `python_module`, `cli`, `http`, `react_dom` |
| `target` | object | Декларативное описание вызова; executable JavaScript в JSON запрещён |
| `controls` | object | Timeout и все детерминирующие controls/mocks |
| `capture` | object | Каналы наблюдения, выбранные до baseline run |
| `tags` | array[string] | Необязательные классификационные метки, не влияющие на comparison |

`controls` всегда содержит `timeout_ms` (positive integer), `timezone`, `locale`, `random_seed` (integer или null), `fake_time` (RFC 3339 string или null), `network` и `filesystem`. `network.mode` равен `deny`; единственные разрешённые ответы — явные `routes` mocks. `filesystem` содержит declarative `reads` и `writes`; запись вне guard-owned temp sandbox запрещена. Null означает, что control не используется, а не что поведение оставлено случайным: если inventory/первый запуск выявляет неконтролируемые time/random/network effects, case требует mocks либо получает `INCONCLUSIVE`.

`capture` всегда содержит booleans `stdout` и `stderr`, массив относительных путей `output_files` и массив имён `http_headers`. Пустой capture не отменяет обязательные для интерфейса наблюдения. Добавление канала после baseline требует нового baseline/candidate pair и повторного falsification.

Обязательное содержимое `target`:

| Интерфейс | Поля |
|---|---|
| `node_module` | `module`, `export`, `kind` (`function`, `class_method`, `constructor`), `args`; для `class_method` также `constructor_args` и `method` |
| `python_module` | `module`, `export`, `kind` (`function`, `class_method`, `constructor`), `args`; для `class_method` также `constructor_args` и `method` |
| `cli` | `entry`, `args`, `stdin`, `cwd`, `env`; env — только явный allowlist без наследования secrets |
| `http` | `module`, `export`, `transport` (`in_process`, `loopback`), `method`, `path`, `headers`, `body`; lifecycle hooks принадлежат adapter config, а не исполняемому JSON |
| `react_dom` | `module`, `export`, `props`, `events`; каждый event содержит `target` (selector), `type` и declarative payload |

Все пути относительны корню проекта, используют `/` и не могут выходить за пределы проекта через `..`.

### 5.2. Пример корректного case

```json
{"schema_version":"1.0","case_id":"order/rounding","interface":"node_module","target":{"module":"src/order.js","export":"calculateOrder","kind":"function","args":[{"price":19.99,"quantity":3,"discount":0.1}]},"controls":{"timeout_ms":2000,"timezone":"UTC","locale":"en-US","random_seed":7,"fake_time":"2025-01-01T00:00:00.000Z","network":{"mode":"deny","routes":[]},"filesystem":{"reads":[],"writes":[]}},"capture":{"stdout":true,"stderr":true,"output_files":[],"http_headers":[]},"tags":["rounding","discount"]}
```

## 6. JSONL-контракт результатов

### 6.1. Структура записи

Каждый run создаёт отдельный `baseline.results.jsonl`, `candidate.results.jsonl` или `falsification.results.jsonl`. Одна строка соответствует одному attempt одного case. Отсутствующий case не материализуется как `null`: comparer использует planned cases и отмечает missing result.

Обязательные поля record:

| Поле | Тип | Правило |
|---|---|---|
| `schema_version` | string | `"1.0"` |
| `run_id` | string | ID родительского запуска |
| `case_id` | string | Должен существовать в замороженном `cases.jsonl` |
| `case_sha256` | string | SHA-256 canonical JSON исходного case; исключает подмену case между runs |
| `side` | enum | `baseline`, `candidate`, `falsification` |
| `attempt` | integer >= 1 | Номер попытки; все попытки сохраняются |
| `sequence` | integer >= 0 | Порядок взаимодействия внутри case; для простого вызова равен 0 |
| `execution` | object | Технический результат и timing |
| `observation` | object или null | Нормализованное поведение; null допустим только при отсутствии observation |
| `environment` | object | Runtime, versions, platform, timezone, locale, seed и fake time |
| `error` | object или null | Техническая ошибка harness; прикладная ошибка находится в `observation.outcome` |

`execution` содержит `status` (`COMPLETED`, `FAILED`, `TIMEOUT`, `NOT_RUN`), `started_at`, `duration_ms`, `exit_code` и `timed_out`. `COMPLETED` означает только успешное снятие observation, даже если приложение вернуло ошибку или CLI завершился ненулевым кодом. `FAILED` означает сбой harness/захвата. `exit_code` относится к case runner; прикладной CLI exit code находится в observation.

`observation` всегда содержит ключи `outcome`, `stdout`, `stderr`, `exit_code`, `output_files`, `http` и `dom`; неприменимые каналы имеют null либо пустое значение по типу. Это не разрешение отбрасывать применимый канал.

- `outcome`: `{ "type": "return" | "resolve" | "throw" | "reject" | "none", "value": ... }`; ошибки throw/reject кодируются как Error value. Для `class_method` дополнительно сохраняется normalized `instance` после вызова.
- `stdout`, `stderr`: строки с точными символами, включая newlines, либо null, если канал неприменим/не выбран.
- `exit_code`: число или null; для CLI обязателен при завершении процесса.
- `output_files`: массив `{ "path", "encoding", "content", "sha256", "missing" }`, отсортированный по path; encoding — `utf8` или `base64`. Если файла нет, `missing=true`, а encoding/content/hash равны null; missing file не подменяется пустым содержимым.
- `http`: null либо object с `method`, `path`, `status`, `headers`, `body`; contract headers ограничены capture allowlist.
- `dom`: null либо object с `initial`, `after_events` и `cleanup`; snapshots содержат выбранные text/attributes/state, а не screenshot/layout.

`environment` содержит как минимум `runtime`, `runtime_version`, `platform`, `timezone`, `locale`, `random_seed`, `fake_time` и `harness_version`. Полный process environment сохранять запрещено.

### 6.2. Пример корректного result

```json
{"schema_version":"1.0","run_id":"run-001","case_id":"order/rounding","case_sha256":"0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef","side":"baseline","attempt":1,"sequence":0,"execution":{"status":"COMPLETED","started_at":"2025-01-01T00:00:01.000Z","duration_ms":12,"exit_code":0,"timed_out":false},"observation":{"outcome":{"type":"return","value":{"total":53.97,"currency":"USD"}},"stdout":"","stderr":"","exit_code":null,"output_files":[],"http":null,"dom":null},"environment":{"runtime":"node","runtime_version":"20.11.0","platform":"win32","timezone":"UTC","locale":"en-US","random_seed":7,"fake_time":"2025-01-01T00:00:00.000Z","harness_version":"1.0"},"error":null}
```

## 7. Детерминированное сравнение и нормализация

### 7.1. Сопоставление records

Comparer сопоставляет baseline/candidate по `case_id`, `sequence` и согласованному `attempt`, а не по порядку строк. Он проверяет совпадение `case_sha256`, `harness_version`, controls и capture contract. Разные case/harness hashes не сравниваются как behavior diff: результат `INCONCLUSIVE` или `GUARD_UNPROVEN`, если инвалидирован уже доказанный guard.

Ключи объектов сортируются по Unicode code point. Порядок массивов сохраняется и влияет на равенство. Порядок JSONL records и JSON object keys на равенство не влияет. Повторяющиеся записи с одинаковыми `(run_id, case_id, side, attempt, sequence)` являются ошибкой evidence.

Diff path использует JSON Pointer (RFC 6901). Каждое различие содержит `path`, `before`, `after`, `before_present`, `after_present`; отсутствие свойства отличается от `undefined`. Пустой diff допустим только для полных и согласованных pairs. Один intentional change разрешает только перечисленные paths/cases и не скрывает другие различия.

### 7.2. Tagged representation специальных значений

До сериализации значения преобразуются рекурсивно. Не допускается использовать обычный `JSON.stringify` без replacer/normalizer.

| Значение | Каноническое представление |
|---|---|
| `undefined` | `{"$lcg":"undefined"}` |
| `NaN` | `{"$lcg":"number","value":"NaN"}` |
| `Infinity`, `-Infinity` | `{"$lcg":"number","value":"Infinity"}` либо `"-Infinity"` |
| `-0` | `{"$lcg":"number","value":"-0"}` |
| `bigint` | `{"$lcg":"bigint","value":"123"}` — decimal string без `n` |
| valid `Date` | `{"$lcg":"date","value":"2025-01-01T00:00:00.000Z"}` |
| invalid `Date` | `{"$lcg":"date","value":"Invalid Date"}` |
| `Error` и наследники | `{"$lcg":"error","name","message","code","properties","cause"}`; отсутствующие code/cause — null |
| circular reference | `{"$lcg":"circular","path":"$.items[0]"}` — JSON Pointer на первый активный ancestor |
| binary bytes | `{"$lcg":"bytes","encoding":"base64","value":"..."}` |
| class instance | `{"$lcg":"class_instance","name":"Order","properties":{...}}` — имя класса и sorted own enumerable properties, кроме служебного `constructor`; private/internal fields не захватываются |
| Python `Decimal` | `{"$lcg":"decimal","value":"19.995"}` |
| Python `datetime`/`time` | `{"$lcg":"datetime","value":"2025-01-01T00:00:00+00:00"}` либо `time` с ISO string |
| Python `tuple`/`set` | `{"$lcg":"tuple","items":[...]}` либо `set` с canonically sorted items |
| Python mapping с non-string keys | `{"$lcg":"mapping","entries":[[normalized_key,normalized_value],...]}` |

Обычный object, у которого есть собственный ключ `$lcg`, экранируется как `{"$lcg":"object","entries":[[key,value],...]}` с отсортированными keys, чтобы его нельзя было спутать с tag. Array holes кодируются `{"$lcg":"hole"}` и отличаются от `undefined`.

Обычные finite numbers остаются JSON numbers и сравниваются по числовому значению IEEE 754; `1` и `1.0` равны. Strings сравниваются точно, без Unicode/newline normalization. Plain object prototypes не учитываются, если adapter не объявил отдельный tag. Date не преобразуется через пользовательский `toJSON`.

Для Error в comparison входят `name`, `message`, `code`, sorted own enumerable `properties` и рекурсивный `cause`. Stack может сохраняться отдельно в raw evidence после удаления абсолютных/temp paths, но по умолчанию не участвует в behavior diff. Изменение name/message/code/properties/cause является различием.

Function, symbol, WeakMap и другие значения без явного tag не заменяются на null и не считаются равными: case получает `INCONCLUSIVE` с limitation. Class instances используют версионированный `class_instance` tag. Map и Set остаются неподдерживаемыми до отдельного tag; typed arrays и Buffer кодируются как bytes.

### 7.3. Нормализация интерфейсных каналов

- stdout/stderr и текстовые файлы сравниваются точно; автоматического trim и newline normalization нет. Абсолютный путь guard-owned case sandbox заменяется на `<PROJECT>` перед сравнением, поскольку он machine-specific metadata; остальное содержимое, включая newlines, сохраняется точно.
- Output file paths относительны sandbox и сортируются; content hash и bytes/content должны соответствовать друг другу.
- HTTP header names приводятся к lowercase и сортируются; порядок repeated values сохраняется. Сравниваются только заранее объявленные contract headers. `date`, `request-id` и другие volatile headers не включаются автоматически.
- JSON response body нормализуется рекурсивно; text сравнивается точно; binary кодируется base64. Content-Type определяет decoding и сам должен быть захвачен, если объявлен контрактным.
- DOM сравнивается только по заранее выбранным selector/text/attributes/state и порядку events. Generated IDs должны контролироваться mock либо case остаётся `INCONCLUSIVE`; скрытая фильтрация различий запрещена.
- Timing, run IDs, absolute paths, temp paths, stack traces и durations являются metadata и не входят в behavior diff. Они не удаляются из evidence целиком.
- Environment сохраняется только через allowlist. Secrets должны не попадать в capture; redaction фиксируется как event в evidence, а не используется для сокрытия behavior diff.

Пример: два results с observations `{"b":[1,2],"a":NaN}` и `{"a":NaN,"b":[1,2]}` после tagged normalization равны. Если второй массив `[2,1]`, diff содержит `/outcome/value/b/0` и `/outcome/value/b/1`; NaN остаётся tagged number, а не null.

## 8. Evidence schema

### 8.1. Обязательная структура `report.json`

Evidence report находится в `.legacy-change-guard/runs/<run_id>/report.json` и `report.md`. JSON — нормативный источник; Markdown обязан отображать тот же status, cases, commands, exit codes, differences, falsification, limitations и residual risks. `NOT_RUN`, `INCONCLUSIVE` и `GUARD_UNPROVEN` визуально и машинно не считаются success.

| Поле | Обязательное содержимое |
|---|---|
| `schema_version` | `"1.0"` |
| `run_id`, `created_at`, `language` | Уникальный run, RFC 3339 timestamp, `ru` или `en` |
| `status` | Один из шести итоговых статусов по правилам раздела 4 |
| `project` | Относительный root, package manager, Node/Python versions, Git presence/head/dirty; без абсолютного machine path |
| `baseline` | Выбранный source, content/tree hash, `immutable_copy`, timestamp; uncommitted state отражён явно |
| `candidate` | Content/tree hash либо null до candidate |
| `changed_files` | Отсортированные project-relative source files, изменённые между baseline и candidate; optional для совместимости со старыми reports |
| `guard` | Harness version, cases/guard hashes, `frozen`, `valid`, history изменений guard |
| `cases` | Planned/executed counts по sides, missing и unstable IDs |
| `commands` | Массив argv, relative cwd, side/purpose, allowlisted env, start/duration, exit code, timeout и log path |
| `existing_tests` | Отдельный `PASSED`, `FAILED`, `NOT_RUN` или `INCONCLUSIVE` и command IDs |
| `comparisons` | Массив case status, attempts и differences; missing pair не исчезает |
| `falsification` | `required` и controls с description, mutation hash, target cases, detected/status и evidence links |
| `approvals` | Подтверждения source edit, dependency/lockfile и других разрешённых действий; пустой массив, если их не было |
| `intentional_changes` | ID, description, user approval ID, case IDs и разрешённые diff paths |
| `limitations`, `residual_risks` | Массивы человекочитаемых строк; непокрытое поведение не скрывается |
| `artifacts` | Массив path/SHA-256/required для cases, results, commands logs, diff и Markdown report; сам `report.json` не хеширует себя |

Для falsification control status равен `DETECTED`, `MISSED` или `NOT_RUN`. `DETECTED` требует ненулевого guard exit code либо явного comparer mismatch на ожидаемом mutation; просто успешное выполнение mutation не засчитывается. `MISSED` обязательного control ведёт к `GUARD_UNPROVEN`. `NOT_RUN` обязательного control ведёт к `INCONCLUSIVE`, если нет регрессии с более высоким приоритетом.

Evidence считается полным только если: существуют и совпадают по hash все required artifacts; planned IDs согласованы с results/comparisons; counts сходятся; все команды имеют exit code/timeout; baseline immutable; guard hashes совпадают во всех pairs; каждый intentional diff ссылается на approval; нет необъяснённых missing results. Внутренне противоречивый report получает `INCONCLUSIVE`, а не успешный статус.

### 8.2. Пример корректного evidence report

Пример описывает один эквивалентный case и один обнаруженный falsification control. Hash-строки сокращены только визуально быть не должны: ниже используются полные 64-символьные значения.

```json
{
  "schema_version": "1.0",
  "run_id": "run-001",
  "created_at": "2025-01-01T00:10:00.000Z",
  "language": "ru",
  "status": "OBSERVED_EQUIVALENT",
  "project": {
    "root": ".",
    "package_manager": "npm",
    "node_version": "20.11.0",
    "python_version": "3.12.1",
    "git": {"present": true, "head": "dddddddddddddddddddddddddddddddddddddddd", "dirty": false}
  },
  "baseline": {"source": "working_tree", "tree_hash": "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee", "immutable_copy": true, "created_at": "2025-01-01T00:00:00.000Z", "includes_uncommitted": false},
  "candidate": {"tree_hash": "ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff"},
  "guard": {"harness_version": "1.0", "cases_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "guard_sha256": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", "frozen": true, "valid": true, "history": []},
  "cases": {"planned": 1, "baseline_executed": 1, "candidate_executed": 1, "missing": [], "unstable": []},
  "commands": [
    {"id": "cmd-baseline", "purpose": "guard", "side": "baseline", "argv": ["node", "--test", ".legacy-change-guard/guard/order.test.mjs"], "cwd": ".", "env": {"TZ": "UTC"}, "started_at": "2025-01-01T00:00:01.000Z", "duration_ms": 120, "exit_code": 0, "timed_out": false, "log": "commands/baseline.log"},
    {"id": "cmd-falsification", "purpose": "falsification", "side": "falsification", "argv": ["node", "--test", ".legacy-change-guard/guard/order.test.mjs"], "cwd": ".", "env": {"TZ": "UTC"}, "started_at": "2025-01-01T00:02:00.000Z", "duration_ms": 121, "exit_code": 1, "timed_out": false, "log": "commands/falsification.log"},
    {"id": "cmd-candidate", "purpose": "guard", "side": "candidate", "argv": ["node", "--test", ".legacy-change-guard/guard/order.test.mjs"], "cwd": ".", "env": {"TZ": "UTC"}, "started_at": "2025-01-01T00:05:00.000Z", "duration_ms": 119, "exit_code": 0, "timed_out": false, "log": "commands/candidate.log"}
  ],
  "existing_tests": {"status": "NOT_RUN", "command_ids": []},
  "comparisons": [
    {"case_id": "order/rounding", "status": "OBSERVED_EQUIVALENT", "attempts": {"baseline": [1], "candidate": [1]}, "differences": []}
  ],
  "falsification": {
    "required": true,
    "controls": [
      {"control_id": "rounding-mutation", "description": "Изменить округление total во временной копии", "mutation_hash": "9999999999999999999999999999999999999999999999999999999999999999", "target_case_ids": ["order/rounding"], "detected": true, "status": "DETECTED", "evidence": ["cmd-falsification", "falsification.results.jsonl"]}
    ]
  },
  "approvals": [
    {"id": "approval-source-1", "action": "source_edit", "scope": "Рефакторинг calculateOrder без изменения поведения", "confirmed_at": "2025-01-01T00:03:00.000Z"}
  ],
  "intentional_changes": [],
  "limitations": ["Существующие тесты проекта не запускались."],
  "residual_risks": ["Эквивалентность подтверждена только для case order/rounding."],
  "artifacts": [
    {"path": "cases.jsonl", "sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "required": true},
    {"path": "guard/order.test.mjs", "sha256": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", "required": true},
    {"path": "baseline.results.jsonl", "sha256": "1111111111111111111111111111111111111111111111111111111111111111", "required": true},
    {"path": "candidate.results.jsonl", "sha256": "2222222222222222222222222222222222222222222222222222222222222222", "required": true},
    {"path": "falsification.results.jsonl", "sha256": "3333333333333333333333333333333333333333333333333333333333333333", "required": true},
    {"path": "commands/baseline.log", "sha256": "4444444444444444444444444444444444444444444444444444444444444444", "required": true},
    {"path": "commands/falsification.log", "sha256": "5555555555555555555555555555555555555555555555555555555555555555", "required": true},
    {"path": "commands/candidate.log", "sha256": "6666666666666666666666666666666666666666666666666666666666666666", "required": true},
    {"path": "diff.json", "sha256": "7777777777777777777777777777777777777777777777777777777777777777", "required": true},
    {"path": "report.md", "sha256": "8888888888888888888888888888888888888888888888888888888888888888", "required": true}
  ]
}
```

## 9. Матрица разрешений

«Read-only» означает read-only для основного кода, существующих tests/config, зависимостей и Git. Новые guard-owned tests, fixtures, reports и временные копии в этом режиме создавать можно, если пользователь запросил проверку поведения. Preflight до выбора границы строго не создаёт и не изменяет файлы проекта.

| Объект / действие | Preflight | Создание и проверка guard | После подтверждения source plan | Read-only проверка diff |
|---|---|---|---|---|
| Чтение source/config/lockfile, inventory, `git status/diff/log/show` | Разрешено | Разрешено | Разрешено | Разрешено |
| Создание новых tests/fixtures только в `.legacy-change-guard/` | Запрещено | Разрешено | Разрешено только как новая версия guard с повторным proof | Разрешено |
| Изменение guard до freeze | Запрещено | Разрешено в рамках authoring текущего guard | Только с invalidation и повторным baseline/falsification | Только с invalidation и повторным baseline/falsification |
| Изменение frozen guard/cases или expected observations | Запрещено | Запрещено без invalidation, history и повторного proof | Запрещено без invalidation, history и повторного proof | Запрещено без invalidation, history и повторного proof |
| Существующие tests: запуск | Запрещено на строгом preflight; после него отдельной командой | Разрешено отдельно от guard | Разрешено отдельно от guard | Разрешено отдельно от guard |
| Существующие tests: создание/изменение/удаление/ослабление | Запрещено | Запрещено | Запрещено | Запрещено |
| Основной код и существующая config | Запрещено | Запрещено | Разрешено только в явно подтверждённом scope после `guard.valid=true` | Запрещено |
| Guard-owned reports/logs/results | Запрещено в проекте | Разрешено создавать; frozen artifacts не перезаписывать | Разрешено создавать новые run artifacts | Разрешено |
| Immutable baseline/falsification temp copies вне репозитория | Разрешено только после выбора границы, не в preflight | Разрешено; baseline source не изменять | Разрешено; baseline source не изменять | Разрешено |
| Dependency install/remove/update, lockfile, test scripts, новый loader | Запрещено | Только после отдельного явного разрешения на конкретную команду; иначе `INCONCLUSIVE` | Требует отдельного разрешения, source approval его не покрывает | Только после отдельного явного разрешения; по умолчанию запрещено |
| `git commit`, `push`, `reset`, `clean`, `checkout`, `switch`, branch mutation | Запрещено | Запрещено | Запрещено в рамках skill | Запрещено |
| Внешняя сеть и production | Запрещено | Запрещено; только явные mocks | Запрещено; только явные mocks | Запрещено |

Дополнительные правила:

- Skill не выполняет Git-mutating operations даже как «удобный» побочный шаг. Пользователь может выполнить их самостоятельно вне workflow.
- Нельзя менять основной код при failing baseline guard, нулевом числе executed cases, отсутствии обязательного falsification, `GUARD_UNPROVEN` либо неоднозначном baseline.
- Разрешения не наследуются: согласие на source edit не разрешает dependency install, lockfile, Git или изменение существующих tests.
- При отказе пользователя запрещённый этап пропускается, baseline и report сохраняются, статус выбирается по разделу 4. Основной код не изменяется.
- Удаление артефактов skill не выполняет автоматически. До freeze можно перезаписывать только newly-created authoring files текущего guard; после freeze создаётся новый run/version.

### 9.1. Изменение guard после baseline

Любое изменение cases, harness, capture contract или expected baseline observations после freeze:

1. записывает в `guard.history` старый/новый hash, timestamp, причину и инициатора;
2. устанавливает `guard.valid=false`;
3. требует нового baseline run и falsification pass;
4. требует повторного candidate run для валидного comparison;
5. не может ретроактивно превращать уже найденный regression в `INTENTIONAL_DIFF` без отдельного user approval, зафиксированного в evidence.

Обновление expected observations под candidate в том же comparison запрещено. Для принятия candidate как нового baseline требуется отдельный явно обозначенный workflow; прежний report остаётся неизменным.

Пример разрешённого действия: после успешного baseline run и `DETECTED` falsification пользователь подтверждает рефакторинг `src/order.js`; agent меняет только этот файл и не трогает tests/dependencies/Git.

Пример запрещённого действия: candidate выдал другой rounding, и agent изменил expected value в guard, чтобы получить exit code 0. Такой guard невалиден; исходное различие должно остаться в report.

## 10. Согласованность контрактов MVP

- Все четыре интерфейса используют один case/result/evidence envelope и один `node:test` adapter; существующие test commands не переписываются.
- Для TypeScript используется существующий toolchain. Отсутствующий loader/DOM dependency не устанавливается без отдельного разрешения; отказ ведёт к `INCONCLUSIVE` до source edit.
- Baseline и candidate используют одинаковые `case_sha256` и `harness_version`; baseline всегда остаётся immutable.
- Guard считается доказанным только после выполненного и обнаруженного falsification control. Технический exit code 0 без cases или mismatch не является доказательством.
- Прикладные throw/reject и CLI nonzero exit code являются наблюдаемым поведением, а не автоматически техническим сбоем harness.
- Специальные значения и missing results не превращаются в null без различия; неподдерживаемые значения ведут к `INCONCLUSIVE`.
- `REGRESSION_DETECTED`, `INTENTIONAL_DIFF`, `INCONCLUSIVE`, `NOT_RUN` и `GUARD_UNPROVEN` не отображаются как `OBSERVED_EQUIVALENT` или общий success.
- Каждый intentional diff требует отдельного описания, user approval и ограниченного списка case/paths; соседние differences остаются регрессиями.
- Git используется только для read-only inventory/hashing; baseline строится из точного working tree, включая uncommitted changes. При отсутствии Git используется content hash копии.
- Все run artifacts создаются в `.legacy-change-guard/runs/<run_id>/`; frozen cases и guard snapshot копируются в run directory. Внешние temp paths в портативный report не попадают.
- JSON keys/statuses одинаковы для русского и английского отчётов; меняется только человекочитаемый текст.

## 11. Критерий завершения этапа 1

Пользователь утвердил границы, triggers, статусы, case/result JSONL, normalization, evidence schema и permission matrix. Документ является нормативным reference начиная с этапа 2; изменения контрактов в следующих этапах должны явно обновлять этот документ и примеры.
