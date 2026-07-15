import os
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path


INVALID_WINDOWS_CHARS = r'<>:"/\|?*'


def sanitize_filename(name: str, fallback: str = "download") -> str:
    cleaned = "".join("_" if char in INVALID_WINDOWS_CHARS else char for char in name)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    cleaned = cleaned.rstrip(". ")
    return cleaned[:180] or fallback


def build_filename(title: str, channel: str, upload_date: str, filename_format: str) -> str:
    safe_title = title or "audio"
    safe_channel = channel or "Unknown Channel"
    pretty_date = format_upload_date(upload_date) if upload_date else ""

    if filename_format == "Title - Channel":
        return sanitize_filename(f"{safe_title} - {safe_channel}")
    if filename_format == "Title - Date" and pretty_date:
        return sanitize_filename(f"{safe_title} - {pretty_date}")
    return sanitize_filename(safe_title)


def format_upload_date(upload_date: str) -> str:
    try:
        return datetime.strptime(upload_date, "%Y%m%d").strftime("%Y-%m-%d")
    except ValueError:
        return upload_date


def ensure_unique_path(path: Path) -> Path:
    if not path.exists():
        return path

    stem = path.stem
    suffix = path.suffix
    parent = path.parent
    counter = 1
    while True:
        candidate = parent / f"{stem} ({counter}){suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


def open_file(path: str) -> None:
    os.startfile(path)  # type: ignore[attr-defined]


def open_folder(path: str) -> None:
    folder = Path(path)
    if folder.is_file():
        subprocess.Popen(["explorer", "/select,", str(folder)])
    else:
        os.startfile(str(folder))  # type: ignore[attr-defined]
