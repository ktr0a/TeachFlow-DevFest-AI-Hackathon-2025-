# backend/prompting.py
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from . import prompts_de, prompts_en

Language = Literal["english", "german"]


@dataclass(frozen=True)
class PromptBundle:
    language_name: str
    issue_types: dict[str, str]
    analysis_template: str
    summary_template: str
    strictness: float


def get_prompts(language: Language) -> PromptBundle:
    if language == "german":
        return PromptBundle(
            language_name=prompts_de.LANGUAGE_NAME,
            issue_types=prompts_de.ISSUE_TYPES,
            analysis_template=prompts_de.ANALYSIS_PROMPT_TEMPLATE,
            summary_template=prompts_de.SUMMARY_PROMPT_TEMPLATE,
            strictness=float(getattr(prompts_de, "STRICTNESS", 1.0)),
        )

    return PromptBundle(
        language_name=prompts_en.LANGUAGE_NAME,
        issue_types=prompts_en.ISSUE_TYPES,
        analysis_template=prompts_en.ANALYSIS_PROMPT_TEMPLATE,
        summary_template=prompts_en.SUMMARY_PROMPT_TEMPLATE,
        strictness=float(getattr(prompts_en, "STRICTNESS", 1.0)),
    )
