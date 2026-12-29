"""Non-destructive mixer state for individual tracks and named groups."""
import re


def clean_states(project):
    raw = project.get("trackSettings", {})
    if not isinstance(raw, dict):
        raise ValueError("trackSettings must be a mapping")
    clean = {}
    for key, row in raw.items():
        if not re.fullmatch(r"[0-9]|[12][0-9]|3[01]", str(key)) or not isinstance(row, dict):
            raise ValueError("Choose track numbers 0 to 31")
        settings = {}
        for prop in ("mute", "solo", "hidden"):
            if prop in row:
                if type(row[prop]) is not bool:
                    raise ValueError(f"{prop} must be a boolean")
                settings[prop] = row[prop]
        for prop in ("name", "group"):
            if row.get(prop):
                label = row[prop]
                if not isinstance(label,str) or not label.isprintable() or len(label)>64:
                    raise ValueError("Use a short track or group name")
                settings[prop] = label
        if "gain" in row:
            gain = row["gain"]
            if type(gain) not in (int,float) or not 0 <= gain <= 2:
                raise ValueError("Track gain must be between 0 and 2")
            settings["gain"] = gain
        clean[str(key)] = settings
    return clean


def bus(project):
    states = project.get("trackSettings", {})
    if not states:
        return project
    active = {str(c["track"]) for c in project["clips"]}
    solo = any(states.get(i, {}).get("solo") for i in active)
    clips = []
    for src in project["clips"]:
        c = dict(src)
        row = states.get(str(c["track"]), {})
        silent = row.get("mute") or (solo and not row.get("solo"))
        gain = 0 if silent else row.get("gain", 1)
        c["volume"] = c.get("volume", 1) * gain
        if gain != 1 and c.get("keyframes"):
            c["keyframes"] = [dict(k, volume=k["volume"] * gain) if "volume" in k else k
                              for k in c["keyframes"]]
        if row.get("hidden"):
            c["opacity"] = 0
            c["keyframes"] = [dict(k,opacity=0) for k in c.get("keyframes", [])]
            c.pop("caption", None)
        clips.append(c)
    return dict(project, clips=clips)
