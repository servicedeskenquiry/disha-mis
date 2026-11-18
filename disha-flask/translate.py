"""
Automatic translation of report text (client review 18.11.2026, point 3).

When the user switches the system language, the report page asks the
server for the report's text in that language. Each report is translated
once per language and the result is saved on the report (column
`translations`), so the translation service is only used again after the
report is edited.

Set ONE of these in Render › Environment:
  GOOGLE_TRANSLATE_API_KEY   Google Cloud Translation (Basic / v2) key
  AZURE_TRANSLATOR_KEY       Microsoft Translator key, plus
  AZURE_TRANSLATOR_REGION    its region, e.g. centralindia
Without a key the feature is off and report text stays as it was typed.
"""
import hashlib
import json
import logging
import os
import urllib.error
import urllib.request

log = logging.getLogger("disha.translate")

GOOGLE_KEY = os.environ.get("GOOGLE_TRANSLATE_API_KEY", "").strip()
AZURE_KEY = os.environ.get("AZURE_TRANSLATOR_KEY", "").strip()
AZURE_REGION = os.environ.get("AZURE_TRANSLATOR_REGION", "").strip()
PROVIDER = "google" if GOOGLE_KEY else ("azure" if AZURE_KEY else "")
ENABLED = bool(PROVIDER)

LANGS = {"en": "English", "bn": "Bengali", "hi": "Hindi"}
CHUNK = 4500          # characters per piece sent to the service
TIMEOUT = 20          # seconds


class TranslateError(Exception):
    pass


def report_texts(r, activity_fields):
    """The free text of a report, by key: venue, description, remarks,
    the activity format's text boxes, and comments. Fixed choices
    (drop-downs) are translated by the page itself."""
    out = {}
    for k in ("location", "description", "remarks"):
        if (r.get(k) or "").strip():
            out[k] = r[k]
    details = r.get("details") or {}
    for fd in activity_fields:
        v = details.get(fd["key"])
        if fd["type"] in ("text", "textarea") and isinstance(v, str) and v.strip():
            out["d_" + fd["key"]] = v
    for i, c in enumerate(r.get("comments") or []):
        if (c.get("text") or "").strip():
            out[f"c{i}"] = c["text"]
    return out


def fingerprint(texts):
    return hashlib.sha1(json.dumps(texts, sort_keys=True, ensure_ascii=False)
                        .encode("utf-8")).hexdigest()[:16]


def _pieces(text):
    """Split long text on line breaks so each piece fits one request."""
    if len(text) <= CHUNK:
        return [text]
    out, cur = [], ""
    for line in text.split("\n"):
        while len(line) > CHUNK:
            out.append(line[:CHUNK])
            line = line[CHUNK:]
        if len(cur) + len(line) + 1 > CHUNK:
            out.append(cur)
            cur = line
        else:
            cur = f"{cur}\n{line}" if cur else line
    out.append(cur)
    return out


def _post(url, body, headers):
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
            return json.loads(res.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:300]
        log.error("Translation service error %s: %s", e.code, detail)
        raise TranslateError(f"The translation service refused the request ({e.code}).")
    except Exception as e:
        log.exception("Translation service not reachable")
        raise TranslateError(f"The translation service could not be reached: {e}")


def _translate_list(texts, target):
    """[text] → ([translated], [detected source language])."""
    if PROVIDER == "google":
        url = ("https://translation.googleapis.com/language/translate/v2?key="
               + urllib.request.quote(GOOGLE_KEY))
        out, langs = [], []
        for i in range(0, len(texts), 100):
            data = _post(url, {"q": texts[i:i + 100], "target": target, "format": "text"}, {})
            for t in (data.get("data") or {}).get("translations") or []:
                out.append(t.get("translatedText", ""))
                langs.append(t.get("detectedSourceLanguage", ""))
        return out, langs
    if PROVIDER == "azure":
        url = ("https://api.cognitive.microsofttranslator.com/translate?api-version=3.0&to="
               + target)
        headers = {"Ocp-Apim-Subscription-Key": AZURE_KEY}
        if AZURE_REGION:
            headers["Ocp-Apim-Subscription-Region"] = AZURE_REGION
        out, langs = [], []
        for i in range(0, len(texts), 50):
            data = _post(url, [{"Text": t} for t in texts[i:i + 50]], headers)
            for item in data:
                out.append(((item.get("translations") or [{}])[0]).get("text", ""))
                langs.append((item.get("detectedLanguage") or {}).get("language", ""))
        return out, langs
    raise TranslateError("Automatic translation is not set up.")


def translate(texts, target):
    """{key: text} → ({key: translated text}, main source language)."""
    if target not in LANGS:
        raise TranslateError("Unknown language.")
    keys, pieces, owner = list(texts), [], []
    for k in keys:
        for p in _pieces(texts[k]):
            pieces.append(p)
            owner.append(k)
    if not pieces:
        return {}, ""
    done, langs = _translate_list(pieces, target)
    if len(done) != len(pieces):
        raise TranslateError("The translation service gave an incomplete answer.")
    out = {}
    for k, t in zip(owner, done):
        out[k] = f"{out[k]}\n{t}" if k in out else t
    # Language of the longest piece = the language the report was written in
    best = max(range(len(pieces)), key=lambda i: len(pieces[i]))
    source = (langs[best] or "").split("-")[0]
    return out, source
