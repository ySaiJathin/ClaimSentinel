"""Optional LLM narrative enrichment: rewrites a template explanation into a more
natural, context-aware narrative when an Anthropic API key is configured.

This is strictly additive — the template output (src/explain/templates.py) is
always computed first and used as-is if enrichment is unavailable or fails for
any reason, preserving the SC-004 guarantee (every finding has a non-empty
explanation and fix) unconditionally and independent of network access.
"""

from __future__ import annotations

import os

from src.models.finding import ExplanationSource, Finding

DEFAULT_MODEL = "claude-sonnet-5"

_PROMPT_TEMPLATE = (
    "Rewrite the following data-quality finding's root cause explanation and "
    "recommended fix as a concise, natural-language narrative for a data "
    "operations analyst. Keep every specific number, field name, and value from "
    "the original — do not invent new facts. Respond with exactly two lines: "
    "'EXPLANATION: ...' then 'FIX: ...'.\n\n"
    "Finding kind: {kind}\n"
    "Original explanation: {explanation}\n"
    "Original fix: {fix}\n"
)


def enrich(finding: Finding, api_key: str | None = None) -> Finding:
    """Best-effort: returns a new Finding with an LLM-rewritten explanation/fix if
    an API key is available and the call succeeds; otherwise returns `finding`
    unchanged (still carrying its valid template explanation/fix).
    """
    api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        return finding

    try:
        import anthropic
    except ImportError:
        return finding

    try:
        client = anthropic.Anthropic(api_key=api_key)
        prompt = _PROMPT_TEMPLATE.format(
            kind=finding.kind.value,
            explanation=finding.root_cause_explanation,
            fix=finding.recommended_fix,
        )
        response = client.messages.create(
            model=DEFAULT_MODEL,
            max_tokens=400,
            messages=[{"role": "user", "content": prompt}],
        )
        text = "".join(block.text for block in response.content if hasattr(block, "text"))
        explanation, fix = _parse_response(text)
        if not explanation or not fix:
            return finding
        return finding.model_copy(
            update={
                "root_cause_explanation": explanation,
                "recommended_fix": fix,
                "explanation_source": ExplanationSource.TEMPLATE_LLM,
            }
        )
    except Exception:
        # Any failure (network, auth, malformed response) falls back to the
        # template output — SC-004 must hold unconditionally, so enrichment
        # failures are swallowed here rather than propagated.
        return finding


def _parse_response(text: str) -> tuple[str, str]:
    explanation = ""
    fix = ""
    for line in text.splitlines():
        line = line.strip()
        if line.upper().startswith("EXPLANATION:"):
            explanation = line.split(":", 1)[1].strip()
        elif line.upper().startswith("FIX:"):
            fix = line.split(":", 1)[1].strip()
    return explanation, fix
