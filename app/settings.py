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
    custom_filename_template: str = "{channel} - {title}"
    auto_fetch_pasted_urls: bool = True
    ask_save_each_download: bool = False
    start_downloads_after_adding: bool = False
    default_audio_format: str = "MP3"
    default_bitrate: str = "192 kbps"
    normalize_audio: bool = False
    preserve_metadata: bool = True
    embed_thumbnail: bool = True
    delete_temp_files: bool = True
    default_video_container: str = "MP4"
    default_video_resolution: str = "Best available"
    default_video_codec: str = "Auto"
    default_frame_rate: str = "Auto"
    max_simultaneous_downloads: int = 1
    retry_failed_downloads: bool = False
    max_retry_count: int = 1
    interface_scale: str = "100%"
    spacing_mode: str = "Comfortable"
    show_thumbnails: bool = True
    reduce_animations: bool = False
    ffmpeg_location: str = ""
    downloader_location: str = ""
    temp_folder: str = ""
    log_level: str = "Normal"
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
