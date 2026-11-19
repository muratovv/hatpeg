# ADR-0002: `Wrap(T, V)` — ядро event-based правил

## Статус

Предложен (CONS-007). Расширяет ADR-0001, не заменяет его consent-контракт.
Плоский YAML DSL и примеры вынесены в `docs/event-dsl.md`.

## Контекст

Проект начался с доставки согласия на команду. ADR-0001 уже отделил движок от
правил: роль подключает данные, а не копию механизма. Теперь нужна модель,
которая выражает не только вопрос перед командой, но и другие отношения между
действиями агента.

Исследование ai-hats, proxmox, HAI, landing и дополнительных проектов показало
повторяющиеся формы: runtime/Git hooks, task/worktree lifecycle, dry-run/apply,
quality checks, preflight, cleanup и postconditions. Они требуют обёрток над
действием, но не требуют общего workflow scheduler.

Предметные consent/quality/proof scripts не входят в ядро. Нужен минимальный
движок, на который такие сценарии можно нанизывать как независимые handlers.

## Термины

**Действие `T`.** Конкретный вызов операции с входными данными и контекстом.
Это может быть команда, tool call, переход карточки, merge или deploy.

**Обёртка `V`.** Функция вокруг продолжения действия, аналогичная декоратору
Python. Она может вызвать продолжение или вернуть собственный результат.

**`Wrap(T, V)`.** Применение обёртки к действию. `None` означает отсутствие
обёртки и не меняет действие.

**`T_RES`.** Результат исходного действия.

**`WRAP_RES`.** Результат, который обёртка вернула вместо `T_RES`: refusal,
feedback, consent request, error при `fail_closed`, stop или другой терминальный
ответ адаптера.

**Handler.** Внешняя функция или исполняемый файл, подключённый к шагу правила.
Handler получает данные, но не получает continuation.

**Rule set.** Неизменяемый снимок правил, собранный и проверенный при
материализации сессии.

## Решение

### D1 — Ядро является композицией функций

```text
Wrap(T, None) = T
Wrap(T, [V1, V2]) = V1(V2(T))
```

Внутри движка каждая обёртка получает `next`. Внешний вид действия не меняется:

```text
git = Wrap(real_git, compiled_rules)
```

PATH decorator с именем `git` остаётся тем же вызовом для агента. Движок исполняет
правила и только в конце вызывает настоящий `real_git`.

Минимальный executor:

```python
action = T
for wrapper in reversed(matched_wrappers):
    action = wrapper(action)
result = action()
```

Цепочка конечна по построению:

- rule set и список совпавших правил конечны;
- selectors вычисляются один раз до композиции;
- правила не добавляются и не перематчиваются во время исполнения;
- `next` — opaque one-shot capability движка;
- handlers не получают `next` и не могут продолжить или повторить действие;
- исходное `T` находится в конце цепочки один раз.

### D2 — У Wrap только два варианта результата

```text
Wrap(T, None) → T_RES
Wrap(T, V)    → Variant<T_RES, WRAP_RES>
```

Обёртка либо вызывает продолжение и возвращает его результат, либо завершает
исполнение собственным `WRAP_RES`. Отдельных вариантов `refuse`, `error` или
`no_match` на уровне `Wrap` нет: первые два являются содержимым `WRAP_RES`, а
`no_match` означает отсутствие обёртки.

Примеры:

```text
CHECK успешен       → next(T) → T_RES
CHECK отказал       → WRAP_RES(refusal)
CHECK сломался
  fail_closed      → WRAP_RES(error)
  fail_open        → next(T) → T_RES
```

### D3 — Продолжение по умолчанию не видно в DSL

Правило состоит из плоского списка шагов. После успешного последнего шага движок
автоматически вызывает следующий wrapper или исходное действие.

Явная команда продолжения не требуется. Необязательный `on_ok` задаёт последний
handler; после его успеха продолжение также автоматически. Если handler должен завершить
цепочку, он возвращает `WRAP_RES`.

`on_fail` даёт feedback и audit, но не выбирает исход заново:

- refusal проверки или человека → выполнить `on_fail`, затем вернуть исходный
  `WRAP_RES(refusal)`;
- ошибка обёртки + `fail_closed` → выполнить `on_fail`, затем `WRAP_RES(error)`;
- ошибка обёртки + `fail_open` → выполнить `on_fail`, затем вызвать `next`;
- ошибка самого `on_fail` журналируется и не заменяет уже выбранный исход.

Таким образом `fail_open` применяется только к ошибке обёртки и никогда не
превращает осмысленный refusal в выполнение действия.

### D4 — Нет совпадения — действие идёт as is

Если ни один `ON` selector не совпал, правило не участвует в композиции:

```text
no match → Wrap(T, None) → T_RES
```

Выражения и custom matchers используют тот же selector-уровень; отдельной фазы `WHEN`
нет. Для external matcher контракт exit code:

- `0` — selector совпал;
- `1` — не совпал;
- другой exit, timeout или spawn failure — ошибка, далее действует `policy`.

Missing field, несовместимый тип, ошибка вычисления выражения или нормализации пути —
selector error, а не no match. Любая ошибка built-in/custom selector происходит до
создания wrapper: при `fail_open` правило пропускается с аудитом, при `fail_closed`
возвращается `WRAP_RES(error)`; `on_fail` в обоих случаях не вызывается.

### D5 — Движок минимален, handlers расширяемы

Движок владеет только:

- загрузкой проверенного immutable rule set;
- сопоставлением события с правилами;
- композицией и исполнением шагов;
- вызовом `ASK_CONSENT` через адаптер;
- вызовом handlers с явными данными и timeout;
- выбором `T_RES`/`WRAP_RES`, failure policy и аудитом.

Consent, lint, proof storage, handoff и остановка сессии реализуются подключаемыми
handlers. Их код не встраивается в движок. `ASK_USER_QUESTION` также является
отдельным adapter-wrapper поверх обычного handler-контракта: ядро не знает схему
вопросов и не интерпретирует ответы.

### D6 — Build и runtime являются отдельными фазами

**Build phase.** При старте сессии materializer ai-hats или другого харнесса
собирает YAML из подключённых rules/skills. Compiler проверяет schema, ссылки на
handlers и доступные adapter capabilities, строит внутренние ID из канонических
source coordinates, разрешает относительные пути и строит execution plans. Результат сохраняется в каталоге сессии как immutable
ruleset-файл с digest.

**Runtime phase.** Каждый hook/decorator запускает короткоживущий процесс движка и
передаёт ему `T`, input и ссылку на ruleset с digest. Процесс проверяет snapshot,
выполняет одну конечную композицию в своей памяти и завершается. Долгоживущий сервер
не требуется.

Фазы может реализовать один бинарь, например `event-engine compile` и
`event-engine run`. Их нельзя сводить к чтению исходников на каждом runtime-вызове
по архитектурным причинам:

- materializer знает состав rules/skills, component roots и возможности харнесса;
  generic runtime engine этой информацией не владеет;
- ошибки schema, handler references и capabilities обнаруживаются до событий и до
  побочных эффектов, а не посередине защищённого действия;
- все runtime-вызовы получают один детерминированный snapshot; изменение исходника
  не меняет правила посреди сессии;
- повторная сборка и верификация источников не входят в путь каждого действия.

Между отдельными runtime-вызовами execution state и continuation не сохраняются.
Новый вызов получает новое `T` и заново строит композицию из snapshot. Междувызовные
данные допустимы как явные предметные артефакты handlers — consent ticket/grant,
lint proof, handoff-файл — либо как новое rewritten `T'` с explicit execution plan.
Ядро не превращает их в скрытый workflow state.
Изменение rule source требует новой материализации.

### D7 — Пересечения образуют одну конечную цепочку

Все `ON` внутри правила — альтернативы. Одно событие активирует правило не больше
одного раза, даже если совпали несколько его `ON`.

Если событие совпало с несколькими правилами, выполняются все:

1. порядок определяется внутренним ID `(component, source path, rule index)`;
2. продолжение между правилами неявное и остаётся внутри движка;
3. `fail_closed` останавливает цепочку; `fail_open` пропускает сломанную обёртку с
   аудитом, но не отменяет refusal.

DSL не задаёт `name` или `priority`. Канонические source coordinates обеспечивают
детерминированный порядок и audit identity; добавление роли или skill не зависит от
порядка чтения файлов. Если порядок шагов семантически важен, они собираются в одном
правиле до появления отдельного обоснованного механизма ordering.

### D8 — Consent использует rewrite действия, а не suspend/resume

Текущий ADR-0001 не приостанавливает защищённое действие. Он использует два
отдельных действия:

```text
Wrap(consent_action, ASK_CONSENT)
→ approved rewritten consent_action пишет proof

Wrap(protected_action, CHECK(proof))
→ protected_action выполняется отдельным вызовом
```

Hook получает `consent_action`, создаёт ticket и возвращает харнессу rewritten
action. После approval харнесс выполняет его as is, без повторного permission-hook
для того же вызова. Существующий `consent` остаётся writer; decorator проверяет
proof перед защищённым действием.

Поэтому generic suspend/resume для текущего consent не требуется. Если
`ASK_CONSENT` встречается в другой цепочке, adapter должен создать новое rewritten
action `T'` с явным execution plan оставшихся шагов и исходного `T` либо отклонить
конструкцию по capability. Это не сериализация opaque `next`: первый runtime
завершается `WRAP_RES(rewrite)`, не вызывая `T`; `T'` исполняется как отдельный вызов.
Молча потерять остаток цепочки запрещено. Adapter проверяет capabilities всей
скомпонованной цепочки до первого side-effecting step; неподдерживаемая цепочка
завершается `WRAP_RES(error)` до побочных эффектов.

## Архитектура

### Ключевые компоненты

1. **Session materializer** — принадлежит ai-hats или другому харнессу; знает состав
   rules/skills, component roots, места установки hooks и возможности adapter.
2. **Rule compiler** — проверяет исходники и преобразует YAML в validated execution
   plans. Может быть библиотекой materializer или командой `event-engine compile`.
3. **Ruleset snapshot** — immutable файл с digest и разрешёнными ссылками на handlers;
   единственный rule input runtime-фазы.
4. **Event adapter** — получает `T` от харнесса, передаёт input и snapshot reference,
   выполняет исходное действие и реализует заявленные dialog/rewrite/session
   capabilities.
5. **Runtime engine** — matcher, composer и executor; живёт внутри одного вызова и
   возвращает `T_RES | WRAP_RES`.
6. **External handlers** — предметные исполняемые файлы и именованные adapter handlers;
   получают данные, но не continuation.

Минимальный базовый движок включает compiler, matcher, composer, executor и adapter
API. Materializer и предметные handlers находятся вне его. External handler runner —
узкий подкомпонент executor: direct exec, explicit `args`/`env`, duration timeout,
status/stdout/stderr. Он не знает ни о consent, ни о lint. Истечение timeout создаёт
`TimeoutError`, который далее следует матрице selector/wrapper error из D3–D4 и не
становится необработанным исключением наружу.

Для первого consent compatibility slice не нужны rack internals, Git adapter,
persistent workflow state или generic suspend/resume.

### Build phase: материализация и верификация

```mermaid
flowchart TD
    R[ai-hats rules] --> C[Session materializer]
    S[ai-hats skills] --> C
    C -->|sources and component roots| P[Rule compiler]
    P -->|validate and compile once| I[Immutable ruleset file + digest]
    C -->|install hooks| H[Harness hooks]
    C -->|put event-engine on PATH| B[Session bin]
    I -. resolved handler references .-> X[External scripts from rules/skills]
```

Materializer передаёт compiler источники и их component roots. Compiler один раз
проверяет schema, handler references и capabilities, затем сохраняет snapshot в
каталоге сессии. Runtime не читает исходные Markdown/YAML.

Ссылка на script и его рабочая директория — разные части контракта:

- `run`/`matcher` reference разрешается на build-фазе относительно component root,
  нормализуется и сохраняется в snapshot как абсолютный executable path;
- runtime запускает executable с `cwd` в корне checkout, к которому относится `T`;
  этот root передаёт adapter, поэтому cwd процесса hook и component root не влияют
  на исполнение;
- для события вне checkout adapter передаёт явный session root;
- отдельного `cwd` override в DSL нет. Handler, которому нужны ресурсы рядом со
  скриптом, использует resolved executable path; проектные пути получает через `input`
  или текущий checkout root.

### Runtime phase: один вызов действия

```mermaid
flowchart LR
    H[Harness / tool boundary] --> A[Event adapter]
    A -->|T, input, snapshot reference| E[event-engine run]
    R[Immutable ruleset file + digest] --> E
    E --> C[Verify snapshot and capabilities]
    C --> M[Match once and compose finite chain]
    M --> S[Sequential execution plan]
    S --> D{Step kind}
    D -->|consent| H
    D -->|handler or adapter wrapper| X[External / named handler]
    S -->|all steps successful| N[Implicit next]
    N -->|last continuation| T[Original action]
    X -->|data result only| E
    T -->|T_RES| E
    E -->|T_RES or WRAP_RES| A
    A --> H
```

Каждый runtime-вызов самостоятелен и завершается вместе с действием. Snapshot
сохраняется на диске между вызовами; промежуточное состояние `Wrap` не сохраняется.
Handler подключается разрешённой на build-фазе ссылкой и запускается как отдельный
процесс с явными данными и timeout; continuation процессу не передаётся.

## Последствия

Consent становится одним из профилей общей модели. ADR-0001 продолжает описывать
его протокол; реализация consent gate будет отдельной работой поверх этого ядра.

Поверхностный DSL хранится в YAML внутри ai-hats rules/skills и остаётся плоским.
Вложенность существует только в скомпилированной цепочке `Wrap`.

Работающие rack/wt системы не переписываются. Сначала новый DSL использует
существующие consent и extension boundaries; typed adapters добавляются только
когда командного/tool контекста недостаточно.

## Не входит в решение

- Реализация consent, quality и других предметных handlers.
- Идентичность действия, digest и форматы доказательств адаптеров.
- Покрытие альтернативных путей вызова и анализ обходов конкретных адаптеров.
- Версионирование библиотечных обёрток и их контрактов доказательств.
- Generic suspend/resume произвольной цепочки для всех харнессов.
- Общий durable workflow scheduler, retries, timers и compensation graph.
- Единая классификация всех событий и существующих hooks.
- Обязательная персистентность или TTL любого доказательства.
- Реализация `make deploy-grafana-review` и миграция существующих правил.

## References

**[1]** — ADR-0001: `docs/adr/0001-consent-overlay.md`, D1–D7 — consent protocol.

**[2]** — Плоский YAML DSL: `docs/event-dsl.md`.

**[3]** — Текущий носитель ai-hats rule:
`libraries/experimental/rules/git-push.md:1-14`.

**[4]** — Ticket rewrite и consent writer:
`libraries/experimental/skills/consent-engine/consentlib.py:335-400`.

**[5]** — PATH decorator и настоящий binary:
`libraries/experimental/skills/consent-engine/consentlib.py:317-332`,
`libraries/experimental/skills/consent-engine/consentlib.py:404-425`.
