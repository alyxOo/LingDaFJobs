"""Doppelte Anzeigen erkennen und bündeln.

Dieselbe Stelle taucht oft mehrfach auf: bei Indeed, bei der Arbeitsagentur
und auf der Hochschulseite, oder als eine Anzeige für mehrere Orte. Zwei Anzeigen
gelten als dieselbe Stelle, wenn

- der Titel nach dem Vereinheitlichen gleich ist (ohne „(m/w/d)“, Gender-Endungen,
  Satzzeichen und Füllwörter) und
- der Arbeitgeber passt (die ersten beiden Wörter ohne Rechtsform gleich) oder
- bei fehlendem Arbeitgeber der Ort gleich ist.

Aus jeder Gruppe bleibt eine Anzeige übrig. Bevorzugt wird die Quelle, die am
nächsten am Arbeitgeber ist (Goethe-Institut, DAAD, Hochschulseiten vor
Arbeitsagentur, KULTweet und Indeed). Fehlende Angaben wie Gehalt oder
Arbeitgeber werden aus den anderen ergänzt, die übrigen Fundstellen und Orte
stehen in Stelle.weitere.
"""
from __future__ import annotations

import re

from .model import Job

FILLER_WORDS = {"m", "w", "d", "f", "x", "div", "und", "oder", "für", "fuer", "der", "die", "das", "den", "dem", "des",
                "ein", "eine", "einen", "in", "im", "am", "an", "als", "mit", "zum", "zur", "a", "the", "of", "for",
                "and", "or", "to", "at", "h", "all", "genders", "gender", "mwd", "wmd", "dmw", "mfd", "fmd", "mfx",
                "vollzeit", "teilzeit", "full", "time", "part", "befristet", "unbefristet"}
LEGAL_FORM = re.compile(r"\b(gmbh|ggmbh|mbh|ag|kg|e\s?v|ev|ug|gbr|ltd|limited|inc|llc|plc|sa|sl|s\s?l|srl|bv|b\s?v|"
                        r"co|kgaa|se|stiftung|the)\b")
PRIORITY = ["Goethe-Institut", "DAAD", "Lehrer weltweit", "LINGUIST", "jobs.ac.uk", "Arbeitsagentur", "Bildungsserver", "KULTweet",
           "AATG", "Indeed", "LinkedIn"]


LONG_TITLE_WORDS = 5   # ab so vielen Wörtern (ohne Füllwörter) gilt ein Titel als eigen


def title_key(title: str) -> str:
    t = title.lower()
    t = re.sub(r"\([^)]{0,30}\)", " ", t)                  # (m/w/d), (all genders), (f/m/d)
    t = re.sub(r"(?<=\w)[*:_/]\s?(in|innen|r|e|n)\b", "", t)  # Lehrer*in, Referent:innen, Mitarbeiter/in
    t = re.sub(r"(?<=[a-zäöüß])innen\b", "", t)
    t = re.sub(r"(ent|ant|ist|eur|og|er|or)in\b", r"\1", t)       # Referentin, Linguistin, Lehrerin
    t = re.sub(r"[’'`´]", "", t)
    t = re.sub(r"[^\wäöüß]+", " ", t)
    return " ".join(w for w in t.split() if w not in FILLER_WORDS)


def employer_key(name: str) -> str:
    n = re.sub(r"[’'`´.]", "", name.lower())
    n = LEGAL_FORM.sub(" ", re.sub(r"[^\wäöüß]+", " ", n))
    words = [w for w in n.split() if w not in FILLER_WORDS]
    return " ".join(words[:2])


def _compact(name: str) -> str:
    n = re.sub(r"[’'`´.]", "", name.lower())
    n = LEGAL_FORM.sub(" ", re.sub(r"[^\wäöüß]+", " ", n))
    return "".join(w for w in n.split() if w not in FILLER_WORDS)


def place_key(place: str) -> str:
    return re.sub(r"[^\wäöüß]+", " ", (place or "").lower()).split(",")[0].strip().split(" ")[0] if place else ""


COUNTRIES = re.compile(r"^(deutschland|germany|united\s+kingdom|uk|usa|united\s+states|united\s+arab\s+emirates|"
                     r"spain|spanien|france|frankreich|mexico|mexiko|remote|desde\s+casa|homeoffice|bundesweit)\b", re.I)


def _specific_place(s: Job) -> bool:
    """Ort ist eine Stadt, nicht nur das Land (die Arbeitsagentur nennt manchmal nur das Land)."""
    place = (s.place or "").strip()
    return bool(place) and place.lower() != (s.country or "").strip().lower() and not COUNTRIES.match(place)


def _rank(s: Job, last=frozenset()) -> tuple:
    priority = next((i for i, p in enumerate(PRIORITY) if s.source.startswith(p)), len(PRIORITY) - 3)
    # Hochschul- und Programmseiten (Seitenbeobachter) stehen gleichauf mit DAAD
    if not any(s.source.startswith(p) for p in PRIORITY):
        priority = 1
    # Quellen, deren Anzeigen das Tool nicht öffnet (read_ads: false, etwa Glassdoor), kommen zuletzt: so wird eine
    # gleiche Anzeige mit lesbarem Text die Hauptanzeige
    return (s.source in last, priority, -len(s.context or ""), s.url)


def _matches(a: Job, b: Job) -> bool:
    if title_key(a.title) != title_key(b.title) or not title_key(a.title):
        return False
    place_a, place_b = place_key(a.place or a.country), place_key(b.place or b.country)
    same_place = bool(place_a) and place_a == place_b
    # Ein langer, eigener Titel am selben Ort ist dieselbe Stelle, auch wenn zwei Börsen den Arbeitgeber
    # verschieden angeben (Glassdoor und stellenanzeigen.de, 18.12.2026)
    if same_place and len(title_key(a.title).split()) >= LONG_TITLE_WORDS:
        return True
    emp_a, emp_b = employer_key(a.employer), employer_key(b.employer)
    if emp_a and emp_b:
        # "Efeltech Academy" und "efel tech academy" sind derselbe Arbeitgeber, "Edel" und "Edel Verlagsgruppe" auch
        short, long = sorted((emp_a, emp_b), key=len)
        return emp_a == emp_b or _compact(a.employer) == _compact(b.employer) or long.startswith(short + " ")
    return same_place


def url_key(url: str) -> str:
    """Adresse ohne Sprungmarke "#top". Andere Sprungmarken trennen Stellen auf einer Seite."""
    base, _, mark = (url or "").partition("#")
    return base.rstrip("/").lower() if mark in ("", "top") else (url or "").lower()


def bundle(postings: list[Job], last=frozenset()) -> list[Job]:
    """Fasst gleiche Anzeigen zusammen. Reihenfolge der ersten Fundstelle bleibt erhalten.
    last: Quellen, deren Anzeigen nicht geöffnet werden. Sie werden nur Hauptanzeige, wenn es keine andere gibt."""
    groups: list[list[Job]] = []
    by_title: dict[str, list[list[Job]]] = {}
    by_url: dict[str, list[Job]] = {}
    for s in postings:
        candidates = by_title.setdefault(title_key(s.title), [])
        # Gleiche Adresse heißt gleiche Anzeige, auch wenn eine Quelle den Titel länger schreibt
        target = by_url.get(url_key(s.url)) if s.url else None
        if target is None:
            target = next((g for g in candidates if any(_matches(s, x) for x in g)), None)
        if target is None:
            target = []
            groups.append(target)
        if target not in candidates:
            candidates.append(target)
        if s.url:
            by_url.setdefault(url_key(s.url), target)
        target.append(s)
    outcome = []
    for g in groups:
        if len(g) == 1:
            outcome.append(g[0])
            continue
        g = sorted(g, key=lambda x: _rank(x, last))
        main, rest = g[0], g[1:]
        for x in rest:
            for field_name in ("employer", "salary", "date_text", "place", "country", "context", "description"):
                # Der Kurztext einer Trefferliste würde das Lesen der Hauptanzeige verhindern (details.readable)
                if field_name == "description" and x.source in last:
                    continue
                if not getattr(main, field_name) and getattr(x, field_name):
                    setattr(main, field_name, getattr(x, field_name))
            main.areas = [b for b in dict.fromkeys(main.areas + x.areas)]
            main.hints = [h for h in dict.fromkeys(main.hints + x.hints)]
            main.score_points = max(main.score_points, x.score_points)
            main.others.append({"source": x.source, "url": x.url, "place": x.place or x.country, "key": x.key})
            main.others.extend(o for o in x.others if o["url"] not in {w["url"] for w in main.others})  # zweites Bündeln
        places = {place_key(s.place) for s in g if _specific_place(s)}
        if len(places) > 1 and "Mehrere Orte" not in main.hints:
            main.hints.append("Mehrere Orte")
        outcome.append(main)
    return outcome
