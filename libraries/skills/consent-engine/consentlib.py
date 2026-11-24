"""Consent engine for one operation. Stdlib only — it does not import ai-hats."""

from __future__ import annotations

import json
import os
import re
import secrets
import sys
import time
from dataclasses import dataclass
from pathlib import Path

_TOKEN = re.compile(r"^[A-Za-z0-9._+-]+$")
_TICKET_ID = re.compile(r"^[0-9a-f]{32}$")
_OP_FIELDS = frozenset({"name", "binary", "args"})


class RuleError(Exception):
    """A rule file or the skill settings cannot be loaded."""


@dataclass(frozen=True)
class Operation:
    name: str
    binary: str
    args: tuple[str, ...]


@dataclass(frozen=True)
class Settings:
    store: str
    covers: str
    transfer: bool
    default_minutes: int


@dataclass(frozen=True)
class Segment:
    text: str
    trailing: str


def extract_frontmatter(text: str) -> str | None:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            return "\n".join(lines[1:index])
    return None


def load_settings() -> Settings:
    path = Path(__file__).resolve().parent / "SKILL.md"
    block = extract_frontmatter(path.read_text(encoding="utf-8"))
    if block is None:
        raise RuleError("SKILL.md has no frontmatter")
    values = _top_scalars(block)
    if values.get("schema") != "1":
        raise RuleError("SKILL.md schema is not 1")
    minutes = values.get("default_minutes", "")
    if not minutes.isdigit() or int(minutes) < 1:
        raise RuleError("SKILL.md default_minutes is not a positive integer")
    covers = values.get("covers", "")
    if covers != "name":
        raise RuleError(f"SKILL.md covers is {covers!r}")
    transfer = _bool_scalar(values.get("transfer", ""), "transfer")
    if transfer:
        raise RuleError("SKILL.md transfer is not implemented")
    store = values.get("store", "")
    if not store or Path(store).is_absolute() or ".." in Path(store).parts:
        raise RuleError(f"SKILL.md store is {store!r}")
    return Settings(
        store=store,
        covers=covers,
        transfer=transfer,
        default_minutes=int(minutes),
    )


def rules_dir(settings: Settings, *, root: Path | None = None) -> Path:
    library = os.environ.get("AI_HATS_LIBRARY_DIR")
    if library is not None:
        path = Path(library)
        # A missing catalog is a broken session. .consent/rules would hide it.
        if library == "" or not path.is_dir():
            raise RuleError(f"AI_HATS_LIBRARY_DIR does not exist: {library}")
        return path
    override = os.environ.get("CONSENT_RULES")
    if override:
        return Path(override)
    return store_dir(settings, root=root) / "rules"


def store_dir(settings: Settings, *, root: Path | None = None) -> Path:
    override = os.environ.get("CONSENT_DIR")
    if override:
        return Path(override)
    base = root if root is not None and root.is_dir() else Path.cwd()
    return base / settings.store


def load_operations(directory: Path) -> list[Operation]:
    if not directory.is_dir():
        return []
    operations: list[Operation] = []
    seen: dict[str, Path] = {}
    for path in _rule_files(directory):
        for operation in parse_rule_file(path):
            prior = seen.get(operation.name)
            if prior is not None:
                raise RuleError(
                    f"duplicate operation {operation.name!r} in {prior.name} and {path.name}"
                )
            seen[operation.name] = path
            operations.append(operation)
    return operations


def _rule_files(directory: Path) -> list[Path]:
    library = os.environ.get("AI_HATS_LIBRARY_DIR")
    # Only the session catalog is a tree. CONSENT_RULES and .consent/rules stay flat.
    if library and Path(library) == directory:
        root = directory.resolve()
        found: list[Path] = []
        for path in sorted(directory.rglob("*")):
            if not path.is_file():
                continue
            try:
                resolved = path.resolve()
            except OSError:
                continue
            # A link that resolves outside the catalog is not a published rule.
            if _inside(resolved, root):
                found.append(path)
        return found
    return sorted(item for item in directory.iterdir() if item.is_file())


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def parse_rule_file(path: Path) -> list[Operation]:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return []  # a skill tree ships bytecode; that file is not a rule
    for block in _fenced_blocks(text):
        lines = block.splitlines()
        kind = _schema_kind(lines)
        if kind == "absent":
            # A host prompt fence cannot carry consent. The next fence can.
            continue
        if kind != "1":
            return []
        return _operations_in(lines, path)
    return []


def _fenced_blocks(text: str) -> list[str]:
    lines = text.splitlines()
    blocks: list[str] = []
    index = 0
    while index < len(lines):
        if lines[index].strip() != "---":
            index += 1
            continue
        end = next(
            (cursor for cursor in range(index + 1, len(lines)) if lines[cursor].strip() == "---"),
            None,
        )
        if end is None:
            break
        blocks.append("\n".join(lines[index + 1 : end]))
        index = end + 1
    return blocks


def _schema_kind(lines: list[str]) -> str:
    found = False
    for raw in lines:
        if not raw.strip() or raw[0] in " \t":
            continue
        key, _, value = raw.partition(":")
        if key.strip() != "schema":
            continue
        if value.strip() != "1":
            return "foreign"
        found = True
    return "1" if found else "absent"


def _operations_in(lines: list[str], path: Path) -> list[Operation]:
    operations: list[Operation] = []
    index = 0
    seen_consent = False
    while index < len(lines):
        raw = lines[index]
        if not raw.strip():
            index += 1
            continue
        if raw[0] in " \t":
            raise RuleError(f"{path.name}: unexpected indent")
        key, _, value = raw.partition(":")
        key = key.strip()
        value = value.strip()
        if key == "schema":
            index += 1
            continue
        if key != "consent":
            # A host header and SKILL.md nest their own keys. Those lines are not operations.
            index = _after_nested(lines, index + 1)
            continue
        if value:
            raise RuleError(f"{path.name}: consent must be a list")
        if seen_consent:
            raise RuleError(f"{path.name}: consent is repeated")
        seen_consent = True
        index, found = _parse_operations(lines, index + 1, path)
        operations.extend(found)
    return operations


def match_operation(
    binary: str, argv_rest: list[str], operations: list[Operation]
) -> Operation | None:
    best: Operation | None = None
    for operation in operations:
        if operation.binary != binary:
            continue
        if not _in_order(argv_rest, operation.args):
            continue
        # a shorter list would swallow a flag the longer one names
        if best is None or len(operation.args) > len(best.args):
            best = operation
    return best


def live_grant(settings: Settings, name: str, now: float | None = None) -> dict | None:
    path = _grant_path(settings, name)
    if path is None or not path.is_file():
        return None
    data = _read_json(path)
    if data is None or data.get("name") != name:
        return None
    try:
        opened = float(data["ok_at"])
        expires = float(data["expires_at"])
    except (KeyError, TypeError, ValueError):
        return None
    moment = time.time() if now is None else now
    if opened <= moment < expires:
        return data
    return None


def write_grant(
    settings: Settings,
    *,
    name: str,
    minutes: int,
    ticket_id: str,
    now: float | None = None,
) -> Path:
    moment = time.time() if now is None else now
    path = store_dir(settings) / "grants" / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    body = {
        "name": name,
        "minutes": minutes,
        "ticket_id": ticket_id,
        "ok_at": moment,
        "expires_at": moment + minutes * 60,
    }
    path.write_text(json.dumps(body) + "\n", encoding="utf-8")
    return path


def mint_ticket(
    settings: Settings, name: str, minutes: int, *, root: Path | None = None
) -> str:
    ticket_id = secrets.token_hex(16)
    path = store_dir(settings, root=root) / "tickets" / ticket_id
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"name": name, "minutes": minutes}) + "\n",
        encoding="utf-8",
    )
    return ticket_id


def take_ticket(settings: Settings, ticket_id: str, name: str, minutes: int) -> bool:
    if not _TICKET_ID.fullmatch(ticket_id):
        return False
    path = store_dir(settings) / "tickets" / ticket_id
    data = _read_json(path)
    if data is None or data.get("name") != name or data.get("minutes") != minutes:
        return False
    path.unlink()
    return True


def record_use(settings: Settings, name: str) -> None:
    path = store_dir(settings) / "uses.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps({"name": name, "at": time.time()}) + "\n"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line)


def decorator_main(argv: list[str]) -> int:
    try:
        settings = load_settings()
        operations = load_operations(rules_dir(settings))
    except RuleError as exc:
        sys.stderr.write(f"consent: {exc}\n")
        return 1
    binary = Path(argv[0]).name
    matched = match_operation(binary, argv[1:], operations)
    if matched is None:
        return exec_real(binary, argv[1:])
    if live_grant(settings, matched.name) is None:
        sys.stderr.write(f"consent {matched.name} {settings.default_minutes}\n")
        return 2
    record_use(settings, matched.name)
    return exec_real(binary, argv[1:])


def verb_main(argv: list[str]) -> int:
    if len(argv) != 3 or not argv[2].isdigit() or int(argv[2]) < 1:
        sys.stderr.write("consent: usage is consent <name> <minutes>\n")
        return 1
    name = argv[1]
    minutes = int(argv[2])
    try:
        settings = load_settings()
        operations = load_operations(rules_dir(settings))
    except RuleError as exc:
        sys.stderr.write(f"consent: {exc}\n")
        return 1
    if not any(operation.name == name for operation in operations):
        sys.stderr.write(f"consent: unknown operation {name}\n")
        return 1
    ticket_id = os.environ.get("CONSENT_TICKET", "")
    if not ticket_id:
        sys.stderr.write("consent: no ticket\n")
        return 1
    if not take_ticket(settings, ticket_id, name, minutes):
        sys.stderr.write("consent: ticket does not match\n")
        return 1
    write_grant(settings, name=name, minutes=minutes, ticket_id=ticket_id)
    return 0


def hook_main() -> int:
    payload = _payload_from_stdin()
    tool_input = _tool_input(payload)
    if tool_input is None:
        return 0
    command = str(tool_input["command"])
    root = _command_dir(payload)  # process cwd is the project pin, not the shell
    try:
        settings = load_settings()
        operations = load_operations(rules_dir(settings, root=root))
    except RuleError as exc:
        _deny(str(exc))
        return 0
    segments = expand_shell_c(split_command(command))
    judged: list[tuple[Segment, str, str, int]] = []
    for segment in segments:
        kind, name, minutes = judge(tokenize(segment.text), operations)
        if kind == "bypass":
            _deny("bypass of a covered binary")
            return 0
        # always-approve answers a hook ask by itself, so the verb never starts
        if kind == "verb" and _permission_mode(payload) == "bypassPermissions":
            _deny("always-approve answers a consent ask by itself")
            return 0
        judged.append((segment, kind, name, minutes))
    # a bundled ask is not shown, so the verb must not start
    if any(kind == "verb" for _, kind, _, _ in judged) and len(judged) != 1:
        _deny("a consent verb has to be the whole command")
        return 0
    rewritten: list[Segment] = []
    asked_name = ""
    for segment, kind, name, minutes in judged:
        if kind != "verb":
            rewritten.append(segment)
            continue
        ticket_id = mint_ticket(settings, name, minutes, root=root)
        rewritten.append(Segment(f"CONSENT_TICKET={ticket_id} {segment.text}", segment.trailing))
        asked_name = asked_name or name
    if asked_name:
        _ask(join_segments(rewritten), tool_input, asked_name)
    return 0


def exec_real(binary: str, args: list[str]) -> int:
    invoked = Path(sys.argv[0])  # the link on PATH, so a link beside the real binary does not hide it
    own = invoked.parent
    self_path = invoked
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        if not entry:
            continue
        directory = Path(entry)
        try:
            if directory.resolve() == own.resolve():
                continue
        except OSError:
            continue
        candidate = directory / binary
        if not candidate.is_file() or not os.access(candidate, os.X_OK):
            continue
        try:
            if candidate.resolve() == self_path.resolve():
                continue
        except OSError:
            continue
        os.execv(str(candidate), [binary, *args])
    sys.stderr.write(f"{binary}: not found\n")
    return 127


def split_command(command: str) -> list[Segment]:
    parts: list[Segment] = []
    buf: list[str] = []
    index = 0
    quote: str | None = None
    while index < len(command):
        char = command[index]
        if quote is not None:
            buf.append(char)
            if char == quote:
                quote = None
            index += 1
            continue
        if char in {"'", '"'}:
            quote = char
            buf.append(char)
            index += 1
            continue
        delimiter = _delimiter_at(command, index)
        if delimiter is not None:
            text = "".join(buf).strip()
            if text:
                parts.append(Segment(text, delimiter))
            buf = []
            index += len(delimiter)
            continue
        buf.append(char)
        index += 1
    tail = "".join(buf).strip()
    if tail:
        parts.append(Segment(tail, ""))
    return parts


def expand_shell_c(segments: list[Segment]) -> list[Segment]:
    expanded: list[Segment] = []
    for segment in segments:
        argv = tokenize(segment.text)
        if len(argv) >= 3 and argv[0] in {"sh", "bash"} and argv[1] == "-c":
            inner = split_command(argv[2])
            if not inner:
                continue
            expanded.extend(inner[:-1])
            expanded.append(Segment(inner[-1].text, segment.trailing))
            continue
        expanded.append(segment)
    return expanded


def tokenize(text: str) -> list[str]:
    words: list[str] = []
    buf: list[str] = []
    quote: str | None = None
    for char in text:
        if quote is not None:
            if char == quote:
                quote = None
            else:
                buf.append(char)
            continue
        if char in {"'", '"'}:
            quote = char
            continue
        if char.isspace():
            if buf:
                words.append("".join(buf))
                buf = []
            continue
        buf.append(char)
    if buf:
        words.append("".join(buf))
    return words


def judge(argv: list[str], operations: list[Operation]) -> tuple[str, str, int]:
    verb = _verb(argv, operations)
    if verb is not None:
        return "verb", verb[0], verb[1]
    if _is_bypass(argv, operations):
        return "bypass", "", 0
    return "plain", "", 0


def join_segments(segments: list[Segment]) -> str:
    chunks: list[str] = []
    for segment in segments:
        chunks.append(segment.text)
        if not segment.trailing:
            continue
        if segment.trailing == "\n":
            chunks.append("\n")
        else:
            chunks.append(f" {segment.trailing} ")
    return "".join(chunks).strip()


def _top_scalars(block: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in block.splitlines():
        if not raw.strip() or raw[0] in " \t" or ":" not in raw:
            continue
        key, _, value = raw.partition(":")
        value = value.strip()
        if not value or value[0] in {">", "|"}:
            continue
        values[key.strip()] = value
    return values


def _bool_scalar(value: str, key: str) -> bool:
    if value == "true":
        return True
    if value == "false":
        return False
    raise RuleError(f"SKILL.md {key} is {value!r}")


def _after_nested(lines: list[str], start: int) -> int:
    index = start
    while index < len(lines):
        raw = lines[index]
        if raw.strip() and raw[0] not in " \t":
            return index
        index += 1
    return index


def _parse_operations(
    lines: list[str], start: int, path: Path
) -> tuple[int, list[Operation]]:
    operations: list[Operation] = []
    current: dict | None = None
    list_indent: int | None = None
    index = start
    while index < len(lines):
        raw = lines[index]
        if not raw.strip():
            index += 1
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        text = raw.strip()
        if indent == 0:
            break
        if text.startswith("- ") and (list_indent is None or indent == list_indent):
            if current is not None:
                operations.append(_finish_operation(current, path))
            list_indent = indent
            current = {"name": None, "binary": None, "args": None, "reading_args": False}
            rest = text[2:].strip()
            if rest:
                _apply_field(current, rest, path)
            index += 1
            continue
        if current is None or list_indent is None or indent <= list_indent:
            raise RuleError(f"{path.name}: expected an operation")
        if current["reading_args"] and text.startswith("- "):
            args = current["args"]
            if not isinstance(args, list):
                args = []
                current["args"] = args
            args.append(_token(text[2:].strip(), path))
            index += 1
            continue
        current["reading_args"] = False
        _apply_field(current, text, path)
        index += 1
    if current is not None:
        operations.append(_finish_operation(current, path))
    return index, operations


def _apply_field(current: dict, text: str, path: Path) -> None:
    if ":" not in text:
        raise RuleError(f"{path.name}: expected a field, got {text!r}")
    key, _, raw = text.partition(":")
    key = key.strip()
    raw = raw.strip()
    if key not in _OP_FIELDS:
        raise RuleError(f"{path.name}: unknown field {key!r}")
    current["reading_args"] = False
    if key == "args":
        if raw == "":
            current["args"] = []
            current["reading_args"] = True
            return
        current["args"] = list(_flow_list(raw, path))
        return
    if not raw:
        raise RuleError(f"{path.name}: {key} is empty")
    current[key] = _token(raw, path)


def _finish_operation(current: dict, path: Path) -> Operation:
    name = current["name"]
    binary = current["binary"]
    if not isinstance(name, str) or not isinstance(binary, str):
        raise RuleError(f"{path.name}: operation needs name and binary")
    args = current["args"]
    words = tuple(args) if isinstance(args, list) else ()
    return Operation(name=name, binary=binary, args=words)


def _flow_list(raw: str, path: Path) -> tuple[str, ...]:
    if not (raw.startswith("[") and raw.endswith("]")):
        raise RuleError(f"{path.name}: args must be a list")
    inner = raw[1:-1].strip()
    if not inner:
        return ()
    return tuple(_token(part.strip(), path) for part in inner.split(","))


def _token(raw: str, path: Path) -> str:
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in {"'", '"'}:
        raw = raw[1:-1]
    if not _TOKEN.fullmatch(raw):
        raise RuleError(f"{path.name}: {raw!r} is not a plain token")
    return raw


def _in_order(words: list[str], needed: tuple[str, ...]) -> bool:
    index = 0
    for want in needed:
        while index < len(words) and words[index] != want:
            index += 1
        if index == len(words):
            return False
        index += 1
    return True


def _grant_path(settings: Settings, name: str) -> Path | None:
    if not _TOKEN.fullmatch(name):
        return None
    return store_dir(settings) / "grants" / f"{name}.json"


def _read_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    return data


def _verb(argv: list[str], operations: list[Operation]) -> tuple[str, int] | None:
    if len(argv) != 3 or Path(argv[0]).name != "consent" or not argv[2].isdigit():
        return None
    minutes = int(argv[2])
    if minutes < 1:
        return None
    name = argv[1]
    if any(operation.name == name for operation in operations):
        return name, minutes
    return None


def _is_bypass(argv: list[str], operations: list[Operation]) -> bool:
    if not argv:
        return False
    if os.path.isabs(argv[0]):
        return match_operation(Path(argv[0]).name, argv[1:], operations) is not None
    rest = _after_prefix(argv, "env")
    if rest is None:
        rest = _after_prefix(argv, "command")
    if not rest:
        return False
    return match_operation(Path(rest[0]).name, rest[1:], operations) is not None


def _after_prefix(argv: list[str], prefix: str) -> list[str] | None:
    if argv[0] != prefix:
        return None
    index = 1
    if prefix == "env":
        while index < len(argv) and "=" in argv[index] and not argv[index].startswith("-"):
            index += 1
    return argv[index:]


def _delimiter_at(text: str, index: int) -> str | None:
    if text.startswith("&&", index) or text.startswith("||", index):
        return text[index : index + 2]
    if text[index] in {";", "\n", "|"}:
        return text[index]
    return None


def _payload_from_stdin() -> dict | None:
    raw = sys.stdin.read()
    if not raw.strip():
        return None
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    return payload


def _tool_input(payload: dict | None) -> dict | None:
    if payload is None:
        return None
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    command = tool_input.get("command")
    if not isinstance(command, str) or not command.strip():
        return None
    return tool_input


def _permission_mode(payload: dict | None) -> str:
    if payload is None:
        return ""
    native = payload.get("native")
    if not isinstance(native, dict):
        return ""
    mode = native.get("permissionMode")
    return mode if isinstance(mode, str) else ""


def _command_dir(payload: dict | None) -> Path | None:
    if payload is None:
        return None
    raw = payload.get("cwd")
    if not isinstance(raw, str) or not raw.strip():
        return None
    return Path(raw)


def _emit(
    decision: str,
    reason: str,
    updated: str | None = None,
    tool_input: dict | None = None,
) -> None:
    spoken: dict[str, object] = {
        "permissionDecision": decision,
        "permissionDecisionReason": reason,
    }
    if updated is not None:
        merged = dict(tool_input or {})
        merged["command"] = updated
        spoken["updatedInput"] = merged
    sys.stdout.write(json.dumps({"hookSpecificOutput": spoken}) + "\n")


def _ask(command: str, tool_input: dict, name: str) -> None:
    _emit("ask", f"{name} needs your consent.", command, tool_input)


def _deny(reason: str) -> None:
    _emit("deny", reason)
