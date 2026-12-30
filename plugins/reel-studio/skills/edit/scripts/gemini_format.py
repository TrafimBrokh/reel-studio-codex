"""Keep format criteria separate from scripts, project data and model replies."""
from gemini_format_profiles import PROFILES


def add_arguments(parser):
    parser.add_argument("--review-format", choices=tuple(PROFILES),
                        help="Choose a format checklist. Upload and script consent are separate.")


def checklist(slug):
    """Return a fresh report snapshot. None preserves the original general review."""
    if slug is None:
        return None
    if type(slug) is not str or slug not in PROFILES:
        raise ValueError("Choose a supported review format")
    return dict(format=slug, checklist=list(PROFILES[slug]))


def prompt(slug):
    """Only a built-in selection can enter the system message."""
    profile = checklist(slug)
    if profile is None:
        return ""
    return "\n".join([
        f"Review format: {profile['format']}.",
        "Prioritize these checks when choosing timecoded notes within the existing schema.",
        "Apply only relevant checks. Skip listening and sync checks if no audio track exists.",
        "Cite what is visible or audible at each affected interval. Do not infer missing context,",
        "assume a prescribed structure, or manufacture a problem to complete the checklist.",
        *("- " + item for item in profile["checklist"]),
    ])
