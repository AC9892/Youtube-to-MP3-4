import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


APP_NAME = "YouTubeToMP3"


@dataclass
class AppSettings:
    default_download_folder: str = str(Path.home() / "Downloads")
    theme: str = "System"
    filename_format: str = "Title"
    normalize_audio: bool = False
    show_download_console: bool = False
    history: list[dict[str, str]] = field(default_factory=list)


class SettingsManager:
    def __init__(self) -> None:
        appdata = os.getenv("APPDATA")
        base_dir = Path(appdata) if appdata else Path.home() / ".config"
        self.config_dir = base_dir / APP_NAME
        self.config_path = self.config_dir / "config.json"
        self.settings = self.load()

    def load(self) -> AppSettings:
        if not self.config_path.exists():
            return AppSettings()

        try:
            data = json.loads(self.config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return AppSettings()

        defaults = asdict(AppSettings())
        merged: dict[str, Any] = {**defaults, **data}
        merged["show_download_console"] = False
        return AppSettings(**merged)

    def save(self) -> None:
        self.config_dir.mkdir(parents=True, exist_ok=True)
        self.config_path.write_text(
            json.dumps(asdict(self.settings), indent=2),
            encoding="utf-8",
        )

    def add_history_item(self, item: dict[str, str]) -> None:
        self.settings.history.insert(0, item)
        self.settings.history = self.settings.history[:50]
        self.save()
