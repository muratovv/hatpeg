# Event DSL: плоские YAML-правила

## Статус

Черновик CONS-007. Семантика `Wrap`, двухфазное исполнение и материализация
описаны в `docs/adr/0002-action-wrappers.md`.

## Верхнеуровневая схема правила

| Поле      | Значение                                                                                |
| --------- | --------------------------------------------------------------------------------------- |
| `on`      | Список альтернативных selectors; правило активируется не больше одного раза на событие. |
| `policy`  | `fail_closed` или `fail_open` для ошибки обёртки.                                       |
| `steps`   | Плоский последовательный список проверок, consent и handlers.                           |
| `on_ok`   | Необязательный последний handler; не требуется для продолжения.                         |
| `on_fail` | Feedback/audit после отказа или ошибки; не выбирает исход заново.                       |

Других обязательных полей нет. Compiler создаёт внутренний ID из component, пути и
номера правила. Этот ID используется для детерминированного порядка, diagnostics и
audit и не задаётся автором DSL.

После успешного последнего шага движок автоматически продолжает цепочку. Отдельное
поле или передача действия handler для этого не нужны.

```text
Wrap(T, None) → T_RES
Wrap(T, V)    → Variant<T_RES, WRAP_RES>
no match      → правило отсутствует в V
```

## Носитель в ai-hats

DSL встраивается в Markdown rule или skill по образцу текущих consent-правил.
Ai-hats frontmatter управляет материализацией, YAML-блок `rules` — поведением:

```markdown
---
schema_version: 1
type: prompt
block: RULES
heading: rack-consent
---

---
schema: 1
rules:
  - on: # Условия, при которых создаётся wrapper.
      - matcher: ../rack_matcher.py # Внешняя предметная проверка действия.
        match: # Непрозрачные для ядра параметры matcher.
          from: plan
          to: execute
        timeout: 30s # Обязательный предел работы matcher.
    policy: fail_closed # Ошибка обёртки запрещает исходное действие.
    steps: # Проверки выполняются последовательно.
      - run: ../consent.sh # Handler только проверяет proof.
        args: [check_proof, "{{ input }}"]
        timeout: 30s
    on_fail: # Feedback не изменяет уже выбранный отказ.
      run: ../hint.sh
      args: ["{{ input }}"]
      timeout: 30s
---
```

Один источник может содержать несколько правил. На build-фазе все блоки собираются
в общий immutable ruleset; runtime не читает Markdown заново.

## ON и Matching

### Альтернативы и пересечения

Несколько элементов `on` связаны через OR. Поля внутри одного selector связаны через
AND. Если событие совпало с несколькими правилами, выполняются все в каноническом
порядке внутренних ID. Продолжение между правилами неявное.

### Match all

Самый широкий встроенный selector — `match: "*"`:

```yaml
on:
  - match: "*"
```

Он совпадает с каждым `T`, которое харнесс передал в adapter. Это не утверждение, что
adapter уже покрывает все возможные источники событий.

### Семантические действия

Встроенный selector выбирает нормализованное действие адаптера:

```yaml
on:
  - action: git.write
```

Ядро знает только имя действия. Предметная проверка его payload выносится в custom
matcher.

### Custom matcher

`matcher` — внешний executable с произвольными для ядра параметрами `match`:

```yaml
on:
  - matcher: ../rack_matcher.py
    match:
      from: plan
      to: execute
    timeout: 30s
```

Движок запускает matcher через direct exec и передаёт два явных JSON-аргумента:
`match` и read-only descriptor действия, включающий `input`. Концептуально это
`rack_matcher <match-json> <action-json>`, без shell и без continuation.

Контракт результата:

- exit `0` — совпало, правило входит в композицию;
- exit `1` — не совпало, правило пропускается;
- другой exit, timeout или spawn failure — ошибка, далее действует `policy`.

Отсутствие нужного поля, несовместимый тип, ошибка вычисления выражения или
нормализации пути — selector error, а не no match. Это относится ко встроенным и
custom selectors. Любая ошибка selector происходит до создания wrapper: при
`fail_open` правило пропускается с аудитом, при `fail_closed` движок возвращает
`WRAP_RES(error)`; `on_fail` в обоих случаях не вызывается.

### Выражения

Безопасное выражение записывается в `match.expr`:

```yaml
on:
  - action: context.threshold
    match:
      expr: input.percent >= 80
```

```yaml
on:
  - action: session.resume
    match:
      expr: input.reason in ["context_80", "handoff_failed"]
```

Выражения поддерживают обращения к полям, литералы, сравнения, `and`/`or`/`not` и
`in`. Они не вызывают shell и произвольные функции. Отдельного фильтра `when` нет.

### Инструменты и команды

`tool` выбирает исходный инструмент харнесса. Для Bash доступны нормализованный
`argv` и исходная `command`:

```yaml
on:
  - tool: Bash
    match:
      argv:
        contains: force
```

```yaml
on:
  - tool: Bash
    match:
      command:
        regex: '(^|\s)force($|\s)'
```

`argv.prefix` и `argv.contains` сравнивают целые токены и предпочтительнее regex
по строке. `command.regex` используется, когда структуры
argv недостаточно. Regex — RE2-совместимое выражение без произвольного кода и
backtracking-зависимых конструкций.

Для инструмента без дополнительного фильтра matcher опускается:

```yaml
on:
  - tool: AskUserQuestion
```

### Пути и содержимое

Путь — отдельный встроенный matcher, а не regex по всему tool input:

```yaml
on:
  - tool: Write
    match:
      path:
        glob: "grafana/**"
      content:
        regex: "^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
```

Поддерживается `path.glob`. Перед сопоставлением adapter нормализует разделители и
`.`/`..`. `glob` работает относительно корня проекта, если адаптер не передал другой
явный root.

Для проверок realpath, symlink и shell-перенаправлений используется custom `matcher`,
потому что они зависят от состояния проекта, а не только от payload.

## Переменные и подстановка

### Базовые переменные

| Переменная | Содержимое                                                                |
| ---------- | ------------------------------------------------------------------------- |
| `input`    | Исходный tool input или event payload; при сериализации — JSON.           |
| `action`   | Read-only descriptor действия; `action.display` — человекочитаемое имя.   |
| `results`  | Результаты предыдущих шагов по их явному `id`.                            |
| `error`    | Структура текущей ошибки или отказа в `on_fail`, включая `error.message`. |

`action` не является continuation: его нельзя вызвать или передать handler для
исполнения. Continuation существует только как opaque one-shot capability внутри
движка. Другие неявные переменные DSL не предоставляет. Данные из окружения процесса
и состояния проекта получает custom handler.

### Синтаксис подстановки

В строках YAML используется `{{ expression }}`:

```yaml
title: "Разрешить {{ action.display }}"
args: ["{{ input.digest }}", "{{ input.path }}"]
```

Подстановка в `args`, `env` и заголовках не запускает shell и не выполняет код.
`args` всегда является списком отдельных значений; объект, включая `results.answer`,
сериализуется в один JSON-аргумент. Неявного `eval`, разбиения строки по пробелам и
подстановки переменных окружения нет.

## Подключение внешних handlers

Handler — исполняемый файл из materialized rule/skill или именованный handler
подключённого компонента:

```yaml
- id: lint
  run: ../handlers/lint.sh
  args: ["{{ input.change.tree }}"]
  env:
    TREE: "{{ input.change.tree }}"
    OPERATION: "{{ input.operation }}"
  timeout: 60s
```

`args` и `env` перечисляют все DSL-значения, которые получает процесс. Например,
исходный `INPUT` передаётся в окружении только явно:

```yaml
env:
  INPUT: "{{ input }}"
```

Движок запускает executable напрямую, без неявной shell-обёртки. Reference на
`run`/`matcher` разрешается на build-фазе относительно component root и сохраняется
в snapshot как абсолютный путь. Это не определяет cwd процесса.

Runtime `cwd` — корень checkout, к которому относится текущее `T`; его передаёт
adapter. Для события вне checkout используется явный session root. Отдельного `cwd`
override в DSL нет. `timeout` обязателен для внешнего процесса.

Для `run` exit `0` означает успех, другой нормально полученный exit — осмысленный
отказ, который не обходит `on_fail` даже при `fail_open`. Timeout,
spawn failure и нарушение контракта результата — ошибки обёртки, к которым
применяется `policy`. Именованный adapter handler дополнительно может вернуть
типизированный `WRAP_RES`, например остановку сессии.

Результат доступен следующим шагам:

```yaml
results.lint.status
results.lint.stdout
results.lint.stderr
```

## Timeout

`timeout` — обязательная duration-строка для external matcher, `run`, adapter-wrapper
и каждого `on_ok`/`on_fail` handler:

```yaml
timeout: 500ms
timeout: 30s
timeout: 2m
```

Формат — положительное целое и единица `ms`, `s` или `m`: `[1-9][0-9]*(ms|s|m)`.
Других единиц, дробных значений, нуля и значения по умолчанию нет. YAML не задаёт
единицы сам: вся строка передаётся в общий duration parser на build-фазе.

Таймер запускается непосредственно перед spawn процесса или вызовом adapter-wrapper
и включает запуск, выполнение и ожидание ответа. Это бюджет одного вызова, а не всей
цепочки. Для внешнего процесса истечение timeout прерывает ожидание и завершает его;
повторной попытки движок не делает.

При истечении создаётся внутренний `TimeoutError`. Он не уходит наружу как
необработанное исключение, а нормализуется в `error`:

```yaml
error:
  kind: timeout
  message: "handler exceeded 30s"
  timeout: "30s"
```

Дальше действует обычная семантика ошибок:

- timeout matcher — selector error: `fail_open` пропускает правило с аудитом,
  `fail_closed` возвращает `WRAP_RES(error)`; `on_fail` не вызывается;
- timeout `run`, `on_ok` или question-wrapper — wrapper error: движок выполняет
  `on_fail`, затем при `fail_closed` возвращает `WRAP_RES(error)`, а при `fail_open`
  вызывает implicit next;
- timeout самого `on_fail` журналируется, повторный `on_fail` не вызывается и уже
  выбранный исход не меняется.

Timeout никогда не означает no match или осмысленный refusal. При `fail_closed`
исходное `T` после timeout не выполняется. `ask_consent` не получает такой timeout:
ожиданием человека управляет permission dialog харнесса.

## Диалоги

### ASK_CONSENT

`ask_consent` поднимает permission dialog харнесса:

```yaml
- ask_consent:
    title: "Разрешить {{ action.display }}"
```

После разрешения движок продолжает цепочку автоматически. Адресат в DSL не
указывается. Если диалог требует rewrite, adapter создаёт новое действие `T'` с явным
execution plan оставшихся шагов и исходного `T` либо отклоняет конструкцию по
capability. Это не сериализация opaque `next`: первый runtime завершается
`WRAP_RES(rewrite)`, не вызывая `T`, а `T'` исполняется как отдельный вызов.

### ASK_USER_QUESTION — отдельный adapter-wrapper

`ask_user_question` не встраивается в движок. Поверхностный DSL-compiler переводит
его в adapter-wrapper — именованный handler с доступом к question API харнесса, а не
новый вид `V`. Используется обычный handler-контракт; ядро не знает о вопросах,
options и семантике ответов. Ниже показан фрагмент правила, а не standalone rule:

```yaml
steps:
  - id: answer
    ask_user_question:
      title: "Выберите дальнейшее действие"
      questions:
        - id: decision
          question: "Что делать после handoff?"
          options: ["resume", "stop"]
    timeout: 30s
on_ok:
  run: session.apply_answer
  args: ["{{ results.answer }}"]
  timeout: 30s
```

Wrapper поднимает question dialog харнесса. Полученный ответ — успешный результат
шага; отмена или ошибка диалога ведут в `on_fail`. Ответ сам не выбирает continuation:
его интерпретирует явный `on_ok` handler. Обычный успех этого handler означает, что
движок вызовет implicit next; `WRAP_RES` завершает цепочку. Если харнесс не поддерживает
question dialog, wrapper возвращает capability error, а не молчаливый allow.

## ON_OK и ON_FAIL

`on_ok` отсутствует в обычном правиле: после успешных `steps` движок сам вызывает
следующий wrapper или исходное действие. Необязательный `on_ok` добавляет последний
handler, например аудит:

```yaml
on_ok:
  run: ../handlers/audit.sh
  args: ["{{ results.lint.status }}"]
  timeout: 30s
```

После его успеха продолжение также автоматическое. Чтобы завершить цепочку без
исходного действия, именованный adapter handler возвращает `WRAP_RES`.

`on_fail` задаёт feedback/audit после отказа или ошибки:

```yaml
on_fail:
  run: ../hint.sh
  args: ["{{ input }}", "{{ error.message }}"]
  timeout: 30s
```

Порядок однозначен:

- refusal проверки или человека → `on_fail`, затем исходный `WRAP_RES(refusal)`;
- ошибка обёртки + `fail_closed` → `on_fail`, затем `WRAP_RES(error)`;
- ошибка обёртки + `fail_open` → `on_fail`, затем implicit continuation;
- ошибка самого `on_fail` журналируется и не меняет уже выбранный исход.

Осмысленный refusal никогда не приводит к выполнению действия.

## Примеры

Все пути handlers ниже иллюстрируют подключение внешних скриптов. Их реализация не
входит в CONS-007 и не встроена в движок.

### POC: логирование всех действий сессии

```yaml
rules:
  - on:
      - match: "*"
    policy: fail_open
    steps:
      - run: session.log
        args: [--payload, metadata, --, "{{ action.display }}", "{{ input }}"]
        timeout: 500ms
```

`session.log` — именованный adapter handler, который пишет одну `audit-events/v1` JSONL
запись для каждого normalized tool payload, прошедшего через adapter. По умолчанию артефакт —
`<session_dir>/audit-events.jsonl`; YAML `--output` и launch env
`AI_HATS_AUDIT_EVENTS_LOG_PATH` могут переопределить путь, причём env имеет приоритет.
Metadata mode не пишет raw input/response; full mode включается только явно через
`--payload full` или `AI_HATS_AUDIT_EVENTS_PAYLOAD=full`. Launch identity находится в nested
`session`. PostToolUse содержит `time.date_start` из Pre и monotonic `time.duration_ms` при
достоверной correlation по provider call id; при её отсутствии оба значения null, а
`time.status` содержит reason. `fail_open` не позволяет сломанному логгеру блокировать
исходное действие.

### Consent gate и защищённое действие

```yaml
rules:
  - on:
      - tool: Bash
        match:
          argv:
            prefix: [consent]
    policy: fail_closed
    steps:
      - ask_consent:
          title: "Разрешить {{ action.display }}"
    on_fail:
      run: ../log
      args: [fail_consent, "{{ input }}"]
      timeout: 30s
```

```yaml
rules:
  - on:
      - action: git.write
    policy: fail_closed
    steps:
      - run: ../consent.sh
        args: [check_proof, "{{ input }}"]
        timeout: 30s
    on_fail:
      run: ../hint.sh
      args: ["{{ input }}"]
      timeout: 30s
```

Первый блок оборачивает существующий `consent` writer: после approval rewritten
action выполняет writer и пишет proof. Во втором `check_proof` только проверяет
доказательство; implicit continuation затем выполняет git один раз. Внешние
handlers не выполняют исходное действие.

### Rack transitions

```yaml
rules:
  - on:
      - matcher: ../rack_matcher.py
        match:
          from: plan
          to: execute
        timeout: 30s
      - matcher: ../rack_matcher.py
        match:
          to: done
        timeout: 30s
    policy: fail_closed
    steps:
      - run: ../consent.sh
        args: [check_proof, "{{ input }}"]
        timeout: 30s
    on_fail:
      run: ../hint.sh
      args: ["{{ input }}"]
      timeout: 30s
```

Отдельное действие `consent rack.<transition> ...` проходит через consent writer flow
из первого примера и создаёт proof. Это правило только проверяет proof; implicit
continuation затем выполняет rack один раз. `--force` относится к rack FSM и не
отключает проверку. Прямой `ask_consent` на protected rack action — отдельный flow,
которому нужен adapter с rewrite в `T'` и explicit execution plan; для compatibility
slice он не используется и переписывания rack не требуется.

### Линтер перед wt.merge

Непосредственный запуск:

```yaml
rules:
  - on:
      - action: wt.merge
    policy: fail_closed
    steps:
      - run: quality.lint
        args: ["{{ input.change.tree }}"]
        timeout: 2m
    on_fail:
      run: ../hint.sh
      args: ["{{ input }}", "{{ error.message }}"]
      timeout: 30s
```

Проверка заранее полученного доказательства:

```yaml
rules:
  - on:
      - action: wt.merge
    policy: fail_closed
    steps:
      - run: quality.lint
        args: [check_proof, "{{ input.change.tree }}"]
        timeout: 30s
    on_fail:
      run: ../hint.sh
      args: ["{{ input }}"]
      timeout: 30s
```

Во втором варианте `quality.lint` вызывается с операцией `check_proof`; движок не
знает формат доказательства. Оба варианта используют один `run/args` контракт и
подключаются к существующему pre-merge extension point, не меняя внутренности wt.

### Grafana review и production deploy

```yaml
rules:
  - on:
      - action: grafana.production_deploy
    policy: fail_closed
    steps:
      - run: grafana.deploy_review
        args: [check_proof, "{{ input.digest }}"]
        timeout: 30s
      - ask_consent:
          title: "Разрешить production deploy {{ action.display }}"
    on_fail:
      run: ../hint.sh
      args: ["{{ input }}"]
      timeout: 30s
```

Review proof и consent привязаны к digest текущего действия. Формат digest и
хранение proof реализует Grafana-профиль отдельно.

### Запись в main checkout

```yaml
rules:
  - on:
      - matcher: ../handlers/writes_to_main_checkout.py
        match:
          tools: [Write, Edit, MultiEdit, Bash]
        timeout: 30s
    policy: fail_closed
    steps:
      - ask_consent:
          title: "Разрешить запись в main checkout: {{ action.display }}"
    on_fail:
      run: ../hint.sh
      args: ["{{ input }}"]
      timeout: 30s
```

Matcher владеет и tool filter, и проверкой checkout. Первый compatibility slice
покрывает Write/Edit через tool hooks. Bash и обходы через alternate paths требуют
отдельной проверки адаптера и не считаются закрытыми одним этим YAML.

### Handoff и остановка на 80% контекста

```yaml
rules:
  - on:
      - action: context.threshold
        match:
          expr: input.percent >= 80
    policy: fail_closed
    steps:
      - run: handoff.write
        args: ["{{ input }}"]
        timeout: 60s
    on_ok:
      run: session.stop
      args: ["context_80"]
      timeout: 30s
    on_fail:
      run: session.stop
      args: ["handoff_failed"]
      timeout: 30s
```

```yaml
rules:
  - on:
      - action: session.resume
        match:
          expr: input.reason in ["context_80", "handoff_failed"]
    policy: fail_closed
    steps:
      - ask_consent:
          title: "Контекст достиг 80%. Продолжить после handoff?"
    on_fail:
      run: session.stop
      args: ["{{ input.reason }}"]
      timeout: 30s
```

`session.stop` — именованный adapter handler, возвращающий `WRAP_RES`; после него
исходное действие не выполняется. `context.threshold` означает пересечение порога,
а не непрерывное условие. Поэтому разрешённый resume сам по себе не создаёт
повторную остановку без нового события.

## Не входит в текущую спецификацию

- Внутреннее устройство consent, proof, lint, handoff и session handlers.
- Идентичность действия и алгоритмы digest конкретных адаптеров.
- Версионирование библиотечных handlers и форматов доказательств.
- Покрытие обходов конкретных hook/deploy/git адаптеров.
