"""Per-project opt-in for local channel preferences in Reel Studio."""
import json
import re

from project import integer, string
import style_memory as styles


def catalog(directory, project_id):
    """The project JSON cannot select or enable a channel on the user's behalf."""
    channels, active = [], None
    for path in directory.glob("*.json"):
        if (path.is_symlink() or not re.fullmatch(r"[a-f0-9]{64}", path.stem)
                or not path.is_file()):
            continue
        try:
            profile = json.loads(path.read_text(encoding="utf-8"))
            channel = profile["channel"]
            if (not isinstance(channel, str) or styles.fingerprint(channel) != path.stem
                    or profile.get("version") != 1):
                continue
            if project_id in profile.get("projects", {}):
                active = channel
            channels.append(channel)
        except (ValueError, KeyError, TypeError, OSError):
            # Legacy unnamed profiles remain accessible by entering their name.
            continue
    return sorted(channels), active


def report(channel, profile, project_id):
    history = profile["history"]
    settings = profile.get("projects", {}).get(project_id, {})
    return dict(channel=channel, samples=len(history), style=styles.summarize(history),
                recent=styles.recent(history), creators=styles.creators(profile.get("creators", [])),
                autoLearn=settings.get("autoLearn") is True, autoStyle=settings.get("autoStyle") is True)


def configure(directory, channel, profile, project_id, data):
    settings = {key: data[key] for key in ("autoLearn", "autoStyle")}
    if any(type(value) is not bool for value in settings.values()):
        raise ValueError("Укажите режимы запоминания и оформления")
    try:
        profile["creators"] = styles.creators(data["creators"])
    except ValueError:
        raise ValueError("Укажите до 50 авторов в формате @name без ссылок") from None
    # Only one channel can receive future saves or supply defaults for this project.
    if any(settings.values()):
        _, previous = catalog(directory, project_id)
        if previous and previous != channel:
            old = styles.read_profile(directory, previous)
            old["projects"].pop(project_id)
            styles.write_profile(directory, previous, old)
        profile.setdefault("projects", {})[project_id] = settings
    else:
        profile.get("projects", {}).pop(project_id, None)
    styles.write_profile(directory, channel, profile)


def handle(session, data):
    directory = styles.LIBRARY
    project_id = styles.fingerprint(str(session.path))
    action = data["action"]
    if action == "current":
        if not directory.exists():
            return dict(channels=[], active=None)
        with styles.library_lock(directory):
            channels, active = catalog(directory, project_id)
            return dict(channels=channels, active=report(active, styles.read_profile(directory, active),
                                                        project_id) if active else None)

    channel = string(data["channel"], 128, "channel").strip()
    if action == "reset":
        if data.get("confirm") is not True:
            raise ValueError("Подтвердите удаление профиля")
        styles.update_profile(directory, channel, reset=True)
        return dict(reset=True)

    raw = data["project"]
    with styles.library_lock(directory):
        profile = styles.read_profile(directory, channel)
        if action == "configure":
            configure(directory, channel, profile, project_id, data)
        elif action in ("accept", "saved"):
            if action == "saved":
                settings = profile.get("projects", {}).get(project_id, {})
                if settings.get("autoLearn") is not True or raw != session.project:
                    return report(channel, profile, project_id)
            normalized = session.check(raw, allow_empty=True)
            if not any(styles.layers(raw, normalized).values()):
                if action == "saved":
                    return report(channel, profile, project_id)
                raise ValueError("Добавьте видимое видео, фото или текст")
            styles.remember(profile, [styles.sample_project(raw, normalized)])
            styles.write_profile(directory, channel, profile)
        elif action == "apply":
            locked = {integer(track, 0, 31, "track") for track in data.get("locked", [])}
            style = styles.summarize(profile["history"])
            if not style:
                raise ValueError("Сначала запомните стиль готового монтажа")
            normalized = session.check(raw, allow_empty=True)
            try:
                result = styles.styled(raw, normalized, style, data.get("pace") is True, locked)
            except ValueError:
                raise ValueError("Для смены темпа нужен образец с видео или фото и одна разблокированная "
                                 "дорожка без разрывов, звука, маркеров и анимации") from None
            session.check(result, allow_empty=True)
            return dict(project=result)
        elif action != "inspect":
            raise ValueError("Неизвестная команда профиля")
        return report(channel, profile, project_id)
