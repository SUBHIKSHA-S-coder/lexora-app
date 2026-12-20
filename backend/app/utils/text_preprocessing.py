"""
app/utils/text_preprocessing.py
Text cleaning for the classifier: normalise -> tokenise -> drop stopwords -> lemmatise.

Two lemmatiser modes, saved with the model so training and prediction always match:
  "spacy"  - spaCy en_core_web_sm lemmas (python -m spacy download en_core_web_sm)
  "simple" - small suffix-stripping lemmatiser, no downloads needed
"""
import re
from functools import lru_cache

_TOKEN = re.compile(r"[a-z][a-z\-]+")
_STOP = set("""a about above after again against all am an and any are as at be because been before being below
between both but by can did do does doing down during each few for from further had has have having he her here
hers herself him himself his how i if in into is it its itself just me more most my myself nor now of off on once
only or other our ours ourselves out over own same she should so some such than that the their theirs them
themselves then there these they this those through to too under until up very was we were what when where which
while who whom why will with you your yours yourself yourselves""".split())
# words that carry class signal even though they look like stopwords
_STOP -= {"no", "not", "due", "per", "above", "below", "between"}


@lru_cache(maxsize=1)
def get_nlp():
    """Shared spaCy pipeline (NER + lemmatiser) or None if spaCy / the model is missing."""
    import importlib.util
    if importlib.util.find_spec("en_core_web_sm") is None:
        # the model is not installed (the default on a laptop: it is an optional download), so the result would be
        # None anyway; checking first avoids importing spaCy itself, which takes many seconds on Windows
        return None
    try:
        import spacy
        return spacy.load("en_core_web_sm", disable=["parser"])
    except Exception:          # ImportError or OSError (model not downloaded)
        return None


def spacy_available() -> bool:
    return get_nlp() is not None


def normalise(text: str) -> str:
    text = (text or "").lower()
    text = re.sub(r"\S+@\S+", " emailaddr ", text)
    text = re.sub(r"(rs\.?|inr|₹)\s*[\d,]+(\.\d+)?", " amountinr ", text)
    text = re.sub(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b", " datetoken ", text)
    text = re.sub(r"\d+", " ", text)
    return text


def _simple_lemma(w: str) -> str:
    for suf, rep in (("ies", "y"), ("sses", "ss"), ("ing", ""), ("ed", ""), ("s", "")):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            return w[: -len(suf)] + rep
    return w


def clean_text(text: str, lemmatizer: str = "simple") -> str:
    norm = normalise(text)
    if lemmatizer == "spacy" and spacy_available():
        nlp = get_nlp()
        with nlp.select_pipes(enable=["tok2vec", "tagger", "attribute_ruler", "lemmatizer"]):
            doc = nlp(norm[:100000])
        toks = [t.lemma_ for t in doc if t.is_alpha and len(t) > 1 and t.lower_ not in _STOP]
        return " ".join(toks)
    return " ".join(_simple_lemma(t) for t in _TOKEN.findall(norm) if t not in _STOP and len(t) > 1)
