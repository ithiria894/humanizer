#!/usr/bin/env python3
"""Observable English style audit. This is not an AI detector."""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import math
import re
import sys
from pathlib import Path


PATTERNS = {
    "generic_opening": [
        r"\bi hope this (?:email|message) finds you well\b",
        r"\bi am writing to (?:inquire|express my interest|request)\b",
    ],
    "mechanical_transition": [
        r"(?m)^\s*(?:additionally|furthermore|moreover|in conclusion|to conclude),",
    ],
    "abstract_admissions_language": [
        r"\b(?:academic journey|unique perspective|passion for learning|esteemed institution|strong candidate|transformative experience)\b",
    ],
    "inflated_verb": [
        r"\b(?:utilize|leverage|facilitate|endeavor|demonstrate my commitment|foster)\b",
    ],
    "stock_contrast": [
        r"\bnot only\b.{0,100}\bbut also\b",
        r"\bit is not merely\b.{0,100}\bit is\b",
    ],
    "participial_tail": [
        r",\s*(?:highlighting|demonstrating|underscoring|showcasing|reflecting|reinforcing)\b",
    ],
}

# Expert human-reader clues, Russell, Karpinska & Iyyer, ACL 2025, Table 12 ("AI vocabulary")
# and Table 3/17 (sentence structure, clarity), p. 5362.
EXPERT_AI_VOCAB = """aspect challenges climate community component development dreams environment exploration
importance landscape manifold multifaceted nuance possibilities professional quest realm revolution roadmap role
significance tapestry testament toolkit whimsy capturing consider delve elevate embrace empower enact enhance engage
ensure evoking evolving explore fostering guiding harness highlights improve integrate intricate jeopardizing journey
navigating navigate offering partaking resonate revolutionize shape seamlessly tailor transcend underscores
authentic comprehensive crafted creative critical crucial curated deeper diverse elegant essential groundbreaking
meaningful paramount pivotal powerful profound quirky robust seamless significant straightforward structured
sustainable transformative valuable vast vibrant vivid whimsical additionally aptly creatively moreover successfully
health life change support understanding key complex hidden notes""".split()
EXPERT_AI_PHRASES = [
    r"\bdive into\b", r"\bgrand scheme\b", r"\bas we \w+ the\b", r"\bcautionary tale\b", r"\bconnect with\b",
    r"\bhas shaped the\b", r"\bin a world (?:of|where)\b", r"\bin conclusion\b", r"\bin summary\b",
    r"\bit'?s crucial to\b", r"\bit'?s important to note\b", r"\bit'?s not (?:about|just) .{0,60}?,? it'?s\b",
    r"\bnot only\b.{0,100}\bbut also\b", r"\bpacks? a punch\b", r"\bpaving the way\b", r"\bpersonal growth\b",
    r"\bquality of life\b", r"\bremember that\b", r"\bsimple yet\b", r"\bstep-by-step\b", r"\bsuch as\b",
    r"\bthe effects of\b", r"\bthe rise of\b", r"\btheir understanding of\b", r"\bto mitigate the risk\b",
    r"\bweaving\b", r"\bwhen it comes to\b",
]
LESSON_SENTENCE = r"\b(?:this|that|it|both|these experiences?|the case|this case|those years|that period)\s+(?:taught|showed|has shown|have shown|made) me\b|\bI (?:learned|realized) that\b"
LIST_OF_THREE = r"[^,.;:\n]{1,45}, [^,.;:\n]{1,45}, (?:and|or) [^,.;:\n]{1,45}"

INVISIBLE = {
    "\u200b": "ZERO WIDTH SPACE",
    "\u200c": "ZERO WIDTH NON-JOINER",
    "\u200d": "ZERO WIDTH JOINER",
    "\u2060": "WORD JOINER",
    "\ufeff": "ZERO WIDTH NO-BREAK SPACE/BOM",
    "\u202a": "LEFT-TO-RIGHT EMBEDDING",
    "\u202b": "RIGHT-TO-LEFT EMBEDDING",
    "\u202d": "LEFT-TO-RIGHT OVERRIDE",
    "\u202e": "RIGHT-TO-LEFT OVERRIDE",
    "\u2066": "LEFT-TO-RIGHT ISOLATE",
    "\u2067": "RIGHT-TO-LEFT ISOLATE",
    "\u2068": "FIRST STRONG ISOLATE",
    "\u2069": "POP DIRECTIONAL ISOLATE",
}


def words(text: str) -> list[str]:
    return re.findall(r"[A-Za-z]+(?:['’-][A-Za-z]+)*|\d+(?:\.\d+)?", text)


def sentences(text: str) -> list[str]:
    body_lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if re.match(r"^#+\s+", stripped):
            continue
        if re.match(r"^(?:Status|From|To|Cc|Bcc|Subject|Attachments?):", stripped, re.I):
            continue
        stripped = re.sub(r"^(?:[-*+]\s+|\d+[.)]\s+)", "", stripped)
        body_lines.append(stripped)
    compact = "\n".join(body_lines)
    return [
        s.strip()
        for s in re.split(r'(?<=[.!?])\s+|\n(?=[A-Z0-9"\'])', compact)
        if words(s)
    ]


def paragraphs(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n", text) if words(p)]


def coefficient_of_variation(values: list[int]) -> float | None:
    if not values:
        return None
    mean = sum(values) / len(values)
    if mean == 0:
        return None
    variance = sum((x - mean) ** 2 for x in values) / len(values)
    return math.sqrt(variance) / mean


# Read-only comparison. Keep code and links whole so digits in a URL or a
# command don't turn into extra measurements. Quotes can also contain facts.
DETAILS = re.compile(
    r"(?P<code>^[ \t]*(?P<fence>`{3,}|~{3,})[^\n]*\n[\s\S]*?^[ \t]*(?P=fence)[ \t]*$|`[^`\n]+`)"
    r"|(?P<url>https?://[^\s<>\"\u3002\uff0c]+)"
    r"|(?P<date>\d{4}[-/]\d{1,2}[-/]\d{1,2})(?!\d)"
    r"|(?P<number>(?<![A-Za-z0-9_])[-+−]?\d+(?:,\d{3})*(?:\.\d+)*"
    r"(?:[ \t]*(?:%|[KMGT]i?B(?![A-Za-z])|(?:ms|seconds?|minutes?|hours?|days?|weeks?)\b))?)",
    re.M,
)
QUOTES = re.compile(r'"([^"\n]+)"|“([^”\n]+)”|「([^」\n]+)」')
REACTION = re.compile(r"^\s*(?:ha(?:ha)+|lol+|lmao|rofl|my bad)\b", re.I)


def casual_prose(text: str) -> str:
    """Leave line numbers intact for every casual style check."""
    def mask(m):
        if m.lastgroup in ("code", "url"):
            return re.sub(r"[^\n]", " ", m.group())
        return m.group()

    return re.sub(r"(?m)^[ \t]*>.*$", "", DETAILS.sub(mask, text))


def details(text: str) -> Counter:
    found = Counter()
    for m in DETAILS.finditer(text):
        value = m.group()
        if m.lastgroup == "url":
            value = value.rstrip(".,;:!?")
            while value.endswith(")") and value.count(")") > value.count("("):
                value = value[:-1]
        elif m.lastgroup == "number":
            value = re.sub(r"[ \t]+", "", value)
        found[m.lastgroup, value] += 1
    for m in QUOTES.finditer(text):
        found["quote", next(x for x in m.groups() if x)] += 1
    return found


def count_labels(text: str) -> dict[str, Counter]:
    """Check adjacent English labels only. Never infer a translation."""
    prose = casual_prose(text)
    labels = {}
    for match in DETAILS.finditer(prose):
        if match.lastgroup != "number" or not match.group().isdigit():
            continue
        following = re.match(r"[ \t]+([A-Za-z]+(?:-[A-Za-z]+)*)\b", prose[match.end():])
        if following:
            label = following[1].lower()
            if label not in {"and", "or", "in", "of", "to", "on", "at", "for", "by", "from"}:
                labels.setdefault(match.group(), Counter())[label] += 1
    return labels


# Short English replies often depend on context supplied by the parent.
# Compare only like-language drafts. The patterns ask a reviewer to check
# a change, never to insert a particular word or make a claim stronger.
FIRST_PERSON = re.compile(r"\b(?:i|me|my|mine|myself)\b", re.I)
CLAIM_CUES = {
    "possibility": r"\b(?:can|could|may|might|possibly|perhaps|probably|maybe|i guess|i think|afaik|iirc)\b",
    "scope": r"\b(?:all|always|every|only|sometimes|usually|some|most|none)\b",
}
# Keep the list of contractions explicit. A suffix alone would match "agent".
CLAIM_CUES["negation"] = (
    r"\b(?:no|not|never|without|cannot)\b|"
    r"\b(?:is|are|was|were|do|does|did|ca|could|wo|would|should|have|has|had|must)n['’]?t\b"
)


def check_reply(source: str, draft: str, genre: str) -> list[dict]:
    before, after = casual_prose(source).strip(), casual_prose(draft).strip()
    if before == after or not words(before) or not words(after):
        return []
    # A Cantonese sentence can contain several English product names.
    if re.search(r"[\u3400-\u9fff]", before + after):
        return []
    hits = []
    # "my bad" is an opening reaction, not evidence of personal experience.
    had_self = bool(FIRST_PERSON.search(re.sub(r"\bmy bad\b", "", before, flags=re.I)))
    has_self = bool(FIRST_PERSON.search(re.sub(r"\bmy bad\b", "", after, flags=re.I)))
    if had_self != has_self:
        hits.append({"signal": "check_personal_claim",
                     "change": "added" if has_self else "removed"})
    n, m = len(words(before)), len(words(after))
    if genre == "chat" and n <= 12 and m >= max(18, 3 * n):
        hits.append({"signal": "short_reply_expanded", "before": n, "after": m})

    # Anchor a comparison to one short reply or a unique, unchanged quantity.
    # Keep nearby evidence so a reviewer can tell which sentence changed.
    def anchored(prose):
        anchors = {}
        for part in re.split(r"(?<=[.!?])\s+|\n+", prose):
            for m in DETAILS.finditer(part):
                if m.lastgroup == "number":
                    key = re.sub(r"\s+", "", m.group())
                    anchors[key] = None if key in anchors else part
        return anchors

    old, new = anchored(before), anchored(after)
    candidates = [(k, v, new[k]) for k, v in old.items() if v and new.get(k)]
    if not candidates and genre == "chat" and max(n, m) <= 40:
        candidates.append(("", before, after))
    seen = set()
    def terms(pattern, line):
        return {m[0].lower().replace("’", "'") for m in re.finditer(pattern, line, re.I)}

    for anchor, left, right in candidates:
        if left == right or (left, right) in seen:
            continue
        seen.add((left, right))
        changes = []
        for label, pattern in CLAIM_CUES.items():
            if terms(pattern, left) != terms(pattern, right):
                changes.append(label)
        if changes:
            hits.append({"signal": "check_claim_wording", "anchor": anchor,
                         "check": changes, "before": left[:160], "after": right[:160]})
    return hits


def compare_drafts(source: str, text: str, genre: str) -> list[dict]:
    """Surface concrete changes for review, without deciding which are correct."""
    hits = []
    before, after = details(source), details(text)
    for change, diff in (("removed", before - after), ("added", after - before)):
        for (kind, value), count in diff.items():
            hits.append({"signal": "detail_" + change, "kind": kind,
                         "value": value[:160], "count": count})
    old_labels, new_labels = count_labels(source), count_labels(text)
    for number, old in old_labels.items():
        new = new_labels.get(number)
        if new and old != new and sum(old.values()) == sum(new.values()):
            hits.append({"signal": "count_label_changed", "number": number,
                         "before": sorted(old.elements()), "after": sorted(new.elements())})
    if genre in ("chat", "casual-post"):
        hits.extend(check_reply(source, text, genre))
        reaction = REACTION.match(casual_prose(text))
        original = REACTION.match(casual_prose(source))
        if reaction and (not original or original[0].strip().lower() != reaction[0].strip().lower()):
            hits.append({"signal": "added_reaction", "phrase": reaction.group().strip()})
    return hits


def casual_findings(text: str, genre: str) -> list[dict]:
    """Flag conventional filler in prose. Leave natural fragments alone."""
    checks = {
        "chat": {
            "chat_preamble": r"^(?:just a quick update|i (?:just )?wanted to let you know)\b",
            "chat_stock_signoff": r"^please let me know if you have any questions\b",
        },
        "casual-post": {
            "post_launch_copy": r"\bi(?:['’]m| am) (?:thrilled|excited|delighted) to (?:announce|unveil|introduce)\b",
            "post_engagement_prompt": r"\b(?:let me know (?:your thoughts|what you think) in the comments|drop (?:a comment|your thoughts) below)\b",
        },
    }
    rules = checks.get(genre, {})
    if rules:
        rules["staged_aside"] = r"^(?:here['’]s the (?:kicker|twist)|let that sink in)\b"
    if not rules:
        return []
    hits = []
    # A final "Overall, ..." can be a new fact. Check for a redundant
    # closing summary without penalizing phrases like "overall memory use".
    closer = re.search(
        r"(?:^|[.!?]\s+|\n)(overall,|in summary,|in conclusion,|i hope this helps\b)"
        r"[^.!?\n]*[.!?]*\s*\Z", text, re.I)
    if closer and text[:closer.start(1)].strip():
        hits.append({"signal": "check_recap", "line": text.count("\n", 0, closer.start(1)) + 1,
                     "phrase": closer[1]})
    for n, line in enumerate(text.splitlines(), 1):
        prose = line.strip()
        for signal, pattern in rules.items():
            match = re.search(pattern, prose, re.I)
            if match:
                hits.append({"signal": signal, "line": n, "phrase": match.group()})
    return hits


def audit(text: str, genre: str, *, source: str | None = None, keep=(), opening=None) -> dict:
    raw = text
    if genre in ("chat", "casual-post"):
        text = casual_prose(raw)
    token_list = words(text)
    sentence_list = sentences(text)
    paragraph_list = paragraphs(text)
    sentence_lengths = [len(words(s)) for s in sentence_list]
    paragraph_lengths = [len(words(p)) for p in paragraph_list]
    findings = casual_findings(text, genre)
    if source is None and genre in ("chat", "casual-post") and REACTION.match(text):
        findings.append({"signal": "check_opening_reaction", "phrase": REACTION.match(text)[0].strip()})
    if source is not None:
        findings.extend(compare_drafts(source, raw, genre))
    if opening and not raw.lstrip().startswith(opening):
        findings.append({"signal": "opening_changed", "expected": opening})
    for phrase in dict.fromkeys(keep):
        if phrase not in raw:
            findings.append({"signal": "missing_exact_text", "phrase": phrase})

    for category, expressions in PATTERNS.items():
        matches = []
        for expression in expressions:
            matches.extend(m.group(0) for m in re.finditer(expression, text, re.I | re.S))
        if matches:
            findings.append({
                "signal": category,
                "count": len(matches),
                "examples": matches[:5],
            })

    def sentence_of(pos: int) -> str:
        start = max(text.rfind(".", 0, pos), text.rfind("\n", 0, pos)) + 1
        end = text.find(".", pos)
        return text[start:end + 1 if end != -1 else len(text)].strip()[:240]

    vocab_hits = []
    for word in EXPERT_AI_VOCAB:
        for m in re.finditer(r"\b%s\b" % re.escape(word), text, re.I):
            vocab_hits.append({"word": word, "sentence": sentence_of(m.start())})
    for expression in EXPERT_AI_PHRASES:
        for m in re.finditer(expression, text, re.I | re.S):
            vocab_hits.append({"word": m.group(0), "sentence": sentence_of(m.start())})
    if vocab_hits:
        findings.append({"signal": "expert_ai_vocabulary_acl2025", "count": len(vocab_hits), "items": vocab_hits})

    lessons = [sentence_of(m.start()) for m in re.finditer(LESSON_SENTENCE, text, re.I)]
    if len(lessons) >= 2:
        findings.append({"signal": "repeated_lesson_sentences", "count": len(lessons), "items": lessons})

    triples = [m.group(0) for m in re.finditer(LIST_OF_THREE, text)]
    if triples:
        findings.append({"signal": "lists_of_three", "count": len(triples), "items": triples})

    long_sentences = [
        {"words": len(words(sentence)), "text": sentence[:240]}
        for sentence in sentence_list
        if len(words(sentence)) > 38
    ]
    if long_sentences:
        findings.append({"signal": "long_sentence_over_38_words", "items": long_sentences})

    sent_cv = coefficient_of_variation(sentence_lengths)
    if len(sentence_lengths) >= 8 and sent_cv is not None and sent_cv < 0.23:
        findings.append({
            "signal": "uniform_sentence_rhythm",
            "coefficient_of_variation": round(sent_cv, 3),
        })

    starts = []
    for sentence in sentence_list:
        first = words(sentence)
        starts.append(" ".join(w.lower() for w in first[:2]))
    repeated_runs = []
    for index in range(len(starts) - 2):
        if starts[index] and len(set(starts[index:index + 3])) == 1:
            repeated_runs.append({"start": starts[index], "sentences": [index + 1, index + 2, index + 3]})
    if repeated_runs:
        findings.append({"signal": "three_consecutive_sentence_starts", "items": repeated_runs})

    para_cv = coefficient_of_variation(paragraph_lengths)
    if len(paragraph_lengths) >= 5 and para_cv is not None and para_cv < 0.18:
        findings.append({
            "signal": "overly_even_paragraph_lengths",
            "coefficient_of_variation": round(para_cv, 3),
        })

    unicode_hits = []
    for char, name in INVISIBLE.items():
        positions = [i for i, value in enumerate(raw) if value == char]
        if positions:
            unicode_hits.append({"character": name, "count": len(positions), "positions": positions[:20]})
    if unicode_hits:
        findings.append({"signal": "invisible_or_directional_unicode", "items": unicode_hits})

    punctuation = {
        "em_dash": text.count("—"),
        "en_dash": text.count("–"),
        "curly_double_quotes": text.count("“") + text.count("”"),
        "curly_single_quotes": text.count("‘") + text.count("’"),
    }

    if genre == "inquiry-email":
        if not re.search(r"\bI\b", text):
            findings.append({"signal": "inquiry_missing_first_person"})
        if "?" not in text:
            findings.append({"signal": "inquiry_missing_direct_question"})

    return {
        "tool": "humanizer observable-style audit",
        "disclaimer": "This is not an AI detector and produces no AI probability.",
        "genre": genre,
        "sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
        "metrics": {
            "characters": len(raw),
            "words": len(token_list),
            "sentences": len(sentence_list),
            "paragraphs": len(paragraph_list),
            "sentence_words_min": min(sentence_lengths) if sentence_lengths else 0,
            "sentence_words_max": max(sentence_lengths) if sentence_lengths else 0,
            "sentence_words_mean": round(sum(sentence_lengths) / len(sentence_lengths), 2) if sentence_lengths else 0,
            "sentence_length_cv": round(sent_cv, 3) if sent_cv is not None else None,
            "paragraph_length_cv": round(para_cv, 3) if para_cv is not None else None,
            **punctuation,
        },
        "findings": findings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", nargs="?", help="UTF-8 text/Markdown file; omit to read stdin")
    parser.add_argument(
        "--genre",
        choices=["inquiry-email", "personal-email", "application-essay", "general", "chat", "casual-post"],
        default="general",
    )
    parser.add_argument("--source", type=Path, help="compare with a UTF-8 source draft")
    parser.add_argument("--opening", help="check the exact first words after leading whitespace")
    parser.add_argument("--keep", action="append", default=[], metavar="TEXT",
                        help="check for this exact substring (repeatable)")
    parser.add_argument("--json", action="store_true", help="emit JSON")
    args = parser.parse_args()

    if args.path:
        text = Path(args.path).read_text(encoding="utf-8")
    else:
        text = sys.stdin.read()

    source = args.source.read_text(encoding="utf-8") if args.source else None
    result = audit(text, args.genre, source=source, keep=args.keep, opening=args.opening)
    if source is not None:
        result["source_sha256"] = hashlib.sha256(source.encode("utf-8")).hexdigest()
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("Humanizer observable-style audit — not an AI detector")
        print(f"SHA-256: {result['sha256']}")
        if source is not None:
            print(f"Source SHA-256: {result['source_sha256']}")
        for key, value in result["metrics"].items():
            print(f"{key}: {value}")
        print("Findings:")
        if not result["findings"]:
            print("- none")
        for finding in result["findings"]:
            print(f"- {finding['signal']}: {json.dumps(finding, ensure_ascii=False)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
