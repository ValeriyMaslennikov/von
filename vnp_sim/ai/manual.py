"""The MANUAL copy-paste bridge (night-7 continuation, owner directive).

The owner's workflow («я своими руками потрогаю весь процесс», no API
tokens): copy ONE text file from the sim into a chat with an external
LLM, paste the chat's reply back into the sim. This module is the glue:

- `load_system_prompt()` -- the §58.3.4 prompt text from
  docs/ai_system_prompt.md, everything BELOW the marker line (the repo
  meta-commentary above the marker never reaches an external network).
- `build_prompt_package()` -- the paste-ready package: the prompt + the
  current observation JSON + the final response instruction. ONE block of
  text the owner copies whole into the external chat.
- `extract_envelope()` -- the forgiving parser for the reply side: the
  external chat answers with markdown fences, prose, or two objects; the
  extractor finds the JSON envelope inside ANY of that and returns the
  dict. A protocol breach is still the caller's business
  (protocol.parse_envelope) -- extraction is structural only.

Determinism/firewall: this module lives OUTSIDE the sim kernel (the AI
layer); the kernel never reads prompt files or chat text.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

# The markers in docs/ai_system_prompt.md: everything below a marker is
# the exportable prompt of that VARIANT; everything above it is repo
# commentary. N24 (TZ-AI-MULTIAGENT section 2): the file now carries TWO
# versions -- the full operational contract and the COMPACT one for
# narrow-context/weak models (the same vocabulary, the same format).
PROMPT_MARKER = "СИСТЕМНЫЙ ПРОМПТ (ПОЛНАЯ ВЕРСИЯ): КОПИРУЙ ВСЁ НИЖЕ ЭТОЙ ЛИНИИ"
PROMPT_MARKER_COMPACT = "СИСТЕМНЫЙ ПРОМПТ (КОМПАКТНАЯ ВЕРСИЯ): КОПИРУЙ ВСЁ НИЖЕ ЭТОЙ ЛИНИИ"
PROMPT_VARIANTS = ("full", "compact")
# Pre-N24 alias (the historical marker); old files that carry ONLY this
# line still load as the full prompt (backward-compatible reads).
PROMPT_MARKER_LEGACY = "СИСТЕМНЫЙ ПРОМПТ: КОПИРУЙ ВСЁ НИЖЕ ЭТОЙ ЛИНИИ"

# Default prompt location: <repo>/docs/ai_system_prompt.md, resolved from
# this module's file (vnp_sim/ai/manual.py -> parents[2] is the repo root).
DEFAULT_PROMPT_PATH = Path(__file__).resolve().parents[2] / "docs" / "ai_system_prompt.md"


def load_system_prompt(
    path: str | Path | None = None, variant: str = "full"
) -> str:
    """The §58.3.4 prompt text of the requested VARIANT (full | compact).

    The full prompt = everything below the FULL marker up to the compact
    marker; the compact prompt = everything below the COMPACT marker to
    EOF. A file carrying only the historical marker still loads (the
    pre-N24 layout). Raises ValueError with a human-readable message when
    the file or the marker is missing -- a broken prompt file must fail
    loudly, not ship an empty contract to an external network.
    """
    if variant not in PROMPT_VARIANTS:
        raise ValueError(f"вариант промпта должен быть {PROMPT_VARIANTS}: {variant!r}")
    p = Path(path) if path else DEFAULT_PROMPT_PATH
    try:
        raw = p.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"системный промпт не найден: {p} ({exc})") from exc
    stop_marker = None
    if variant == "compact":
        idx = raw.find(PROMPT_MARKER_COMPACT)
    else:
        idx = raw.find(PROMPT_MARKER)
        stop_marker = PROMPT_MARKER_COMPACT
    if idx < 0 and variant == "full":
        idx = raw.find(PROMPT_MARKER_LEGACY)  # pre-N24 layout
        stop_marker = None
    if idx < 0:
        want = PROMPT_MARKER if variant == "full" else PROMPT_MARKER_COMPACT
        raise ValueError(f"в {p} нет маркера «{want}» — структура файла нарушена")
    line_end = raw.find("\n", idx)
    text = raw[line_end + 1:] if line_end >= 0 else ""
    if stop_marker is not None:
        stop = text.find(stop_marker)
        if stop >= 0:
            text = text[:stop]
    text = text.strip()
    if not text:
        raise ValueError(f"под маркером в {p} нет текста промпта")
    return text


def build_user_message(observation: dict[str, Any]) -> str:
    """The USER half of the package: the observation JSON + the final ask.

    N25 (TZ-AI-API): the chat-API backend sends the SAME block as the
    `user` message that build_prompt_package embeds below its `---`
    separator -- ONE source for both the copy-paste bridge and the wire,
    so the two cannot drift apart.
    """
    obs_json = json.dumps(observation, ensure_ascii=False, indent=1)
    return (
        "# ТЕКУЩЕЕ НАБЛЮДЕНИЕ (observation)\n\n"
        "```json\n"
        f"{obs_json}\n"
        "```\n\n"
        "Проанализируй observation и ответь РОВНО ОДНИМ JSON-конвертом "
        "действия по правилам выше (раздел 6). Без пояснений вне JSON.\n"
    )


def build_prompt_package(prompt: str, observation: dict[str, Any]) -> str:
    """The ONE paste-ready text: prompt + observation + the final ask.

    The owner copies this whole block into the external chat; the block
    is self-contained (the external LLM has never seen the repo).
    """
    return f"{prompt}\n\n---\n\n{build_user_message(observation)}"


def _candidate_objects(text: str) -> list[str]:
    """Balanced {...} spans, string-aware (braces inside strings skipped)."""
    spans: list[str] = []
    depth = 0
    start = -1
    in_str = False
    esc = False
    for i, ch in enumerate(text):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            if depth > 0:
                depth -= 1
                if depth == 0 and start >= 0:
                    spans.append(text[start : i + 1])
                    start = -1
    return spans


def extract_envelope(text: str) -> dict[str, Any]:
    """Pull the §58.3.2 envelope out of a RAW external-chat reply.

    Tolerates markdown fences, prose before/after, and stray example
    objects: every balanced {...} span is tried; the first span that
    parses AND looks like an envelope (protocol/action/thoughts keys)
    wins; otherwise the first parseable dict. Raises ValueError with a
    Russian diagnostic when nothing JSON-like is found -- the caller
    (ManualBackend) turns that into an honest reflect thought, never a
    kernel crash.
    """
    if not isinstance(text, str) or not text.strip():
        raise ValueError("ответ пуст: нечего разбирать")
    dicts: list[dict[str, Any]] = []
    errors: list[str] = []
    for span in _candidate_objects(text):
        try:
            obj = json.loads(span)
        except json.JSONDecodeError as exc:
            errors.append(f"{exc.msg} (col {exc.colno})")
            continue
        if isinstance(obj, dict):
            dicts.append(obj)
            if (
                "action" in obj
                or "thoughts" in obj
                or int(obj.get("protocol", -1) if isinstance(obj.get("protocol"), int) else -1) == 1
            ):
                return obj  # the envelope-shaped object wins immediately
    if dicts:
        return dicts[0]
    raise ValueError(
        "в ответе не найден ни один корректный JSON-объект"
        + (f"; ошибки разбора: {'; '.join(errors[:3])}" if errors else "")
    )


__all__ = [
    "DEFAULT_PROMPT_PATH",
    "PROMPT_MARKER",
    "PROMPT_MARKER_COMPACT",
    "PROMPT_MARKER_LEGACY",
    "PROMPT_VARIANTS",
    "build_prompt_package",
    "build_user_message",
    "extract_envelope",
    "load_system_prompt",
]
