#!/usr/bin/env python3
"""Deterministic style statistics for one chapter.

Usage: style_stats.py <chapter.md>
Output: JSON on stdout (exit 0), or a message on stderr (exit 1).

These are the numbers a judge should not be asked to count by eye: sentence and
paragraph length spread, punctuation density, generic simile density.
"""
import json
import re
import statistics
import sys

# Comparison words. Matching is lexical, so the hits are candidates: "看着像" or a quoted 「像」
# is not a simile. The obvious non-similes are excluded here; the rest is listed with its
# context so that a reader can confirm.
SIMILE = re.compile(
    r"好似|仿佛|宛如|宛若|犹如|如同|好像|恍若|仿若|似的"
    r"|(?<![画图影肖偶录想头雕佛塑神人好不「『])像(?![样话素」』])"
    r"|(?<![相类近看貌疑神形好])似(?![乎的曾])")
MAX_CANDIDATES = 30
SENTENCE_END = re.compile(r"[。！？!?…]+[」』”’\"']*")


def main() -> int:
    if len(sys.argv) != 2:
        sys.stderr.write("Usage: style_stats.py <chapter.md>\n")
        return 1
    try:
        with open(sys.argv[1], "r", encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        sys.stderr.write(f"style_stats.py: {e}\n")
        return 1
    paragraphs = [p.strip() for p in text.splitlines() if p.strip() and not p.lstrip().startswith("#")]
    body = "\n".join(paragraphs)
    chars = len(re.sub(r"\s+", "", body))
    kchars = chars / 1000 if chars else 0
    sentences = [s for s in (re.sub(r"\s+", "", x) for x in SENTENCE_END.split(body)) if s]
    sent_lens = [len(s) for s in sentences]
    para_lens = [len(re.sub(r"\s+", "", p)) for p in paragraphs]
    single = sum(1 for p in paragraphs if len([s for s in SENTENCE_END.split(p) if s.strip()]) <= 1)

    def per_k(n):
        return round(n / kchars, 2) if kchars else 0.0

    def spread(values):
        return round(statistics.pstdev(values), 2) if len(values) > 1 else 0.0

    para_mean = statistics.mean(para_lens) if para_lens else 0
    candidates = [{"paragraph": n, "word": m.group(0), "text": p[max(0, m.start() - 12):m.end() + 12]}
                  for n, p in enumerate(paragraphs, 1) for m in SIMILE.finditer(p)]
    out = {
        "chars": chars,
        "paragraphs": len(paragraphs),
        "sentences": len(sentences),
        "sentence_length_mean": round(statistics.mean(sent_lens), 2) if sent_lens else 0.0,
        "sentence_length_std_dev": spread(sent_lens),
        "longest_sentence_chars": max(sent_lens) if sent_lens else 0,
        "paragraph_length_cv": round(spread(para_lens) / para_mean, 2) if para_mean else 0.0,
        "single_sentence_paragraph_ratio": round(single / len(paragraphs), 2) if paragraphs else 0.0,
        "ellipsis_per_kchars": per_k(len(re.findall(r"…+|\.{3,}", body))),
        "exclamation_per_kchars": per_k(len(re.findall(r"[！!]", body))),
        "em_dash_count": len(re.findall(r"—+", body)),
        "simile_per_kchars": per_k(len(candidates)),
        "simile_max_per_paragraph": max((len(SIMILE.findall(p)) for p in paragraphs), default=0),
        "simile_candidates": candidates[:MAX_CANDIDATES],
        "dialogue_paragraph_ratio": round(
            sum(1 for p in paragraphs if p[:1] in "「『“\"") / len(paragraphs), 2) if paragraphs else 0.0,
    }
    sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
