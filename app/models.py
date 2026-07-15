from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class DownloadMode(StrEnum):
    AUDIO = "Audio"
    VIDEO = "Video"


class JobStatus(StrEnum):
    QUEUED = "Queued"
    FETCHING = "Fetching"
    DOWNLOADING = "Downloading"
    CONVERTING = "Converting"
    COMPLETE = "Complete"
    ERROR = "Error"
    CANCELLED = "Cancelled"


AUDIO_FORMATS = ["MP3", "M4A", "AAC", "WAV", "FLAC", "Opus"]
AUDIO_BITRATES = ["Auto", "128 kbps", "192 kbps", "256 kbps", "320 kbps"]
VIDEO_CONTAINERS = ["MP4", "MKV", "WebM", "MOV"]
VIDEO_QUALITIES = ["Best available", "2160p", "1440p", "1080p", "720p", "480p", "360p"]
VIDEO_FRAME_RATES = ["Auto", "24", "30", "60"]
VIDEO_CODECS = ["Auto", "H.264", "H.265", "VP9", "AV1"]
FILENAME_TEMPLATES = [
    "Title",
    "Title - Channel",
    "Channel - Title",
    "Title - ID",
    "Upload Date - Title",
    "Custom",
]


@dataclass
class MediaInfo:
    url: str
    title: str = "Unknown title"
    uploader: str = ""
    duration: str = ""
    thumbnail: str = ""
    media_id: str = ""
    upload_date: str = ""
    resolution: str = "Unknown"
    available_formats: list[str] = field(default_factory=list)
    available_resolutions: list[str] = field(default_factory=list)
    estimated_size: str = "Unknown"


@dataclass
class DownloadJob:
    id: str
    source_url: str
    title: str
    media_type: DownloadMode
    output_format: str
    quality: str
    output_folder: str
    status: JobStatus = JobStatus.QUEUED
    progress: float = 0.0
    thumbnail: str = ""
    output_path: str = ""
    error_message: str = ""
