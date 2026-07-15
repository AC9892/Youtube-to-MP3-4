from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import yt_dlp

from app.utils import build_filename, build_filename_from_template, ensure_unique_path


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
    duration: str = ""
    media_id: str = ""
    resolution: str = "Unknown"
    available_formats: list[str] | None = None
    available_resolutions: list[str] | None = None
    estimated_size: str = "Unknown"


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

        formats = info.get("formats") or []
        format_labels = self._summarize_formats(formats)
        resolutions = self._summarize_resolutions(formats)
        duration = self._format_duration(info.get("duration"))

        return VideoInfo(
            title=info.get("title") or "audio",
            channel=info.get("uploader") or info.get("channel") or "",
            upload_date=info.get("upload_date") or "",
            thumbnail=info.get("thumbnail") or "",
            webpage_url=info.get("webpage_url") or url,
            duration=duration,
            media_id=info.get("id") or "",
            resolution=info.get("resolution") or self._best_resolution(resolutions),
            available_formats=format_labels,
            available_resolutions=resolutions,
            estimated_size=self._format_size(info.get("filesize") or info.get("filesize_approx")),
        )

    def get_output_path(
        self,
        info: VideoInfo,
        folder: str,
        filename_format: str,
        overwrite: bool,
        custom_filename_template: str = "{title}",
        output_format: str = "mp3",
    ) -> Path:
        if filename_format in {"Channel - Title", "Title - ID", "Upload Date - Title", "Custom"}:
            filename = build_filename_from_template(
                info.title,
                info.channel,
                info.upload_date,
                filename_format,
                media_id=info.media_id,
                resolution=info.resolution,
                output_format=output_format,
                custom_template=custom_filename_template,
            )
        else:
            filename = build_filename(info.title, info.channel, info.upload_date, filename_format)
        output_path = Path(folder) / f"{filename}.{output_format.lower()}"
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
        custom_filename_template: str = "{title}",
    ) -> Path:
        self.reset_cancel()
        if log_callback:
            log_callback(f"Fetching video info for: {url}")
        info = self.fetch_info(url)
        output_path = self.get_output_path(info, folder, filename_format, overwrite, custom_filename_template)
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

    def download_video(
        self,
        url: str,
        folder: str,
        container: str,
        quality: str,
        audio_track: str,
        filename_format: str,
        overwrite: bool,
        progress_callback: ProgressCallback,
        log_callback: LogCallback | None = None,
        custom_filename_template: str = "{title}",
    ) -> Path:
        self.reset_cancel()
        if log_callback:
            log_callback(f"Fetching video info for: {url}")
        info = self.fetch_info(url)
        output_format = container.lower()
        output_path = self.get_output_path(
            info,
            folder,
            filename_format,
            overwrite,
            custom_filename_template,
            output_format,
        )
        output_path.parent.mkdir(parents=True, exist_ok=True)

        def hook(data: dict) -> None:
            if self._cancel_event.is_set():
                raise DownloadCancelled("Download cancelled.")
            progress_callback(data)
            if log_callback:
                self._log_progress(data, log_callback)

        format_selector = self._video_format_selector(quality, audio_track)
        opts = {
            **self._base_options(),
            "format": format_selector,
            "outtmpl": str(output_path.with_suffix(".%(ext)s")),
            "merge_output_format": output_format,
            "logger": YtdlpLogger(log_callback),
            "progress_hooks": [hook],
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

    def _format_duration(self, seconds: int | None) -> str:
        if not seconds:
            return "Unknown"
        minutes, sec = divmod(int(seconds), 60)
        hours, minutes = divmod(minutes, 60)
        if hours:
            return f"{hours}:{minutes:02d}:{sec:02d}"
        return f"{minutes}:{sec:02d}"

    def _format_size(self, bytes_value: int | None) -> str:
        if not bytes_value:
            return "Unknown"
        size = float(bytes_value)
        for unit in ["B", "KB", "MB", "GB"]:
            if size < 1024:
                return f"{size:.1f} {unit}"
            size /= 1024
        return f"{size:.1f} TB"

    def _summarize_formats(self, formats: list[dict]) -> list[str]:
        labels: list[str] = []
        for item in formats:
            ext = item.get("ext")
            vcodec = item.get("vcodec")
            acodec = item.get("acodec")
            if not ext:
                continue
            kind = "audio" if vcodec == "none" else "video"
            label = f"{ext.upper()} {kind}"
            if acodec and acodec != "none" and kind == "audio":
                label = f"{ext.upper()} audio"
            if label not in labels:
                labels.append(label)
        return labels[:8] or ["Audio formats available", "Video formats available"]

    def _summarize_resolutions(self, formats: list[dict]) -> list[str]:
        values: set[str] = set()
        for item in formats:
            height = item.get("height")
            if height:
                values.add(f"{height}p")
        return sorted(values, key=lambda value: int(value[:-1]), reverse=True)[:8]

    def _best_resolution(self, resolutions: list[str]) -> str:
        return resolutions[0] if resolutions else "Audio only / Unknown"

    def _video_format_selector(self, quality: str, audio_track: str) -> str:
        if audio_track == "No audio":
            if quality == "Best available":
                return "bestvideo/best"
            height = quality.rstrip("p")
            return f"bestvideo[height<={height}]/best[height<={height}]/best"
        if quality == "Best available":
            return "bestvideo+bestaudio/best"
        height = quality.rstrip("p")
        return f"bestvideo[height<={height}]+bestaudio/best[height<={height}]/best"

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
        if options.get("media_type") == "Video":
            final_path = downloader.download_video(
                url=options["url"],
                folder=options["folder"],
                container=options["video_container"],
                quality=options["video_quality"],
                audio_track=options["video_audio_track"],
                filename_format=options["filename_format"],
                overwrite=options["overwrite"],
                progress_callback=progress_callback,
                log_callback=log_callback,
                custom_filename_template=options.get("custom_filename_template", "{title}"),
            )
        else:
            final_path = downloader.download_mp3(
                url=options["url"],
                folder=options["folder"],
                bitrate=options["bitrate"],
                filename_format=options["filename_format"],
                normalize_audio=options["normalize_audio"],
                overwrite=options["overwrite"],
                progress_callback=progress_callback,
                log_callback=log_callback,
                custom_filename_template=options.get("custom_filename_template", "{title}"),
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
