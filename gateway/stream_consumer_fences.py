"""Code-fence helpers shared by the stream consumer and the gateway final send."""

from __future__ import annotations

import re


def escape_code_fences_for_display(text: str) -> str:
    """Replace each ``` with \\`\\`\\` so text can be wrapped in an outer ``` block.

    Reasoning content that quotes code would otherwise break the outer fence.
    """
    return text.replace("```", "\\`\\`\\`") if isinstance(text, str) else text


def open_code_fence_span(text: str, upto: int) -> tuple[int, int] | None:
    """(start, end) of the opening ``` line of a code block ``text[:upto]`` leaves open. The line
    is read from the whole ``text``: a cut inside the language tag still yields the full tag."""
    head = text[:upto]
    if head.count("```") % 2 == 0:
        return None
    start = head.rfind("```")
    end = text.find("\n", start)
    return start, len(text) if end < 0 else end


def ensure_closed_code_fences(text: str) -> str:
    """Append a closing ``` and/or ` if the text has orphaned code markers.

    Output truncated mid-code-block (finish_reason="length") would otherwise render
    everything after the orphan as one code block / inline span; a spurious close is
    far less harmful.  Odd ``` count → fence on its own line; then, with complete
    ```…``` regions stripped, odd ` count → a backtick.
    """
    if not isinstance(text, str) or not text:
        return text

    if text.count("```") % 2 == 1:
        text = text.rstrip("\n") + "\n```"

    # Strip complete fenced regions (and any trailing unclosed ``` that leaks
    # through) so their internal backticks don't pollute the standalone count.
    without_fences = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    without_fences = re.sub(r"```[^`]*$", "", without_fences)

    if without_fences.count("`") % 2 == 1:
        text = text + "`"

    return text


def strip_synthetic_code_fences(text: str, reference: str = "") -> str:
    """Reverse only closing markers added by :func:`ensure_closed_code_fences`.

    A trailing fence is ambiguous by itself, so the authoritative full text is
    required. A candidate is removed only when the reference starts with the
    resulting prefix.
    """
    if not isinstance(text, str) or not text or not reference:
        return text
    if reference.startswith(text):
        return text

    candidates: list[str] = []

    def _with_newlines(base: str) -> None:
        # ensure_closed_code_fences() rstrips newlines before appending a fence.
        # Any number of newlines may have been removed, so try every count the
        # reference could hold, longest first (bounded by the reference itself).
        tail = reference[len(base):] if reference.startswith(base) else ""
        max_count = len(tail) - len(tail.lstrip("\n"))
        for count in range(max_count, -1, -1):
            candidates.append(base + "\n" * count)

    out = text
    if out.endswith("`") and not out.endswith("```"):
        inline = out[:-1]
        if ensure_closed_code_fences(inline) == out:
            candidates.append(inline)
            out = inline
    if out.endswith("\n```"):
        base = out[: -len("\n```")]
        if ensure_closed_code_fences(base) == out:
            _with_newlines(base)

    for candidate in candidates:
        if candidate and reference.startswith(candidate):
            return candidate
    return text
