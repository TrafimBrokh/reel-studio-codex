"""Save a reference on the current project without making any network request."""
from reference_import import with_reference


def handle(session, data):
    path = data.get("path")
    if path is not None and (not isinstance(path, str) or session.assets.get(path, {}).get("kind") != "video"):
        raise ValueError("Выберите видео из медиатеки")
    try:
        links = with_reference(data["project"], data.get("url"), path, data.get("note", ""),
                               replace=data.get("replace") is True)
    except FileExistsError:
        raise ValueError("Ссылка уже добавлена. Нажмите «Изменить», чтобы обновить запись.") from None
    except ValueError:
        raise ValueError("Проверьте ссылку на публикацию, заметку и лимит в 200 ссылок") from None
    return {"referenceLinks": links}
