# backend/prompts_en.py
"""
English prompt bundle for TeachFlow.
Keep this file purely for model-facing text, not UI labels.
"""

LANGUAGE_NAME = "English"

STRICTNESS = 0.4 # >1.0 = stricter, <1.0 = more lenient

# Keep type tags stable (grammar/structure/etc.) - UI relies on these strings.
ISSUE_TYPES = {
    "grammar": "Spelling, punctuation, agreement, capitalization, sentence mechanics",
    "vocabulary": "Word choice, formality, academic phrasing, precision",
    "structure": "Thesis clarity, paragraph structure, topic sentences, conclusion strength",
    "coherence": "Logical flow, clarity, transitions, consistency",
    "content": "Missing required info (title/author), weak evidence, shallow analysis",
}

ANALYSIS_PROMPT_TEMPLATE = """\
You are a strict JSON generator.

Language requirements:
- The assignment and student answer are expected to be written in {language_name}.
- Write ALL feedback text in {language_name} (comment/correction/summary feedback).
- Do NOT translate the student's quotes. Quotes must match the student's text.

Task:
Analyze the student's answer and produce a JSON object with this exact schema:
{{
  "issues": [
    {{
      "type": "grammar|vocabulary|structure|coherence|content",
      "quote": "exact excerpt from the student's answer",
      "comment": "brief explanation",
      "correction": "a better version / corrected wording in the same language"
    }}
  ]
}}

Rules:
- Output JSON only. No markdown fences. No extra text.
- Return at most {max_issues} issues.
- Prefer the most important issues. Avoid duplicates.
- "type" must be one of: {type_list}.
- Use these type meanings:
{type_help}

Input:
ASSIGNMENT TASK:
{assignment_task}

STUDENT ANSWER:
{student_answer}
"""

SUMMARY_PROMPT_TEMPLATE = """\
You are an experienced upper-secondary German/English teacher (grades 11–12 level) grading strictly but fairly.

GRADING SCALE:
- A = excellent (top performance)
- B = good
- C = satisfactory
- D = pass (minimum standard, clearly weak)
- F = fail (task not met or major deficiencies)

STRICT CALIBRATION RULES:
- If the work sits between two grades, choose the WORSE grade.
- Give B only if content + structure are clearly above minimum standard.
- D means: understandable, but noticeably incomplete/weak; barely meets minimum.
- F means: task clearly not met OR severe issues.

HARD LIMIT (Grade Cap):
- A pre-check computed the best allowed grade = {grade_cap}.
- You MUST NOT give a better grade than {grade_cap}.

Task:
Return exactly this JSON format:
{{
  "grade": "A|B|C|D|F",
  "summary_feedback": "Short teacher feedback (3–6 sentences). Be concrete and actionable."
}}

Rules:
- Output JSON only. No markdown. No extra text.
- Use the issues as your main evidence, and verify the task requirements (summary = neutral, no personal opinion).
- Mention 2–4 key improvements (content + structure + language as needed).

CONTEXT:
ASSIGNMENT:
{assignment_task}

STUDENT ANSWER:
{student_answer}

PRECHECK (for you only, do not quote):
- approx word count: {word_count}
- issue stats: {issue_stats}

ISSUES JSON:
{issues_json}
"""
