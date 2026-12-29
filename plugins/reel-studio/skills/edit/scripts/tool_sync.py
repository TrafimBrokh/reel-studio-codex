"""Bridge the editor to the configured sync directory. No browser-supplied paths."""
import json
import os

from project_sync import ENV, Sync, keys, read, require


def handle(session, data):
    require(not set(data)-{"action", "project", "key", "revision", "heads"})
    action = data["action"]
    if action == "config":
        if not os.environ.get(ENV):
            return dict(enabled=False)
        state = session.storage/"sync.json"
        linked = json.loads(read(state))["key"] if state.exists() else None
        return dict(enabled=True, keys=keys(), linked=linked)
    sync = Sync(session.path, data["key"])
    if action == "status":
        return sync.status()
    require(data["project"] == session.project and read(session.path) == session.raw,
            "Сначала сохраните проект или откройте его заново")
    if action == "push":
        sync.push(registered=session.assets)
        return sync.status()
    if action == "pull":
        require(isinstance(data.get("heads"), list) and isinstance(data.get("revision"), str))
        result = sync.pull(data["revision"], expected=data["heads"], allow_replace=True, session=session)
        return dict(project=result, warnings=sorted(sync.warnings))
    raise ValueError("Неизвестное действие синхронизации")
