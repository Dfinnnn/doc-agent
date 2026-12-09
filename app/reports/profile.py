"""The report profile (profiles/report.json): sections, which kinds use which, length
and citation style. Kept out of code (rule R5) so the BSD4812 guideline can change it."""

import json

from app import config

KINDS = ("weekly", "monthly", "final")
SOURCES = ("records", "blank")
RECORD_FIELDS = ("tasks", "challenges", "learnings", "next_steps")


def check(profile):
    """Raise ValueError with a plain reason if the profile cannot be used."""
    numbers = {s["number"] for s in profile["sections"]}
    for section in profile["sections"]:
        if section["source"] not in SOURCES:
            raise ValueError(f"section {section['number']}: source must be one of {SOURCES}")
        if section["source"] == "records":
            wrong = [f for f in section.get("fields", []) if f not in RECORD_FIELDS]
            if wrong or not section.get("fields"):
                raise ValueError(f"section {section['number']}: fields must be some of "
                                 f"{RECORD_FIELDS}")
        elif not section.get("blank"):
            raise ValueError(f"section {section['number']}: a blank section needs its label")
    for kind in KINDS:
        missing = [n for n in profile["kinds"].get(kind, []) if n not in numbers]
        if kind not in profile["kinds"] or missing:
            raise ValueError(f"report kind '{kind}' lists unknown sections {missing}")
    for key in ("max_points_per_section", "max_words_per_point", "citation", "folder_name",
                "file_name"):
        if key not in profile:
            raise ValueError(f"the report profile has no '{key}'")
    return profile


def load():
    """The checked report profile."""
    with open(config.PROJECT_ROOT / "profiles" / "report.json", encoding="utf-8") as file:
        return check(json.load(file))


def sections_for(profile, kind):
    """The sections a report kind uses, in order."""
    if kind not in KINDS:
        raise ValueError(f"report kind must be one of {', '.join(KINDS)}")
    wanted = profile["kinds"][kind]
    return [s for s in profile["sections"] if s["number"] in wanted]
