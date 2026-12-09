"""The logbook settings the user may change by chat, and the current font and date alignment."""

from docx.enum.text import WD_ALIGN_PARAGRAPH

from app import config
from app.integrations.logbook_docx.layout import PROFILE, week_of

# The current style. writer.py reads these through this module (settings.FONT_NAME),
# so a change made by refresh_style() is used at once.
FONT_NAME = PROFILE["font_name"]
FONT_SIZE = PROFILE["font_size"]
DATE_ALIGN = getattr(WD_ALIGN_PARAGRAPH, PROFILE["date_align"].upper())  # e.g. "center"


def refresh_style():
    """Re-read the style settings after the profile changed (font, size, date alignment)."""
    global FONT_NAME, FONT_SIZE, DATE_ALIGN
    FONT_NAME = PROFILE["font_name"]
    FONT_SIZE = PROFILE["font_size"]
    DATE_ALIGN = getattr(WD_ALIGN_PARAGRAPH, PROFILE["date_align"].upper())


# Settings the user may change by chat (structure such as columns or tables may not).
# name -> (path in the profile, how to check and convert the value)
def _font_size(value):
    size = int(value)
    if not 8 <= size <= 20:
        raise ValueError("font size must be between 8 and 20")
    return size


def _align(value):
    value = str(value).lower()
    if value not in ("left", "center", "right"):
        raise ValueError("alignment must be left, center or right")
    return value


def _week(value):
    week = int(value)
    last = PROFILE["last_week"]
    if not 0 <= week <= last:
        raise ValueError(f"signed week must be between 0 and {last}")
    return week


def _text(value):
    value = str(value).strip()
    if not value:
        raise ValueError("the value cannot be empty")
    return value


SETTINGS = {
    "font_name": (["font_name"], _text),
    "font_size": (["font_size"], _font_size),
    "date_align": (["date_align"], _align),
    "leave_wording": (["wording", "leave"], _text),
    "public_holiday_wording": (["wording", "public_holiday"], _text),
    "signed_up_to_week": (["signed_up_to_week"], _week),
}


def get_setting(name):
    value = PROFILE
    for key in SETTINGS[name][0]:
        value = value.get(key) if isinstance(value, dict) else None
    return value


def set_setting(name, value):
    """Change one whitelisted setting in the profile, save the file, refresh the style."""
    path = SETTINGS[name][0]
    target = PROFILE
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    config.save_profile("logbook", PROFILE)
    refresh_style()


def signed_week(day):
    """True if this date is in a week the supervisor has already signed (on the PDF)."""
    return week_of(day) <= PROFILE.get("signed_up_to_week", 0)
