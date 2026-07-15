from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import yt_dlp

from app.utils import build_filename, ensure_unique_path


ProgressCallback = Callable[[dict], None]
LogCallback = Callable[[str], None]


class DownloadCancelled(Exception):
    """Raised when the user cancels an active download."""


@dataclass
class VideoInfo:
    title: str
    channel: str
    upload_date: str
    thumbnail: str
    webpage_url: str


class YtdlpLogger:
    def __init__(self, log_callback: LogCallback | None) -> None:
        self.log_callback = log_callback

    def debug(self, message: str) -> None:
        if self.log_callback and message.strip():
            self.log_callback(message)

    def warning(self, message: str) -> None:
        if self.log_callback:
            self.log_callback(f"WARNING: {message}")

    def error(self, message: str) -> None:
        if self.log_callback:
            self.log_callback(f"ERROR: {message}")


class Downloader:
    def __init__(self) -> None:
        self._cancel_event = threading.Event()

    def _base_options(self) -> dict:
        return {
            "quiet": True,
            "no_warnings": True,
            "no_color": True,
            "noplaylist": True,
            "extractor_args": {
                "youtube": {
                    "player_client": ["default", "ios"],
                }
            },
        }

    def cancel(self) -> None:
        self._cancel_event.set()

    def reset_cancel(self) -> None:
        self._cancel_event.clear()

    def fetch_info(self, url: str) -> VideoInfo:
        opts = {**self._base_options(), "skip_download": True}
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)

        return VideoInfo(
            title=info.get("title") or "audio",
            channel=info.get("uploader") or info.get("channel") or "",
            upload_date=info.get("upload_date") or "",
            thumbnail=info.get("thumbnail") or "",
            webpage_url=info.get("webpage_url") or url,
        )

    def get_output_path(
        self,
        info: VideoInfo,
        folder: str,
        filename_format: str,
        overwrite: bool,
    ) -> Path:
        filename = build_filename(
            info.title,
            info.channel,
            info.upload_date,
            filename_format,
        )
        output_path = Path(folder) / f"{filename}.mp3"
        return output_path if overwrite else ensure_unique_path(output_path)

    def download_mp3(
        self,
        url: str,
        folder: str,
        bitrate: str,
        filename_format: str,
        normalize_audio: bool,
        overwrite: bool,
        progress_callback: ProgressCallback,
        log_callback: LogCallback | None = None,
    ) -> Path:
        self.reset_cancel()
        if log_callback:
            log_callback(f"Fetching video info for: {url}")
        info = self.fetch_info(url)
        output_path = self.get_output_path(info, folder, filename_format, overwrite)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        if log_callback:
            log_callback(f"Title: {info.title}")
            log_callback(f"Output: {output_path}")
            log_callback(f"Bitrate: {bitrate}")
            log_callback("Starting download...")

        postprocessor_args: list[str] = []
        if normalize_audio:
            postprocessor_args = ["-af", "loudnorm=I=-16:LRA=11:TP=-1.5"]
            if log_callback:
                log_callback("Volume normalization: on")

        def hook(data: dict) -> None:
            if self._cancel_event.is_set():
                raise DownloadCancelled("Download cancelled.")
            progress_callback(data)
            if log_callback:
                self._log_progress(data, log_callback)

        opts = {
            **self._base_options(),
            "format": "bestaudio/best",
            "outtmpl": str(output_path.with_suffix(".%(ext)s")),
            "logger": YtdlpLogger(log_callback),
            "progress_hooks": [hook],
            "keepvideo": False,
            "postprocessors": [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": bitrate.replace("kbps", ""),
                }
            ],
            "postprocessor_args": postprocessor_args,
            "overwrites": overwrite,
        }

        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([url])
        except DownloadCancelled:
            if log_callback:
                log_callback("Download cancelled. Cleaning up partial files...")
            self._cleanup_partial_files(output_path)
            raise

        if log_callback:
            log_callback(f"Complete: {output_path}")
        self._cleanup_partial_files(output_path)
        return output_path

    def _log_progress(self, data: dict, log_callback: LogCallback) -> None:
        status = data.get("status")
        if status == "downloading":
            percent = data.get("_percent_str", "").strip()
            speed = data.get("_speed_str", "").strip()
            eta = data.get("_eta_str", "").strip()
            details = " ".join(part for part in [percent, speed, f"ETA {eta}" if eta else ""] if part)
            if details:
                log_callback(f"Downloading: {details}")
        elif status == "finished":
            filename = data.get("filename") or "downloaded audio"
            log_callback(f"Download finished: {filename}")
            log_callback("Converting to MP3...")

    def _cleanup_partial_files(self, output_path: Path) -> None:
        for candidate in output_path.parent.glob(f"{output_path.stem}*"):
            if candidate == output_path:
                continue
            if candidate.suffix.lower() in {".part", ".ytdl", ".webm", ".m4a", ".temp", ".tmp"}:
                candidate.unlink(missing_ok=True)


def run_download_process(options: dict, result_queue) -> None:
    """Run yt-dlp in a child process so the GUI can force-cancel it."""
    downloader = Downloader()

    def progress_callback(data: dict) -> None:
        result_queue.put(("progress", data))

    def log_callback(message: str) -> None:
        result_queue.put(("download_log", message))

    try:
        final_path = downloader.download_mp3(
            url=options["url"],
            folder=options["folder"],
            bitrate=options["bitrate"],
            filename_format=options["filename_format"],
            normalize_audio=options["normalize_audio"],
            overwrite=options["overwrite"],
            progress_callback=progress_callback,
            log_callback=log_callback,
        )
        result_queue.put(
            (
                "done",
                {
                    "path": str(final_path),
                    "title": options.get("title", Path(final_path).stem),
                    "url": options["url"],
                },
            )
        )
    except DownloadCancelled:
        result_queue.put(("cancelled", "Download cancelled."))
    except Exception as exc:
        result_queue.put(("error", str(exc) or "Something went wrong."))
    finally:
        result_queue.put(("process_finished", None))
