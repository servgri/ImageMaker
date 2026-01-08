from pathlib import Path


def resolve_media_path(path_value: str, upload_root: str, output_root: str) -> Path:
    """Allow only files under upload/output directories."""
    if not path_value or not str(path_value).strip():
        raise ValueError("Путь к файлу не указан")

    upload = Path(upload_root).resolve()
    output = Path(output_root).resolve()
    candidates: list[Path] = []
    try:
        candidates.append(Path(path_value).expanduser().resolve())
    except OSError:
        pass

    posix = str(path_value).replace("\\", "/")
    lowered = posix.lower()
    for marker, root in (("data/uploads/", upload), ("data/outputs/", output)):
        idx = lowered.rfind(marker)
        if idx >= 0:
            try:
                candidates.append((root / posix[idx + len(marker) :]).resolve())
            except OSError:
                continue

    for resolved in candidates:
        if not any(resolved == root or root in resolved.parents for root in (upload, output)):
            continue
        if resolved.is_file():
            return resolved
    raise FileNotFoundError("Файл не найден")
