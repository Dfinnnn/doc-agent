"""The change_setting command: propose changing a whitelisted logbook format setting."""

from app.integrations import logbook_docx
from app.tools.common import BLOCK, NOT_WRITTEN, WARN, issue
from app.tools.proposals import save_proposal


def change_setting(setting, value, apply_to="future"):
    """Propose changing a whitelisted logbook setting."""
    if setting not in logbook_docx.SETTINGS:
        return {"error": f"'{setting}' cannot be changed by chat. Allowed: "
                         f"{', '.join(logbook_docx.SETTINGS)}. Columns and tables cannot be changed."}
    new = logbook_docx.SETTINGS[setting][1](value)
    old = logbook_docx.get_setting(setting)
    if setting == "signed_up_to_week":
        apply_to = "future"  # a flag, nothing to reformat
    issues = []
    if new == old and apply_to != "all":
        issues.append(issue(f"{setting} is already {old}", BLOCK))
    elif new == old:
        issues.append(issue(f"{setting} is already {old}: this only reformats existing "
                             "entries to match it", WARN))
    if apply_to == "all":
        issues.append(issue("reformats every entry already written in the logbook", WARN))
        signed = logbook_docx.get_setting("signed_up_to_week")
        if signed:
            issues.append(issue(f"Weeks 1-{signed} are signed: the .docx will no longer match "
                                "the signed PDF", WARN))
    op = save_proposal("setting", setting,
                       {"setting": setting, "old": old, "new": new, "apply_to": apply_to}, issues)
    return {"proposed": "change_setting", "operation": op, "old": old, "new": new,
            "apply_to": apply_to, "status": NOT_WRITTEN}
