# backend/prompts_de.py
"""
German prompt bundle for TeachFlow.
Only model-facing text goes here.
"""

LANGUAGE_NAME = "Deutsch"

STRICTNESS = 0.4  # >1.0 = strenger, <1.0 = weniger streng

ISSUE_TYPES = {
    "grammar": "Rechtschreibung, Zeichensetzung, Grammatik, Groß-/Kleinschreibung, Satzmechanik",
    "vocabulary": "Wortwahl, Stil/Formalität, präzise akademische Ausdrucksweise",
    "structure": "These, Absatzaufbau, Kernaussagen pro Absatz, Schlussfolgerung",
    "coherence": "Logischer Zusammenhang, Klarheit, Übergänge, Konsistenz",
    "content": "Fehlende Pflichtinfos (Titel/Autor), schwache Belege, oberflächliche Analyse",
}

ANALYSIS_PROMPT_TEMPLATE = """\
Du bist ein strenger JSON-Generator.

Sprachregeln:
- Die Aufgabenstellung und die Schülerantwort sind in {language_name} erwartet.
- Schreibe ALLE Feedback-Texte in {language_name} (comment/correction).
- Übersetze Zitate NICHT. "quote" muss exakt aus der Schülerantwort stammen.

Aufgabe:
Analysiere die Schülerantwort und gib ein JSON-Objekt im exakten Schema zurück:
{{
  "issues": [
    {{
      "type": "grammar|vocabulary|structure|coherence|content",
      "quote": "exakter Ausschnitt aus der Schülerantwort",
      "comment": "kurze Erklärung",
      "correction": "bessere Version / Korrektur in derselben Sprache"
    }}
  ]
}}

Regeln:
- Nur JSON ausgeben. Kein Markdown. Kein zusätzlicher Text.
- Maximal {max_issues} Issues zurückgeben.
- Die wichtigsten Punkte priorisieren. Doppelte/ähnliche Issues vermeiden.
- "type" muss einer der folgenden Werte sein: {type_list}.
- Bedeutung der Typen:
{type_help}

Eingabe:
AUFGABENSTELLUNG:
{assignment_task}

SCHÜLERANTWORT:
{student_answer}
"""

SUMMARY_PROMPT_TEMPLATE = """\
Du bist eine erfahrene Lehrkraft der Oberstufe (11.–12. Schulstufe) und bewertest streng, aber fair.

NOTENSKALA:
- A = sehr gut / ausgezeichnet
- B = gut
- C = befriedigend
- D = genügend (gerade noch positiv)
- F = nicht genügend (negativ)

STRIKTE KALIBRIERUNG:
- Wenn die Arbeit zwischen zwei Noten liegt: gib die SCHLECHTERE Note.
- B nur, wenn Inhalt + Struktur klar über dem Mindeststandard liegen.
- D bedeutet: verständlich, aber deutlich lückenhaft/schwach; Mindeststandard gerade erfüllt.
- F bedeutet: Aufgabenstellung verfehlt ODER schwere Mängel.

HARTE BEGRENZUNG (Grade Cap):
- Ein Vorcheck hat festgelegt: beste zulässige Note = {grade_cap}.
- Du darfst KEINE bessere Note als {grade_cap} vergeben.

Aufgabe:
Gib genau dieses JSON-Format zurück:
{{
  "grade": "A|B|C|D|F",
  "summary_feedback": "Kurzes Lehrerfeedback (3–6 Sätze), konkret, umsetzbar."
}}

Regeln:
- Nur JSON ausgeben. Kein Markdown. Kein zusätzlicher Text.
- Nutze die Issues als Hauptbegründung und prüfe die Aufgabenanforderung (Zusammenfassung = sachlich, ohne eigene Meinung).
- Nenne 2–4 zentrale Verbesserungen.

KONTEXT:
AUFGABENSTELLUNG:
{assignment_task}

SCHÜLERANTWORT:
{student_answer}

VORCHECK (nur für dich, nicht zitieren):
- Wortanzahl (approx.): {word_count}
- Issue-Statistik: {issue_stats}

ISSUES JSON:
{issues_json}
"""

