"""
Turn OCR lines into the name and the SR-code using a school's ID template
(reuse_project/registration_config.py). An untuned template still works: anything that
cannot be found is left out, and the person types it.
"""
import re
from dataclasses import dataclass, field

from ..logic.names import NO_COMMA, parse_name

LABELLED = 1.0  # the value followed its printed label
PATTERN = 0.8   # the value matched the template's pattern
GUESSED = 0.6   # the value was picked by how it looks

SEPARATORS = r"\s*(?:no\.?|number|#)?\s*[:\-–.]*\s*"
PROGRAM_RE = re.compile(r"^(?:bachelor|master|doctor|associate|diploma)\b|^(?:b\.?s\.?|a\.?b\.?|b\.?a\.?|m\.?s\.?|m\.?a\.?)\s+[A-Za-z]", re.I)
URL_RE = re.compile(r"www\.|https?:|\.edu\b|\.com\b|\.ph\b", re.I)
NAME_LINE_RE = re.compile(r"^[^\W\d_](?:[^\W\d_]|[ .,'\-])*$")  # letters and name punctuation only
COMMA_NAME_RE = re.compile(r"^[^\d,]{2,},\s*[^\d,]{2,}$")


@dataclass
class Extraction:
    fields: dict = field(default_factory=dict)  # name -> {"value": str, "confidence": float}
    raw_name: str = ""
    name_format: str = ""
    name_low_confidence: bool = False

    def put(self, name, value, confidence):
        value = str(value or "").strip()
        if value and name not in self.fields:
            self.fields[name] = {"value": value, "confidence": round(min(1.0, confidence), 2)}


def _labelled(lines, labels):
    """
    Find a line that starts with a label: "LABEL: value", or the label alone with its value on
    the next line. Returns (value, confidence, index of the value's line) or None.
    """
    for label in sorted(labels, key=len, reverse=True):
        pattern = re.compile(rf"^\W*{re.escape(label)}(?![A-Za-z]){SEPARATORS}(.*)$", re.I)
        for i, line in enumerate(lines):
            match = pattern.match(line.text.strip())
            if not match:
                continue
            value = match.group(1).strip()
            if value.lower().startswith("of "):  # "College of Engineering": the label word is part of the value
                return line.text.strip(), line.confidence, i
            if value:
                return value, line.confidence, i
            if i + 1 < len(lines):
                return lines[i + 1].text.strip(), min(line.confidence, lines[i + 1].confidence), i + 1
    return None


def _squash(text):
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _is_noise(text, noise):
    """
    A web address, or the school's header text. A piece of a header counts too, so a header
    split over two lines is caught. shortcut: a misspelled header is not caught (the name
    guess still skips it when a comma name exists), add fuzzy matching if real cards need it.
    """
    squashed = _squash(text)
    if URL_RE.search(text):
        return True
    # 8+ letters for a piece, so a short name such as "Tan" is never taken for part of "Batangas".
    return any(phrase in squashed or (len(squashed) >= 8 and squashed in phrase) for phrase in noise)


def _name_like(line, template, words):
    """Letters only, a few words, and not a label, a program, a college or an ignored word such as STUDENT."""
    ignore = tuple(phrase.lower() for phrase in template.get("ignore", ()))
    labels = tuple(label for group in template["labels"].values() for label in group)
    text, low = line.text.strip(), line.text.lower()
    if not NAME_LINE_RE.match(text) or len(text.split()) not in words:
        return False
    if any(phrase in low for phrase in ignore) or any(re.search(rf"(?<![a-z]){re.escape(label)}(?![a-z])", low) for label in labels):
        return False
    return not (PROGRAM_RE.match(text) or low.startswith("college of"))


def _surname_below(lines, i, used, template):
    """
    BSU cards print the given names on one line and the surname on the line right under it.
    Returns that line's text, or "" when there is no such line (a comma name never has one).
    """
    if i + 1 >= len(lines) or i + 1 in used or "," in lines[i].text:
        return ""
    above, below = lines[i], lines[i + 1]
    close = below.box[1] - above.box[3] <= 1.5 * above.height  # a line far below is something else
    return below.text.strip() if close and _name_like(below, template, range(1, 4)) else ""


def _find_name(lines, used, template):
    """The line that looks most like a person's name: a comma line first, else the tallest print."""
    candidates = [(i, line) for i, line in enumerate(lines) if i not in used and _name_like(line, template, range(2, 7))]
    with_comma = [(i, line) for i, line in candidates if COMMA_NAME_RE.match(line.text.strip())]
    if with_comma:
        i, line = with_comma[0]
        return line.text.strip(), line.confidence * PATTERN, i
    if not candidates:
        return None
    i, line = max(candidates, key=lambda item: item[1].height)
    return line.text.strip(), line.confidence * GUESSED, i


def map_fields(lines, template):
    noise = tuple(_squash(phrase) for phrase in template.get("noise", ()))
    lines = [line for line in lines if line.text.strip() and not _is_noise(line.text, noise)]
    out, used = Extraction(), set()
    found = {}
    for key, labels in template["labels"].items():
        hit = _labelled(lines, labels)
        if hit:
            found[key] = hit
            used.add(hit[2])

    # School ID number: the labelled value, narrowed to the template's pattern when it fits.
    pattern = re.compile(template["student_id_pattern"]) if template.get("student_id_pattern") else None
    if "student_id_number" in found:
        value, confidence, _ = found["student_id_number"]
        match = pattern.search(value) if pattern else None
        out.put("student_id_number", match.group(0) if match else value.split()[0], confidence * LABELLED)
    elif pattern:
        for i, line in enumerate(lines):
            match = pattern.search(line.text)
            if match:
                out.put("student_id_number", match.group(0), line.confidence * PATTERN)
                used.add(i)
                break

    # Name: labelled, else the most name-like line. A surname line ending in a comma takes the next line too.
    name = found.get("name") or _find_name(lines, used, template)
    if name:
        raw, confidence, i = name
        if raw.endswith(",") and i + 1 < len(lines):
            raw = f"{raw} {lines[i + 1].text.strip()}"
        surname = "" if raw.endswith(",") else _surname_below(lines, i, used, template)
        if surname:
            confidence = min(lines[i].confidence, lines[i + 1].confidence) * PATTERN  # the layout itself is the evidence
        parsed = parse_name(raw, template.get("name_format", "auto"), ocr_confidence=confidence, surname_line=surname)
        out.raw_name = f"{raw} {surname}".strip()
        out.name_format, out.name_low_confidence = parsed.format, parsed.low_confidence
        for part, value in parsed.parts.items():
            out.put(part, value, parsed.confidence[part])
    else:
        out.name_format = NO_COMMA

    return out
