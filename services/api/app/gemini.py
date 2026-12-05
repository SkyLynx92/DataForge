"""Server-side Gemini explanation service with grounded prompting and non-AI fallback."""

import json
import logging
import re
from dataclasses import dataclass
from typing import Annotated, Any, Protocol

import httpx
from fastapi import Depends, Request

from services.api.app.config import Settings, get_settings
from services.api.app.http_client import request_with_retry

logger = logging.getLogger("dataforge.gemini")

PROMPT_VERSION = "v1.0.0"
DEFAULT_GEMINI_MODEL = "gemini-4-hydrogen"
_GEMINI_INTERACTIONS_URL = "https://generativelanguage.googleapis.com/v1/interactions"

_DEFAULT_CAVEATS = [
    "Correlations and feature associations do not establish causal relationships.",
    (
        "Evaluation metrics reflect the configured split, seed, and dataset quality; "
        "they do not guarantee generalization to unseen distributions."
    ),
]

_SYSTEM_PROMPT = (
    "You are DataForge's grounded data-science assistant. Explain ONLY the supplied JSON summary "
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
    """Normalized explanation result returned by Gemini or the deterministic fallback."""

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
    """Contract for generating grounded dataset/experiment explanations."""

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
    """Produce an accurate, non-AI deterministic summary when Gemini is unavailable."""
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
        if top_corr and isinstance(top_corr[0], dict):
            top = top_corr[0]
            key_points.append(
                f"Strongest linear correlation: {top.get('column_x')} vs {top.get('column_y')} "
                f"(r={top.get('correlation')})."
            )
            narrative_parts.append(
                f"EDA analyzed {eda.get('analyzed_row_count')} of {eda.get('total_row_count')} "
                f"rows; top linear correlation is {top.get('column_x')} vs {top.get('column_y')} "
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
            "Live Gemini Q&A was unavailable; this deterministic summary covers stored metrics "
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


def _extract_interaction_text(payload: dict[str, Any]) -> str:
    """Extract generated text from Gemini Interactions API JSON response."""
    direct = payload.get("output_text")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()

    outputs = payload.get("outputs")
    if isinstance(outputs, list):
        parts: list[str] = []
        for item in outputs:
            if isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
        joined = "\n".join(parts).strip()
        if joined:
            return joined

    steps = payload.get("steps")
    if isinstance(steps, list):
        for step in reversed(steps):
            if not isinstance(step, dict):
                continue
            if step.get("type") == "model_output" or "content" in step or "parts" in step:
                content = step.get("content") or step.get("parts")
                if isinstance(content, list):
                    texts = [
                        part["text"]
                        for part in content
                        if isinstance(part, dict) and isinstance(part.get("text"), str)
                    ]
                    if texts:
                        return "\n".join(texts).strip()
                if isinstance(step.get("text"), str) and step["text"].strip():
                    return str(step["text"]).strip()

    return ""


def _parse_structured_explanation(raw_text: str) -> tuple[str, list[str], list[str]]:
    """Parse JSON explanation payload, gracefully falling back to plain text narrative."""
    cleaned = raw_text.strip()
    fence_match = re.match(
        r"^```(?:json)?\s*(.*?)\s*```$", cleaned, flags=re.DOTALL | re.IGNORECASE
    )
    if fence_match:
        cleaned = fence_match.group(1).strip()

    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        return raw_text.strip(), [], list(_DEFAULT_CAVEATS)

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


class GeminiExplanationService:
    """Server-side Gemini Interactions API client with strict grounding and fallback."""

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
        """Call Gemini server-side using compact computed summaries only, with safe fallback."""
        api_key = self._settings.gemini_api_key.get_secret_value().strip()
        model_name = self._settings.gemini_model.strip() or DEFAULT_GEMINI_MODEL

        if not api_key:
            return build_deterministic_fallback_explanation(
                scope=scope,
                grounded_summary=grounded_summary,
                fallback_reason="Gemini API key is not configured on the server.",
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
            "system_instruction": _SYSTEM_PROMPT,
            "input": user_prompt,
            "store": False,
        }
        headers = {
            "x-goog-api-key": api_key,
            "Content-Type": "application/json",
        }

        try:
            response = request_with_retry(
                "POST",
                _GEMINI_INTERACTIONS_URL,
                client=self._client,
                headers=headers,
                json=request_body,
                timeout=25.0,
            )
        except httpx.HTTPError as exc:
            logger.warning(
                "Gemini API request failed due to network/HTTP error: %s", type(exc).__name__
            )
            return build_deterministic_fallback_explanation(
                scope=scope,
                grounded_summary=grounded_summary,
                fallback_reason=(
                    "Gemini service is temporarily unreachable; showing deterministic summary."
                ),
                question=question,
            )

        if response.status_code != 200:
            logger.warning(
                "Gemini API returned non-200 status=%s model=%s", response.status_code, model_name
            )
            return build_deterministic_fallback_explanation(
                scope=scope,
                grounded_summary=grounded_summary,
                fallback_reason=(
                    f"Gemini service returned HTTP {response.status_code}; "
                    "showing deterministic summary."
                ),
                question=question,
            )

        try:
            payload = response.json()
        except ValueError:
            logger.warning("Gemini API returned invalid JSON payload")
            return build_deterministic_fallback_explanation(
                scope=scope,
                grounded_summary=grounded_summary,
                fallback_reason=(
                    "Gemini returned an unreadable response; showing deterministic summary."
                ),
                question=question,
            )

        raw_text = _extract_interaction_text(payload if isinstance(payload, dict) else {})
        if not raw_text:
            logger.warning("Gemini API response contained no text output")
            return build_deterministic_fallback_explanation(
                scope=scope,
                grounded_summary=grounded_summary,
                fallback_reason="Gemini returned an empty response; showing deterministic summary.",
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


def get_explanation_service(request: Request) -> ExplanationService:
    """Resolve the active ExplanationService from app state or runtime settings."""
    custom = getattr(request.app.state, "explanation_service", None)
    if custom is not None:
        return custom  # type: ignore[no-any-return]
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    return GeminiExplanationService(settings=settings)


ExplanationServiceDep = Annotated[ExplanationService, Depends(get_explanation_service)]
