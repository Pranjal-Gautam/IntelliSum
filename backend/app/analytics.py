"""Lightweight, dependency-free summary analytics.

Sentiment scores use a small lexicon heuristic, not a trained classifier. The API labels
this explicitly so values are treated as indicative rather than objective truth.
"""
from collections import Counter
import math
import re

STOP_WORDS = set("""
a an the and or but if then than so because as at by for from in into of off on onto to up with within without about above after again against all am are as be been before being below between both can could did do does doing down during each few further had has have having he her here hers herself him himself his how i if it its itself just me more most my myself no nor not now off once only other our ours ourselves out over own same she should some such than that their theirs them themselves then there these they this those through too under until very was we were what when where which while who whom why will with you your yours yourself yourselves is isn't aren't wasn't weren't don't doesn't didn't won't wouldn't couldn't shouldn't may might must shall we're i've we're they've i've we've""".split())

POSITIVE = set("""able achieve advantage amazing benefit beneficial best better breakthrough clear confidence confident effective efficient encourage encouraging excellent exciting fair favorable gain good great improve improved improvement innovative insight inspire inspiring leading meaningful opportunity optimistic outperform positive progress promising reliable remarkable robust success successful strong strengthen strengths supportive supports useful valuable win wonderful""".split())
NEGATIVE = set("""adverse alarming bad fail failed failing failure flawed harm harmful issue limitation limited loss lose losing negative problem poor risk risky setback severe shortage slow worse worst weak weakness concern concerns difficult difficulty doubt error expensive inaccurate ineffective insufficient misleading obstacle obstacles negative threat uncertain uncertainty unfavorable unfortunate unfortunately""".split())
NEGATORS = {"not", "no", "never", "neither", "hardly", "without", "isn't", "wasn't", "doesn't", "didn't", "cannot", "can't", "won't"}
INTENSIFIERS = {"very": 1.4, "highly": 1.5, "extremely": 1.8, "slightly": 0.6, "somewhat": 0.75, "really": 1.25}
TOKEN_RE = re.compile(r"[\w]+(?:['’-][\w]+)*", re.UNICODE)
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+|\n{2,}")

def _tokens(text: str) -> list[str]:
    return [t.lower().replace("’", "'") for t in TOKEN_RE.findall(text)]

def _content_tokens(text: str) -> list[str]:
    return [t for t in _tokens(text) if len(t) > 2 and t not in STOP_WORDS and not t.isdigit()]

def analyze_summary(text: str) -> dict:
    text = (text or "").strip()
    words = _tokens(text)
    sentences = [s.strip() for s in SENTENCE_RE.split(text) if s.strip()]
    if text and not sentences:
        sentences = [text]

    word_count = len(words)
    unique_count = len(set(words))
    sentence_lengths = [len(_tokens(s)) for s in sentences]
    metrics = {
        "word_count": word_count,
        "sentence_count": len(sentences),
        "character_count": len(text),
        "reading_time_minutes": max(1, math.ceil(word_count / 200)) if word_count else 0,
        "average_sentence_words": round(sum(sentence_lengths) / len(sentence_lengths), 1) if sentence_lengths else 0,
        "unique_words": unique_count,
        "lexical_diversity_percent": round((unique_count / word_count) * 100, 1) if word_count else 0,
        "paragraph_count": len([p for p in re.split(r"\n\s*\n", text) if p.strip()]),
    }

    # Sentence-level lexicon analysis, with basic negation and intensity handling.
    sentence_scores = []
    for sentence in sentences:
        toks = _tokens(sentence)
        score = 0.0
        hits = 0
        for idx, token in enumerate(toks):
            value = 1.0 if token in POSITIVE else (-1.0 if token in NEGATIVE else 0.0)
            if not value:
                continue
            hits += 1
            modifier = 1.0
            if idx > 0:
                modifier *= INTENSIFIERS.get(toks[idx - 1], 1.0)
            if any(t in NEGATORS for t in toks[max(0, idx - 3):idx]):
                modifier *= -1.0
            score += value * modifier
        normalized = score / math.sqrt(score * score + 15) if score else 0.0
        label = "positive" if normalized >= 0.05 else ("negative" if normalized <= -0.05 else "neutral")
        sentence_scores.append({"label": label, "score": normalized, "hits": hits})

    counts = Counter(item["label"] for item in sentence_scores)
    total_sentences = len(sentence_scores)
    distribution = {key: round((counts.get(key, 0) / total_sentences) * 100, 1) if total_sentences else 0 for key in ("positive", "neutral", "negative")}
    raw_score = sum(item["score"] for item in sentence_scores) / total_sentences if total_sentences else 0.0
    label = "Positive" if raw_score >= 0.05 else ("Negative" if raw_score <= -0.05 else "Neutral")
    sentiment = {
        "label": label,
        "score": round(raw_score, 3),
        "score_percent": round(raw_score * 100, 1),
        "positive_sentences": counts.get("positive", 0),
        "neutral_sentences": counts.get("neutral", 0),
        "negative_sentences": counts.get("negative", 0),
        "distribution": distribution,
        "method": "Lexicon-based heuristic",
        "note": "Indicative English-word scoring; sarcasm, context, and most non-English text may be misclassified.",
    }

    words_counter = Counter(_content_tokens(text))
    keywords = [{"term": term, "count": count} for term, count in words_counter.most_common(12)]

    # Count compact 2–3 word phrases, ignoring phrases that start/end in stop words.
    phrases = Counter()
    for sentence in sentences:
        toks = _tokens(sentence)
        for n in (2, 3):
            for i in range(max(0, len(toks) - n + 1)):
                gram = toks[i:i+n]
                if gram[0] in STOP_WORDS or gram[-1] in STOP_WORDS:
                    continue
                content_count = sum(1 for token in gram if token not in STOP_WORDS and len(token) > 2)
                if content_count >= 2 and not any(token.isdigit() for token in gram):
                    phrase = " ".join(gram)
                    phrases[phrase] += 1
    keyphrases = [{"phrase": phrase, "count": count} for phrase, count in phrases.most_common(10)]

    return {"metrics": metrics, "sentiment": sentiment, "keywords": keywords, "keyphrases": keyphrases}
