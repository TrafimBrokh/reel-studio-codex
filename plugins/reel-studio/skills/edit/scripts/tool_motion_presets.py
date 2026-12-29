"""Browser access to native presets only. No user paths, JSX or render actions."""
import motion_presets as presets


def handle(session, data):
    library = presets.LIBRARY
    action = data["action"]
    if action == "list":
        return {"names": [name for name, _ in presets.listing(library, "native")]}
    project = data["project"]
    uid, name = data["clip"], data["name"]
    if action == "save":
        preset = presets.capture(session.check(project), uid)
        try:
            presets.save(library, name, preset)
        except FileExistsError as exc:
            raise ValueError("Это имя уже занято. Выберите другое.") from exc
        return {"name": name}
    if action == "apply":
        clip = presets.apply_clip(project, uid, presets.load(library, name))
        session.check(project)
        return {"motion": {key: clip[key] for key in presets.FIELDS}}
    raise ValueError("Unknown motion preset action")
