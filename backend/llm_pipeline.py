"""
LLM grading pipeline for analyzing OCR'd student essays and producing feedback.

Prompts are selected by language via prompting.py (prompts_en.py / prompts_de.py).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Dict, List, Tuple

from openai import OpenAI

from . import cfg
from .prompting import Language, get_prompts

DEBUG = False  # set True to print raw LLM output

# Path configuration aligned to the Hackathon root:
# Hackathon/
#   teachflow/
#     backend/  <-- this file lives here
#   Input/
#   Output/
BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent
INPUT_DIR = PROJECT_ROOT / "Input"
OUTPUT_DIR = PROJECT_ROOT / "Output"
DB_MOCKUP_DIR = PROJECT_ROOT / "db_mockup"


GRADE_ORDER = ["A", "B", "C", "D", "F"]  # A best, F worst


def worse_or_equal_grade(a: str, b: str) -> str:
    """Return the worse (or equal) grade between a and b."""
    try:
        return a if GRADE_ORDER.index(a) >= GRADE_ORDER.index(b) else b
    except ValueError:
        return "C"


def count_words(text: str) -> int:
    """Approximate word count for simple guardrails."""
    return len([w for w in (text or "").strip().split() if w])


def compute_issue_counts(issues: list[dict]) -> dict[str, int]:
    """Count issues by type."""
    counts: dict[str, int] = {}
    for it in issues:
        t = str(it.get("type") or "").strip().lower()
        if not t:
            continue
        counts[t] = counts.get(t, 0) + 1
    return counts


def format_issue_stats(counts: dict[str, int]) -> str:
    """Human-readable issue stats for the prompt."""
    if not counts:
        return "none"
    return ", ".join([f"{k}:{v}" for k, v in sorted(counts.items())])


def detect_opinion_markers_de(text: str) -> bool:
    lowered = (text or "").lower()
    markers = ["ich finde", "meiner meinung", "ich denke", "ich glaube", "wir sollten", "man sollte"]
    return any(m in lowered for m in markers)


def detect_opinion_markers_en(text: str) -> bool:
    lowered = (text or "").lower()
    markers = ["i think", "in my opinion", "i believe", "we should", "should", "personally"]
    return any(m in lowered for m in markers)


def compute_grade_cap(student_answer: str, issues: list[dict], strictness: float, language: Language) -> str:
    """
    Compute a strict maximum grade based on simple rules.
    strictness > 1.0 => stricter (lower caps)
    strictness < 1.0 => more lenient (higher caps)
    """
    cap = "A"
    wc = count_words(student_answer or "")
    counts = compute_issue_counts(issues)
    total = sum(counts.values())

    # Scale thresholds by strictness (higher strictness => easier to trigger caps)
    def scaled(n: int) -> int:
        # Example: strictness 1.3 makes thresholds smaller -> caps trigger earlier
        return max(1, int(n / max(strictness, 0.1)))

    # Word count guardrails (adjust ranges if your demo uses a different target)
    if wc < 120:
        cap = worse_or_equal_grade(cap, "F")
    elif wc < 160:
        cap = worse_or_equal_grade(cap, "D")

    # Opinion marker (summary should be neutral)
    if language == "german":
        if detect_opinion_markers_de(student_answer):
            cap = worse_or_equal_grade(cap, "D")
    else:
        if detect_opinion_markers_en(student_answer):
            cap = worse_or_equal_grade(cap, "D")

    # Content and structure issues are the main drivers
    if counts.get("content", 0) >= scaled(2):
        cap = worse_or_equal_grade(cap, "D")
    elif counts.get("content", 0) >= scaled(1):
        cap = worse_or_equal_grade(cap, "C")

    if counts.get("structure", 0) >= scaled(2):
        cap = worse_or_equal_grade(cap, "C")

    if counts.get("coherence", 0) >= scaled(2):
        cap = worse_or_equal_grade(cap, "C")

    # Many total issues => cannot be top grades
    if total >= scaled(10):
        cap = worse_or_equal_grade(cap, "D")
    elif total >= scaled(6):
        cap = worse_or_equal_grade(cap, "C")

    return cap


def _split_or_extract_task_and_answer(essay_text: str, assignment_task: str | None) -> tuple[str, str]:
    if assignment_task and assignment_task.strip():
        return assignment_task.strip(), essay_text.strip()

    text = (essay_text or "").strip()
    markers = [
        ("Assignment task:", "Student answer:"),
        ("ASSIGNMENT TASK:", "STUDENT ANSWER:"),
        ("AUFGABENSTELLUNG:", "SCHÜLERANTWORT:"),
    ]
    for task_marker, answer_marker in markers:
        if task_marker in text and answer_marker in text:
            before, after = text.split(answer_marker, 1)
            task_part = before.split(task_marker, 1)[1].strip() if task_marker in before else ""
            return task_part, after.strip()

    return "", text


def _parse_model_json(raw: str, *, student_label: str = "") -> dict:
    cleaned = (raw or "").strip()

    if cleaned.startswith("```"):
        parts = cleaned.split("```")
        cleaned = parts[1].strip() if len(parts) > 1 else cleaned

    if "```" in cleaned:
        parts = cleaned.split("```")
        cleaned = max(parts, key=len).strip()

    cleaned = cleaned.replace(",}", "}")
    cleaned = cleaned.replace(",]", "]")
    cleaned = cleaned.lstrip(";").strip()

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError as exc:
        label = f" for {student_label}" if student_label else ""
        print(f"[ERROR] Invalid JSON returned by model{label}: {exc}")
        print("----- RAW MODEL OUTPUT START -----")
        print(cleaned)
        print("----- RAW MODEL OUTPUT END -----")
        raise


def save_json(path: Path, data: dict) -> None:
    """Save a dict as JSON, creating parent directories if needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def load_json(path: Path) -> dict:
    """Load JSON data from a file."""
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


class LLMGrader:
    """Handles the two-step LLM grading process."""

    def __init__(self, model_name: str | None = None) -> None:
        self.model_name = model_name or cfg.LLM_MODEL_NAME
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY environment variable is not set.")
        self.client = OpenAI(api_key=api_key)

    def _call_llm(self, system_prompt: str, user_prompt: str, max_completion_tokens: int = 10000) -> str:
        """
        Stable call to the OpenAI Responses API.
        This SDK version requires max_output_tokens (NOT max_completion_tokens).
        """
        response = self.client.responses.create(
            model=self.model_name,
            max_output_tokens=max_completion_tokens,
            input=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )

        # Preferred (automatic) text extraction
        if hasattr(response, "output_text") and response.output_text:
            return response.output_text

        # Fallback: extract block text
        try:
            chunks = []
            for msg in response.output:
                if hasattr(msg, "content"):
                    for block in msg.content:
                        if hasattr(block, "text"):
                            chunks.append(block.text)
            if chunks:
                return "".join(chunks)
        except Exception:
            pass

        # Final fallback: debug string
        return str(response)

    def _call_llm_json(self, user_prompt: str, *, student_label: str = "") -> dict:
        system_prompt = cfg.LLM_SYSTEM_PROMPT
        raw = self._call_llm(system_prompt, user_prompt)
        if DEBUG:
            print("----- RAW MODEL OUTPUT -----")
            print(raw)
            print("----- END RAW OUTPUT -------")
        return _parse_model_json(raw, student_label=student_label)

    def analyze_text(
        self,
        student_answer: str,
        student: dict,
        *,
        assignment_task: str = "",
        language: Language = "english",
        max_issues: int = 12,
    ) -> dict:
        """
        Run the analysis chain to detect issues.
        Returns a dict with key 'issues' (list of issue dicts).
        """
        prompts = get_prompts(language)
        type_list = "|".join(prompts.issue_types.keys())
        type_help = "\n".join([f"- {k}: {v}" for k, v in prompts.issue_types.items()])
        user_prompt = prompts.analysis_template.format(
            language_name=prompts.language_name,
            max_issues=max_issues,
            type_list=type_list,
            type_help=type_help,
            assignment_task=(assignment_task or "").strip(),
            student_answer=(student_answer or "").strip(),
        )
        student_label = str(student.get("full_name") or "").strip() or str(student.get("id") or "").strip()
        return self._call_llm_json(user_prompt, student_label=student_label)

    def summarize_feedback(
        self,
        student_answer: str,
        issues: List[dict],
        student: dict,
        *,
        assignment_task: str = "",
        language: Language = "english",
    ) -> dict:
        """
        Run the summary chain to produce grade and summary feedback.
        Returns a dict with keys 'grade' and 'summary_feedback'.
        """
        issues_json = json.dumps({"issues": issues}, ensure_ascii=False)
        prompts = get_prompts(language)
        wc = count_words(student_answer or "")
        issue_counts = compute_issue_counts(issues)
        issue_stats = format_issue_stats(issue_counts)
        grade_cap = compute_grade_cap(student_answer or "", issues, prompts.strictness, language)
        user_prompt = prompts.summary_template.format(
            language_name=prompts.language_name,
            assignment_task=(assignment_task or "").strip(),
            student_answer=(student_answer or "").strip(),
            issues_json=issues_json,
            word_count=wc,
            issue_stats=issue_stats,
            grade_cap=grade_cap,
        )
        student_label = str(student.get("full_name") or "").strip() or str(student.get("id") or "").strip()
        summary_obj = self._call_llm_json(user_prompt, student_label=student_label)

        model_grade = str(summary_obj.get("grade") or "").strip().upper()
        if model_grade not in GRADE_ORDER:
            model_grade = "C"

        cap_grade = str(grade_cap or "").strip().upper()
        if cap_grade not in GRADE_ORDER:
            cap_grade = "C"

        final_grade = model_grade
        if GRADE_ORDER.index(final_grade) < GRADE_ORDER.index(cap_grade):
            final_grade = cap_grade

        summary_obj["grade"] = final_grade
        return summary_obj

    @staticmethod
    def build_final_json(student_id: str, student: dict, issues: List[dict], summary: dict) -> dict:
        """Combine issues and summary into the final schema."""
        return {
            "student_id": student_id,
            "name": f"{student.get('surname', '').strip()} {student.get('lastname', '').strip()}".strip(),
            "grade": summary.get("grade"),
            "summary_feedback": summary.get("summary_feedback"),
            "issues": issues,
        }


def grade_single_student_essay(
    student_id: str,
    essay_text: str,
    *,
    assignment_task: str | None = None,
    language: Language = "english",
) -> dict:
    """
    Convenience function for FastAPI:
    - Looks up student info from cfg.STUDENTS
    - Runs analysis + summary via LLMGrader
    - Returns the final JSON result as a dict.

    This does NOT write any files. It is pure logic.
    """
    students = build_students_map_from_cfg()
    student = students.get(str(student_id))
    if not student:
        raise ValueError(f"No student found for ID {student_id}")

    grader = LLMGrader()

    assignment_task_text, student_answer = _split_or_extract_task_and_answer(essay_text, assignment_task)

    # Step 1: analysis (issues)
    analysis = grader.analyze_text(
        student_answer,
        student,
        assignment_task=assignment_task_text,
        language=language,
    )
    issues = analysis.get("issues", [])
    if not isinstance(issues, list):
        issues = []

    # Step 2: summary (grade + summary_feedback)
    summary = grader.summarize_feedback(
        student_answer,
        issues,
        student,
        assignment_task=assignment_task_text,
        language=language,
    )

    # Build final JSON
    final_json = grader.build_final_json(str(student_id), student, issues, summary)
    return final_json


def build_students_map_from_cfg() -> Dict[str, dict]:
    """
    Helper to build a {student_id: student_dict} map from cfg.STUDENTS.

    Each value in cfg.STUDENTS is a full name string "Surname Lastname".
    We split it into surname / lastname for compatibility with the prompts.
    """
    students: Dict[str, dict] = {}

    for sid, full_name in cfg.STUDENTS.items():
        full_name = str(full_name).strip()
        parts = full_name.split(maxsplit=1)
        if len(parts) == 2:
            surname, lastname = parts
        elif len(parts) == 1:
            surname, lastname = parts[0], ""
        else:
            surname, lastname = "", ""

        students[str(sid)] = {
            "id": str(sid),
            "surname": surname,
            "lastname": lastname,
            "full_name": full_name,
        }

    return students


def run_llm_pipeline(raw_ocr_list: List[Tuple[str, str]], students_map: Dict[str, dict]) -> None:
    """
    Execute the LLM grading pipeline over a list of (student_id, ocr_text).
    Saves raw outputs to Output/, waits for manual edits in Input/, then saves final JSONs to db_mockup/.
    """
    DB_MOCKUP_DIR.mkdir(parents=True, exist_ok=True)
    # Ensure all student IDs in students_map are strings
    students_map = {str(k): v for k, v in students_map.items()}
    grader = LLMGrader()

    for student_id, ocr_text in raw_ocr_list:
        student = students_map.get(student_id)
        if not student:
            print(f"[WARN] No student info found for ID {student_id}, skipping.")
            continue

        print(f"Running analysis for ID {student_id}...")
        try:
            analysis = grader.analyze_text(ocr_text, student)
        except Exception as exc:
            print(f"[ERROR] Analysis failed for ID {student_id}: {exc}")
            continue

        issues = analysis.get("issues", [])

        print(f"Running summary for ID {student_id}...")
        try:
            summary = grader.summarize_feedback(ocr_text, issues, student)
        except Exception as exc:
            print(f"[ERROR] Summary failed for ID {student_id}: {exc}")
            continue

        final_json = grader.build_final_json(student_id, student, issues, summary)

        # Save raw LLM outputs
        raw_output_path = OUTPUT_DIR / f"{student_id}.json"
        save_json(raw_output_path, final_json)

        # Provide an editable copy for the simulated frontend
        editable_input_path = INPUT_DIR / f"{student_id}.json"
        save_json(editable_input_path, final_json)

        print(f"Raw LLM JSON saved to {raw_output_path}")
        print(f"Editable JSON prepared at {editable_input_path}")

        # Wait for manual editing
        input("Please edit the file now, then press ENTER to continue...")

        # Load edited JSON
        try:
            edited = load_json(editable_input_path)
        except Exception as exc:
            print(f"[ERROR] Failed to load edited JSON for ID {student_id}: {exc}")
            continue

        required_keys = {"grade", "summary_feedback", "issues"}
        missing = required_keys - set(edited.keys())
        if missing:
            print(f"[WARN] Edited JSON missing keys {missing} for ID {student_id}")
            print("Edited JSON was:", edited)
            continue

        if not isinstance(edited["issues"], list):
            print(f"[WARN] 'issues' must be a list for ID {student_id}")
            continue

        # Check issues structure
        for issue in edited["issues"]:
            if not isinstance(issue, dict):
                print(f"[WARN] Issue is not a dict in ID {student_id}")
                break

        edited["grade"] = str(edited.get("grade", "")).strip()
        edited["summary_feedback"] = str(edited.get("summary_feedback", "")).strip()

        results_path = DB_MOCKUP_DIR / f"{student_id}.final.json"
        save_json(results_path, edited)
        print(f"Final JSON saved to {results_path}")


if __name__ == "__main__":
    """
    CLI test entrypoint:

    - Uses cfg.DEMO_ESSAY_PAIRS as the essay input.
    - Uses cfg.STUDENTS to resolve student metadata.
    - Runs the full LLM pipeline and writes:
        - Output/{id}.json
        - db_mockup/{id}.final.json (after manual edit step).
    """
    raw_ocr_list = [(str(sid), str(text)) for sid, text in cfg.DEMO_ESSAY_PAIRS]
    students_map = build_students_map_from_cfg()

    print("Running LLM pipeline with demo essay pairs from cfg.DEMO_ESSAY_PAIRS...")
    print("Pairs:", raw_ocr_list)
    run_llm_pipeline(raw_ocr_list, students_map)
