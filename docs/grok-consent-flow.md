# Consent на grok: от старта сессии до команды

Одна HITL-сессия с ролью `consent-probe`. Роль без трейтов, в ней правило
`consent-probe` и скилл `consent-engine`. Путь ниже — то, что делает провайдер grok и
хук скилла. Четыре коротких блока, каждый рендерится отдельно.

Имена на диаграммах английские: терминальный рендер mermaid ломается на
кириллице, на `<br/>` и на двоеточии внутри сообщения.

## 1. Старт сессии

`ai-hats` собирает роль, зеркалит скилл в каталог сессии и запускает grok.
`bin/` скилла встаёт первым в `PATH`, поэтому имя `make` резолвится в
декоратор. Манифест хуков зовёт `hooks/hook.py` на `PreToolUse` с matcher
`Bash`: grok шлёт терминал как `run_terminal_command` и отвечает на этот
matcher. В HITL в окружение кладётся `AI_HATS_RUN_MODE=hitl`.

```mermaid
sequenceDiagram
    actor Human
    participant Hats as ai-hats
    participant Grok as grok
    Human->>Hats: start with role consent-probe
    Hats->>Hats: mirror skill, bin first on PATH
    Hats->>Hats: hook manifest points at hook.py
    Hats->>Hats: set run mode hitl
    Hats->>Grok: launch with the rule in the prompt
```

## 2. Команда без гранта

Агент запускает закрытую цель. Хук молчит: в строке нет глагола `consent` и
нет обхода декоратора. Решает декоратор. `argv` совпал с операцией
`make.probe`, живого гранта нет, поэтому выход 2 и одна строка
`consent make.probe 20`. Настоящий `make` не стартует, диалога нет.

```mermaid
sequenceDiagram
    actor Agent
    participant Grok as grok
    participant Hook as hook.py
    participant Dec as bin/make
    Agent->>Grok: run_terminal_command make probe
    Grok->>Hook: PreToolUse
    Hook-->>Grok: empty stdout, allow
    Grok->>Dec: exec make
    Dec-->>Agent: exit 2, line consent make.probe 20
```

## 3. Глагол и карточка

Агент запускает напечатанную строку. Хук чеканит одноразовый тикет в каталоге
команды (поле `cwd` полезной нагрузки, не cwd процесса) и отвечает `ask`.
Причина — `make.probe needs your consent.` В `updatedInput` остаётся исходный
`tool_input`, а `command` становится `CONSENT_TICKET=<id> consent make.probe 20`.

Диспетчер grok произносит это как есть, только когда `AI_HATS_RUN_MODE=hitl`.
Вне HITL тот же ответ становится `deny`, и `updatedInput` из него выкидывается.
Человек жмёт ок — стартует `consent`, тикет совпал по имени и минутам, глагол
пишет грант и удаляет тикет.

```mermaid
sequenceDiagram
    actor Human
    participant Grok as grok
    participant Hook as hook.py
    participant Store as consent store
    Grok->>Hook: PreToolUse on consent make.probe 20
    Hook->>Store: write a one-time ticket
    Hook-->>Grok: ask, with the ticket in updatedInput
    Grok->>Human: consent card
    Human-->>Grok: ok
    Grok->>Store: matching ticket writes the grant
```

## 4. Повтор команды

Тот же `make probe`. Хук снова молчит. Декоратор видит живой грант
`make.probe`, записывает использование и запускает настоящий `make`. Второй
карточки нет.

```mermaid
sequenceDiagram
    actor Human
    participant Grok as grok
    participant Hook as hook.py
    participant Dec as bin/make
    participant Make as real make
    Grok->>Hook: PreToolUse on make probe
    Hook-->>Grok: empty stdout, allow
    Grok->>Dec: exec make
    Dec->>Dec: grant make.probe is live
    Dec->>Make: exec the real make
    Make-->>Human: probe-ok
```

## Режим харнесса и permission mode

Две оси. Режим харнесса — это кто запустил grok. Permission mode — это режим
самого grok, и он один и тот же в обоих запусках.

Замер 2026-11-10, grok 4.7. Хук отвечал `ask` с причиной `probe needs your
consent.`. Headless — двенадцать прогонов `grok -p` по шести режимам и двум
формам ответа. Интерфейс — четыре прогона из обычного терминала, без `-p`.

`always-approve` и `bypassPermissions` — один режим. Второе имя принимает
`--permission-mode`, первое — флаг `--always-approve`. В payload хука оба
приходят как `permissionMode: bypassPermissions`. `auto` — это auto-review.

| permission mode | HITL, интерфейс                   | headless, `grok -p`                                           |
| --------------- | --------------------------------- | ------------------------------------------------------------- |
| default         | Карточка с причиной хука          | Команда не идёт. `permission required`, в тексте причина хука |
| auto            | Карточка с причиной хука          | То же                                                         |
| plan            | Карточка с причиной хука          | То же                                                         |
| acceptEdits     | Не мерили                         | То же                                                         |
| dontAsk         | Не мерили                         | То же                                                         |
| always-approve  | Карточки нет, команда прошла сама | Команда прошла сама, `exit 0`                                 |

`deny` от хука держится везде, включая always-approve: в headless контрольный
прогон с `deny` остановил команду в `bypassPermissions`.

Хук читает `native.permissionMode`. Адаптер grok кладёт всё событие в поле
`native` и этим объектом кормит stdin хука. `bypassPermissions` хук отвергает
до выпуска билета. `AI_HATS_RUN_MODE` отдельно говорит, HITL это или нет.

## Где путь сворачивает

- Отказ на карточке. Процесс `consent` не стартует, грант не пишется, файл
  тикета остаётся.
- Запуск вне HITL или с `--always-approve`. Бит тикета в профиле grok выключен
  и включается только в HITL, поэтому ask с билетом становится отказом и
  глагол не стартует.
- Обход декоратора. `env make`, `command make` и абсолютный путь хук видит как
  обход и отвечает `deny` сразу, без диалога.
