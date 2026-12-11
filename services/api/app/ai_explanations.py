"""Provider-abstracted server-side AI explanation service (Groq + deterministic fallback)."""

import json
import logging
import re
from dataclasses import dataclass
from typing import Annotated, Any, Protocol

import httpx
from fastapi import Depends, Request

from services.api.app.config import Settings, get_settings
from services.api.app.http_client import request_with_retry

logger = logging.getLogger("zelphi.ai")

PROMPT_VERSION = "v1.0.0"
DEFAULT_AI_PROVIDER = "groq"
DEFAULT_GROQ_MODEL = "openai/gpt-oss-20b"
DEFAULT_GROQ_BASE_URL = "https://api.groq.com/openai/v1"

_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", flags=re.DOTALL | re.IGNORECASE)

_DEFAULT_CAVEATS = [
    "Correlations and feature associations do not establish causal relationships.",
    (
        "Evaluation metrics reflect the configured split, seed, and dataset quality; "
        "they do not guarantee generalization to unseen distributions."
    ),
]

_SYSTEM_PROMPT = (
    "You are Zelphi's grounded data-science assistant. Explain ONLY the supplied JSON summary "
    "of deterministic Python outputs.\n"
    "Strict rules:\n"
    "1. Use ONLY the computed facts, column names, counts, and metrics provided in the JSON.\n"
    "2. Never invent, extrapolate, estimate, or recalculate statistics.\n"
    "3. Explicitly identify uncertainty, sample-size/split limitations, and missingness or "
    "imbalance warnings when present.\n"
    "4. Never claim causation from correlation or predictive association.\n"
    "5. If the user's question asks for something not present in the supplied summary, state "
    "explicitly that the supplied summary lacks sufficient information.\n"
    "6. Respond ONLY with a valid JSON object having keys:\n"
    '   - "narrative": concise plain-language paragraph(s) (string)\n'
    '   - "key_points": 2 to 5 grounded bullet strings (array of strings)\n'
    '   - "caveats": 1 to 4 uncertainty/limitation strings (array of strings)\n'
)


@dataclass(frozen=True)
class ExplanationOutput:
    """Normalized explanation result returned by an AI provider or deterministic fallback."""

    is_ai_assisted: bool
    label: str
    model_name: str | None
    prompt_version: str
    narrative: str
    key_points: list[str]
    caveats: list[str]
    fallback_used: bool = False
    fallback_reason: str | None = None


class ExplanationService(Protocol):
    """Provider-agnostic contract for generating grounded dataset/experiment explanations."""

    def explain(
        self,
        *,
        scope: str,
        grounded_summary: dict[str, Any],
        question: str | None = None,
    ) -> ExplanationOutput:
        """Generate a grounded explanation from computed summary data."""


def build_deterministic_fallback_explanation(
    *,
    scope: str,
    grounded_summary: dict[str, Any],
    fallback_reason: str,
    question: str | None = None,
) -> ExplanationOutput:
    """Produce an accurate, non-AI deterministic summary when the AI provider is unavailable."""
    dataset = grounded_summary.get("dataset") or {}
    ds_name = str(dataset.get("name") or "dataset")
    row_count = dataset.get("row_count")
    col_count = dataset.get("column_count")

    narrative_parts: list[str] = [
        f"Deterministic summary for {ds_name} ({row_count} rows, {col_count} columns) "
        f"[scope: {scope}]."
    ]
    key_points: list[str] = []
    caveats = list(_DEFAULT_CAVEATS)

    profile = grounded_summary.get("profile")
    if isinstance(profile, dict):
        dup_cnt = profile.get("duplicate_row_count", 0)
        miss_pct = profile.get("total_missing_pct", 0.0)
        narrative_parts.append(
            f"Profiling recorded {miss_pct}% missing cells overall and {dup_cnt} duplicate rows."
        )
        key_points.append(
            f"Profile quality: {profile.get('total_missing_cells', 0)} missing cells "
            f"({miss_pct}%), {dup_cnt} duplicate rows."
        )
        high_missing = profile.get("high_missing_columns") or []
        if high_missing:
            key_points.append(f"High-missingness columns (>=50%): {', '.join(high_missing[:5])}.")
        const_cols = profile.get("constant_columns") or []
        if const_cols:
            key_points.append(f"Constant columns detected: {', '.join(const_cols[:5])}.")

    eda = grounded_summary.get("eda")
    if isinstance(eda, dict):
        top_corr = eda.get("top_correlations") or []
        top = top_corr[0] if top_corr and isinstance(top_corr[0], dict) else None
        col_x = (top.get("x") or top.get("column_x")) if top else None
        col_y = (top.get("y") or top.get("column_y")) if top else None
        if (
            top is not None
            and isinstance(col_x, str)
            and col_x.strip()
            and isinstance(col_y, str)
            and col_y.strip()
        ):
            key_points.append(
                f"Strongest linear correlation: {col_x.strip()} vs {col_y.strip()} "
                f"(r={top.get('correlation')})."
            )
            narrative_parts.append(
                f"EDA analyzed {eda.get('analyzed_row_count')} of {eda.get('total_row_count')} "
                f"rows; top linear correlation is {col_x.strip()} vs {col_y.strip()} "
                f"(r={top.get('correlation')})."
            )
        else:
            narrative_parts.append(
                f"EDA analyzed {eda.get('analyzed_row_count')} of "
                f"{eda.get('total_row_count')} rows."
            )
        if eda.get("sampled"):
            caveats.append("EDA charts used deterministic row sampling for interactive scale.")

    experiment = grounded_summary.get("experiment")
    if isinstance(experiment, dict):
        best_model = experiment.get("best_model_name") or "unknown"
        primary_metric = experiment.get("primary_metric") or "metric"
        seed = experiment.get("random_seed")
        models = experiment.get("models") or []
        best_val = None
        baseline_val = None
        for row in models:
            if not isinstance(row, dict):
                continue
            m = row.get("metrics") or {}
            if row.get("model_name") == best_model:
                best_val = m.get(primary_metric)
            if row.get("is_baseline"):
                baseline_val = m.get(primary_metric)
        narrative_parts.append(
            f"Experiment '{experiment.get('name')}' ({experiment.get('task_type')}, "
            f"target '{experiment.get('target_column')}', seed={seed}) selected {best_model} "
            f"with {primary_metric}={best_val} (baseline={baseline_val})."
        )
        key_points.append(
            f"Best model: {best_model} ({primary_metric}={best_val}) vs baseline ({baseline_val})."
        )
        warnings = experiment.get("warnings") or []
        for warn in warnings[:3]:
            caveats.append(str(warn))

    if question:
        caveats.append(
            "Live AI Q&A was unavailable; this deterministic summary covers stored metrics "
            f"only and may not directly answer: '{question.strip()[:120]}'."
        )

    if not key_points:
        key_points.append(
            f"Dataset contains {row_count} rows and {col_count} columns "
            "with no raw rows sent externally."
        )

    return ExplanationOutput(
        is_ai_assisted=False,
        label="Deterministic Summary (AI Unavailable Fallback)",
        model_name=None,
        prompt_version=PROMPT_VERSION,
        narrative=" ".join(narrative_parts),
        key_points=key_points,
        caveats=caveats,
        fallback_used=True,
        fallback_reason=fallback_reason,
    )


def _extract_chat_completion_text(payload: dict[str, Any]) -> str:
    """Extract assistant content from an OpenAI-compatible chat/completions response."""
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        return ""
    first = choices[0]
    if not isinstance(first, dict):
        return ""
    message = first.get("message")
    if not isinstance(message, dict):
        return ""
    content = message.get("content")
    if isinstance(content, str):
        cleaned = _THINK_BLOCK_RE.sub("", content).strip()
        return cleaned
    if isinstance(content, list):
        parts = [
            str(part.get("text", ""))
            for part in content
            if isinstance(part, dict) and isinstance(part.get("text"), str)
        ]
        cleaned = _THINK_BLOCK_RE.sub("", "\n".join(parts)).strip()
        return cleaned
    return ""


def _decode_json_string_fragment(raw: str) -> str:
    """Decode a potentially truncated JSON string body without raising on incomplete escapes."""
    safe = raw.rstrip()
    if safe.endswith("\\") and not safe.endswith("\\\\"):
        safe = safe[:-1]
    try:
        decoded = json.loads(f'"{safe}"')
        return str(decoded).strip()
    except json.JSONDecodeError:
        return (
            safe.replace('\\"', '"')
            .replace("\\n", " ")
            .replace("\\t", " ")
            .replace("\\\\", "\\")
            .strip()
        )


def _extract_quoted_array_items(section: str) -> list[str]:
    items: list[str] = []
    for match in re.findall(r'"((?:[^"\\]|\\.)*)"', section):
        decoded = _decode_json_string_fragment(match)
        if decoded:
            items.append(decoded)
    return items


def _extract_partial_json_explanation(raw_text: str) -> tuple[str, list[str], list[str]] | None:
    """Recover narrative and complete bullet items when LLM JSON output is truncated."""
    cleaned = raw_text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned).strip()

    narrative_match = re.search(
        r'"narrative"\s*:\s*"((?:[^"\\]|\\.)*)(?:"|$)',
        cleaned,
        flags=re.DOTALL,
    )
    if narrative_match is None:
        return None

    narrative = _decode_json_string_fragment(narrative_match.group(1))
    if not narrative:
        return None

    key_points: list[str] = []
    kp_match = re.search(r'"key_points"\s*:\s*\[(.*)$', cleaned, flags=re.DOTALL)
    if kp_match:
        kp_body = kp_match.group(1)
        cav_split = re.split(r'"caveats"\s*:', kp_body, maxsplit=1)
        key_points = _extract_quoted_array_items(cav_split[0])[:6]

    caveats: list[str] = []
    cav_match = re.search(r'"caveats"\s*:\s*\[(.*)$', cleaned, flags=re.DOTALL)
    if cav_match:
        caveats = _extract_quoted_array_items(cav_match.group(1))[:6]

    for default_caveat in _DEFAULT_CAVEATS:
        if len(caveats) < 5 and default_caveat not in caveats:
            caveats.append(default_caveat)

    return narrative, key_points, caveats


def _parse_structured_explanation(raw_text: str) -> tuple[str, list[str], list[str]]:
    """Parse JSON explanation payload, recovering truncated JSON before plain-text fallback."""
    cleaned = raw_text.strip()
    fence_match = re.match(
        r"^```(?:json)?\s*(.*?)\s*```$", cleaned, flags=re.DOTALL | re.IGNORECASE
    )
    if fence_match:
        cleaned = fence_match.group(1).strip()

    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        recovered = _extract_partial_json_explanation(cleaned)
        if recovered is not None:
            return recovered
        plain = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        plain = re.sub(r"\s*```$", "", plain).strip()
        return plain, [], list(_DEFAULT_CAVEATS)

    if not isinstance(parsed, dict):
        return raw_text.strip(), [], list(_DEFAULT_CAVEATS)

    narrative = str(parsed.get("narrative") or "").strip() or raw_text.strip()
    raw_points = parsed.get("key_points")
    key_points = (
        [str(item).strip() for item in raw_points if str(item).strip()][:6]
        if isinstance(raw_points, list)
        else []
    )
    raw_caveats = parsed.get("caveats")
    caveats = (
        [str(item).strip() for item in raw_caveats if str(item).strip()][:6]
        if isinstance(raw_caveats, list)
        else []
    )
    for default_caveat in _DEFAULT_CAVEATS:
        if len(caveats) < 5 and default_caveat not in caveats:
            caveats.append(default_caveat)

    return narrative, key_points, caveats


class DisabledExplanationService:
    """Fallback-only ExplanationService when AI explanations are disabled or unconfigured."""

    def __init__(self, reason: str = "AI explanations are disabled on the server.") -> None:
        self._reason = reason

    def explain(
        self,
        *,
        scope: str,
        grounded_summary: dict[str, Any],
        question: str | None = None,
    ) -> ExplanationOutput:
        """Return deterministic summary directly without calling an external provider."""
        return build_deterministic_fallback_explanation(
            scope=scope,
            grounded_summary=grounded_summary,
            fallback_reason=self._reason,
            question=question,
        )


class GroqExplanationService:
    """Server-side Groq OpenAI-compatible API client with strict grounding and fallback."""

    def __init__(
        self,
        settings: Settings,
        client: httpx.Client | None = None,
    ) -> None:
        self._settings = settings
        self._client = client

    def explain(
        self,
        *,
        scope: str,
        grounded_summary: dict[str, Any],
        question: str | None = None,
    ) -> ExplanationOutput:
        """Call Groq server-side using compact computed summaries only, with safe fallback."""
        api_key = self._settings.groq_api_key.get_secret_value().strip()
        model_name = self._settings.groq_model.strip() or DEFAULT_GROQ_MODEL
        base_url = (self._settings.groq_base_url.strip() or DEFAULT_GROQ_BASE_URL).rstrip("/")

        if not api_key:
            return build_deterministic_fallback_explanation(
                scope=scope,
                grounded_summary=grounded_summary,
                fallback_reason="Groq API key is not configured on the server.",
                question=question,
            )

        user_prompt_sections = [
            f"Requested analysis scope: {scope}",
            f"Computed summary JSON:\n{json.dumps(grounded_summary, sort_keys=True)}",
        ]
        if question and question.strip():
            user_prompt_sections.append(f"User question: {question.strip()}")
        user_prompt = "\n\n".join(user_prompt_sections)

        request_body = {
            "model": model_name,
            "temperature": 0.2,
            "max_tokens": 1024,
            "messages": [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
        }
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

        try:
            response = request_with_retry(
                "POST",
                f"{base_url}/chat/completions",
                client=self._client,
                headers=headers,
                json=request_body,
                timeout=25.0,
            )
        except httpx.HTTPError as exc:
            logger.warning(
                "Groq API request failed due to network/HTTP error: %s", type(exc).__name__
            )
            return build_deterministic_fallback_explanation(
                scope=scope,
                grounded_summary=grounded_summary,
                fallback_reason=(
                    "Groq AI service is temporarily unreachable; showing deterministic summary."
                ),
                question=question,
            )

        if response.status_code == 429:
            logger.warning("Groq API rate limit reached model=%s", model_name)
            return build_deterministic_fallback_explanation(
                scope=scope,
                grounded_summary=grounded_summary,
                fallback_reason=("Groq AI API rate limit reached; showing deterministic summary."),
                question=question,
            )

        if response.status_code != 200:
            logger.warning(
                "Groq API returned non-200 status=%s model=%s", response.status_code, model_name
            )
            return build_deterministic_fallback_explanation(
                scope=scope,
                grounded_summary=grounded_summary,
                fallback_reason=(
                    f"Groq AI service returned HTTP {response.status_code}; "
                    "showing deterministic summary."
                ),
                question=question,
            )

        try:
            payload = response.json()
        except ValueError:
            logger.warning("Groq API returned invalid JSON payload")
            return build_deterministic_fallback_explanation(
                scope=scope,
                grounded_summary=grounded_summary,
                fallback_reason=(
                    "Groq AI returned an unreadable response; showing deterministic summary."
                ),
                question=question,
            )

        raw_text = _extract_chat_completion_text(payload if isinstance(payload, dict) else {})
        if not raw_text:
            logger.warning("Groq API response contained no text output")
            return build_deterministic_fallback_explanation(
                scope=scope,
                grounded_summary=grounded_summary,
                fallback_reason=(
                    "Groq AI returned an empty response; showing deterministic summary."
                ),
                question=question,
            )

        narrative, key_points, caveats = _parse_structured_explanation(raw_text)
        return ExplanationOutput(
            is_ai_assisted=True,
            label="AI-Assisted Explanation (Grounded in Computed Results)",
            model_name=model_name,
            prompt_version=PROMPT_VERSION,
            narrative=narrative,
            key_points=key_points,
            caveats=caveats,
            fallback_used=False,
            fallback_reason=None,
        )


def create_explanation_service(
    settings: Settings,
    client: httpx.Client | None = None,
) -> ExplanationService:
    """Instantiate the configured ExplanationService provider."""
    provider = settings.ai_provider.strip().lower() or DEFAULT_AI_PROVIDER
    if provider == "groq":
        return GroqExplanationService(settings=settings, client=client)
    if provider in ("disabled", "none", "off"):
        return DisabledExplanationService("AI explanations are disabled via AI_PROVIDER.")
    logger.warning("Unsupported AI_PROVIDER configured: %s", provider)
    return DisabledExplanationService(
        f"Configured AI_PROVIDER '{provider}' is unsupported; showing deterministic summary."
    )


def get_explanation_service(request: Request) -> ExplanationService:
    """Resolve the active ExplanationService from app state or runtime settings."""
    custom: ExplanationService | None = getattr(request.app.state, "explanation_service", None)
    if custom is not None:
        return custom
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    return create_explanation_service(settings=settings)


ExplanationServiceDep = Annotated[ExplanationService, Depends(get_explanation_service)]
