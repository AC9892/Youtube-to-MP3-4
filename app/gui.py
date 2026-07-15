from __future__ import annotations

import multiprocessing as mp
import queue
import re
import subprocess
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk
import requests
from PIL import Image

from app.downloader import Downloader, VideoInfo, run_download_process
from app.models import (
    AUDIO_BITRATES,
    AUDIO_FORMATS,
    FILENAME_TEMPLATES,
    VIDEO_CODECS,
    VIDEO_CONTAINERS,
    VIDEO_FRAME_RATES,
    VIDEO_QUALITIES,
    DownloadMode,
)
from app.settings import SettingsManager
from app.utils import ffmpeg_available, open_file, open_folder


class Card(ctk.CTkFrame):
    def __init__(self, master, title: str | None = None, **kwargs) -> None:
        super().__init__(master, corner_radius=10, border_width=1, **kwargs)
        self.grid_columnconfigure(0, weight=1)
        if title:
            ctk.CTkLabel(self, text=title, font=ctk.CTkFont(size=15, weight="bold")).grid(
                row=0, column=0, padx=14, pady=(12, 6), sticky="w"
            )


class Header(Card):
    def __init__(self, master, app: "YouTubeToMP3App") -> None:
        super().__init__(master)
        self.app = app
        self.configure(corner_radius=0, border_width=0)
        self.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            self,
            text="YouTube Media Downloader",
            font=ctk.CTkFont(size=24, weight="bold"),
        ).grid(row=0, column=0, padx=18, pady=14, sticky="w")
        ctk.CTkLabel(self, textvariable=app.status_badge_var, width=120, anchor="center").grid(
            row=0, column=1, padx=(0, 12), pady=14
        )
        ctk.CTkSegmentedButton(
            self,
            values=["Light", "Dark", "System"],
            variable=app.theme_var,
            command=app._change_theme,
            width=170,
        ).grid(row=0, column=2, padx=(0, 12), pady=14)
        ctk.CTkButton(self, text="Settings", width=90, command=app._show_settings_tab).grid(
            row=0, column=3, padx=(0, 18), pady=14
        )


class UrlInputCard(Card):
    def __init__(self, master, app: "YouTubeToMP3App") -> None:
        super().__init__(master, "Video URL")
        self.grid_columnconfigure(0, weight=1)
        app.url_entry = ctk.CTkEntry(self, textvariable=app.url_var, height=40, placeholder_text="Paste a YouTube URL")
        app.url_entry.grid(row=1, column=0, padx=(14, 8), pady=(4, 14), sticky="ew")
        app.url_entry.bind("<Return>", lambda _: app._fetch_info_async())
        ctk.CTkButton(self, text="Paste", width=86, command=app._paste_url).grid(row=1, column=1, padx=(0, 8), pady=(4, 14))
        ctk.CTkButton(self, text="Fetch Info", width=100, command=app._fetch_info_async).grid(row=1, column=2, padx=(0, 8), pady=(4, 14))
        ctk.CTkButton(self, text="Add to Queue", width=120, command=app._add_to_queue).grid(row=1, column=3, padx=(0, 14), pady=(4, 14))


class MediaPreviewCard(Card):
    def __init__(self, master, app: "YouTubeToMP3App") -> None:
        super().__init__(master, "Media Preview")
        self.app = app
        self.grid_columnconfigure(1, weight=1)
        self.thumbnail_label = ctk.CTkLabel(self, text="No media\nloaded", width=190, height=108)
        self.thumbnail_label.grid(row=1, column=0, rowspan=6, padx=14, pady=(6, 14), sticky="nw")
        self.title_label = ctk.CTkLabel(self, text="No media loaded", font=ctk.CTkFont(size=17, weight="bold"), anchor="w")
        self.title_label.grid(row=1, column=1, padx=(0, 14), pady=(6, 2), sticky="ew")
        self.subtitle_label = ctk.CTkLabel(self, text="Paste a supported video URL to begin", anchor="w")
        self.subtitle_label.grid(row=2, column=1, padx=(0, 14), pady=(0, 6), sticky="ew")
        self.meta_label = ctk.CTkLabel(self, text="Duration: -   Resolution: -   Size: -", anchor="w")
        self.meta_label.grid(row=3, column=1, padx=(0, 14), pady=2, sticky="ew")
        self.format_label = ctk.CTkLabel(self, text="Formats: -", anchor="w", wraplength=620, justify="left")
        self.format_label.grid(row=4, column=1, padx=(0, 14), pady=2, sticky="ew")
        self.url_label = ctk.CTkLabel(self, text="Source URL: -", anchor="w", wraplength=620, justify="left")
        self.url_label.grid(row=5, column=1, padx=(0, 14), pady=(2, 14), sticky="ew")

    def show_info(self, info: VideoInfo) -> None:
        self.title_label.configure(text=info.title)
        self.subtitle_label.configure(text=info.channel or "Unknown uploader")
        self.meta_label.configure(
            text=f"Duration: {info.duration or 'Unknown'}   Resolution: {info.resolution or 'Unknown'}   Size: {info.estimated_size}"
        )
        formats = ", ".join((info.available_formats or [])[:6]) or "Unknown"
        resolutions = ", ".join((info.available_resolutions or [])[:6]) or "Unknown"
        self.format_label.configure(text=f"Formats: {formats}   Resolutions: {resolutions}")
        self.url_label.configure(text=f"Source URL: {info.webpage_url}")
        self._load_thumbnail(info.thumbnail)

    def _load_thumbnail(self, url: str) -> None:
        if not url or not self.app.show_thumbnails_var.get():
            self.thumbnail_label.configure(text="No thumbnail", image=None)
            return
        try:
            response = requests.get(url, timeout=8)
            response.raise_for_status()
            image_path = Path(self.app.settings_manager.config_dir) / "thumbnail.jpg"
            self.app.settings_manager.config_dir.mkdir(parents=True, exist_ok=True)
            image_path.write_bytes(response.content)
            pil_image = Image.open(image_path)
            pil_image.thumbnail((190, 108))
            image = ctk.CTkImage(pil_image, size=pil_image.size)
            self.thumbnail_label.configure(text="", image=image)
            self.thumbnail_label.image = image
        except Exception:
            self.thumbnail_label.configure(text="No thumbnail", image=None)


class ModeOptionsCard(Card):
    def __init__(self, master, app: "YouTubeToMP3App") -> None:
        super().__init__(master, "Download Options")
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        ctk.CTkSegmentedButton(
            self,
            values=[DownloadMode.AUDIO.value, DownloadMode.VIDEO.value],
            variable=app.mode_var,
            command=lambda _: app._mode_changed(),
        ).grid(row=1, column=0, padx=14, pady=(4, 12), sticky="ew")
        self.audio_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.video_frame = ctk.CTkFrame(self, fg_color="transparent")
        self._build_audio()
        self._build_video()
        self.show_audio()

    def _build_audio(self) -> None:
        self.audio_frame.grid_columnconfigure((0, 1), weight=1)
        ctk.CTkLabel(self.audio_frame, text="Format").grid(row=0, column=0, padx=14, pady=(0, 4), sticky="w")
        ctk.CTkOptionMenu(self.audio_frame, values=AUDIO_FORMATS, variable=self.app.audio_format_var, command=lambda _: self.app._mode_changed()).grid(
            row=1, column=0, padx=14, pady=(0, 12), sticky="ew"
        )
        ctk.CTkLabel(self.audio_frame, text="Bitrate").grid(row=0, column=1, padx=14, pady=(0, 4), sticky="w")
        ctk.CTkOptionMenu(self.audio_frame, values=AUDIO_BITRATES, variable=self.app.bitrate_var).grid(
            row=1, column=1, padx=14, pady=(0, 12), sticky="ew"
        )

    def _build_video(self) -> None:
        self.video_frame.grid_columnconfigure((0, 1, 2), weight=1)
        labels = ["Container", "Quality", "Audio"]
        values = [VIDEO_CONTAINERS, VIDEO_QUALITIES, ["Best available", "No audio"]]
        variables = [self.app.video_container_var, self.app.video_quality_var, self.app.video_audio_track_var]
        for index, (label, menu_values, variable) in enumerate(zip(labels, values, variables)):
            ctk.CTkLabel(self.video_frame, text=label).grid(row=0, column=index, padx=14, pady=(0, 4), sticky="w")
            ctk.CTkOptionMenu(self.video_frame, values=menu_values, variable=variable, command=lambda _: self.app._mode_changed()).grid(
                row=1, column=index, padx=14, pady=(0, 12), sticky="ew"
            )

    def show_audio(self) -> None:
        self.video_frame.grid_forget()
        self.audio_frame.grid(row=2, column=0, sticky="ew")

    def show_video(self) -> None:
        self.audio_frame.grid_forget()
        self.video_frame.grid(row=2, column=0, sticky="ew")


class SaveLocationCard(Card):
    def __init__(self, master, app: "YouTubeToMP3App") -> None:
        super().__init__(master, "Save Location")
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        ctk.CTkEntry(self, textvariable=app.output_folder_var, height=34).grid(row=1, column=0, padx=14, pady=(4, 10), sticky="ew")
        ctk.CTkButton(self, text="Browse", width=90, command=app._choose_folder).grid(row=1, column=1, padx=(0, 8), pady=(4, 10))
        ctk.CTkButton(self, text="Open Folder", width=110, command=app._open_selected_folder).grid(row=1, column=2, padx=(0, 14), pady=(4, 10))
        ctk.CTkCheckBox(self, text="Use default folder", variable=app.use_default_folder_var, command=app._toggle_default_folder).grid(
            row=2, column=0, columnspan=3, padx=14, pady=(0, 12), sticky="w"
        )


class FilenameCard(Card):
    def __init__(self, master, app: "YouTubeToMP3App") -> None:
        super().__init__(master, "Filename")
        self.app = app
        self.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(self, text="Template").grid(row=1, column=0, padx=14, pady=(4, 8), sticky="w")
        ctk.CTkOptionMenu(
            self,
            values=FILENAME_TEMPLATES,
            variable=app.filename_format_var,
            command=lambda _: app._update_filename_preview(),
        ).grid(row=1, column=1, padx=(0, 14), pady=(4, 8), sticky="ew")
        ctk.CTkLabel(self, text="Custom").grid(row=2, column=0, padx=14, pady=(0, 8), sticky="w")
        app.custom_template_entry = ctk.CTkEntry(self, textvariable=app.custom_template_var)
        app.custom_template_entry.grid(row=2, column=1, padx=(0, 14), pady=(0, 8), sticky="ew")
        app.custom_template_entry.bind("<KeyRelease>", lambda _: app._update_filename_preview())


class ProgressCard(Card):
    def __init__(self, master, app: "YouTubeToMP3App") -> None:
        super().__init__(master, "Progress")
        self.grid_columnconfigure(0, weight=1)
        app.progress = ctk.CTkProgressBar(self, height=8)
        app.progress.set(0)
        app.progress.grid(row=1, column=0, padx=14, pady=(0, 4), sticky="ew")
        ctk.CTkLabel(self, textvariable=app.progress_detail_var, anchor="w").grid(
            row=2, column=0, padx=14, pady=(0, 8), sticky="ew"
        )


class ActionBar(ctk.CTkFrame):
    def __init__(self, master, app: "YouTubeToMP3App") -> None:
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(6, weight=1)
        app.download_button = ctk.CTkButton(self, text="Download Audio MP3", width=170, height=34, command=app._start_download)
        app.download_button.grid(row=0, column=0, padx=(0, 8), pady=4)
        ctk.CTkButton(self, text="Add to Queue", width=105, height=34, fg_color="#4b5563", hover_color="#374151", command=app._add_to_queue).grid(
            row=0, column=1, padx=(0, 10), pady=8
        )
        app.cancel_button = ctk.CTkButton(self, text="Stop", width=75, height=34, fg_color="#9b2c2c", hover_color="#7f1d1d", command=app._cancel_download)
        app.cancel_button.grid(row=0, column=2, padx=(0, 8), pady=4)
        app.cancel_button.grid_remove()
        app.clear_button = ctk.CTkButton(self, text="Clear", width=75, height=34, fg_color="#4b5563", hover_color="#374151", command=app._clear_completed)
        app.clear_button.grid(row=0, column=3, padx=(0, 8), pady=4)
        app.clear_button.grid_remove()
        app.open_file_button = ctk.CTkButton(self, text="Open File", width=90, height=34, command=app._open_downloaded_file)
        app.open_file_button.grid(row=0, column=4, padx=(0, 8), pady=4)
        app.open_file_button.grid_remove()
        app.open_folder_button = ctk.CTkButton(self, text="Open Folder", width=100, height=34, command=app._open_downloaded_folder)
        app.open_folder_button.grid(row=0, column=5, pady=4)
        app.open_folder_button.grid_remove()


class QueueHistoryTabs(ctk.CTkTabview):
    def __init__(self, master, app: "YouTubeToMP3App") -> None:
        super().__init__(master)
        self.app = app
        self.queue_tab = self.add("Queue")
        self.history_tab = self.add("History")
        self.settings_tab = self.add("Settings")
        for tab in [self.queue_tab, self.history_tab, self.settings_tab]:
            tab.grid_columnconfigure(0, weight=1)
            tab.grid_rowconfigure(1, weight=1)
        self.settings_tab.grid_rowconfigure(0, weight=1)
        self._build_queue()
        self._build_history()
        self._build_settings()

    def _build_queue(self) -> None:
        controls = ctk.CTkFrame(self.queue_tab, fg_color="transparent")
        controls.grid(row=0, column=0, padx=10, pady=8, sticky="ew")
        controls.grid_columnconfigure(4, weight=1)
        self.app.queue_count_label = ctk.CTkLabel(controls, text="Queue (0)", font=ctk.CTkFont(weight="bold"))
        self.app.queue_count_label.grid(row=0, column=0, padx=(0, 12), sticky="w")
        ctk.CTkButton(controls, text="Start Queue", width=105, command=lambda: self.app._start_download(prefer_typed_url=False)).grid(row=0, column=1, padx=(0, 8))
        ctk.CTkButton(controls, text="Pause Queue", width=105, state="disabled").grid(row=0, column=2, padx=(0, 8))
        ctk.CTkButton(controls, text="Clear Completed", width=120, command=self.app._clear_completed).grid(row=0, column=3, padx=(0, 8))
        ctk.CTkButton(controls, text="Clear Queue", width=100, fg_color="#9b2c2c", hover_color="#7f1d1d", command=self.app._clear_queue).grid(row=0, column=5)
        self.app.queue_box = ctk.CTkTextbox(self.queue_tab, height=180)
        self.app.queue_box.grid(row=1, column=0, padx=10, pady=(0, 10), sticky="nsew")

    def _build_history(self) -> None:
        self.app.history_count_label = ctk.CTkLabel(self.history_tab, text="History (0)", font=ctk.CTkFont(weight="bold"))
        self.app.history_count_label.grid(row=0, column=0, padx=10, pady=8, sticky="w")
        self.app.history_box = ctk.CTkTextbox(self.history_tab, height=180)
        self.app.history_box.grid(row=1, column=0, padx=10, pady=(0, 10), sticky="nsew")

    def _build_settings(self) -> None:
        panel = ctk.CTkFrame(self.settings_tab, fg_color="transparent")
        panel.grid(row=0, column=0, padx=10, pady=8, sticky="nsew")
        panel.grid_columnconfigure(0, weight=1)
        panel.grid_rowconfigure(1, weight=1)

        self.settings_page_var = tk.StringVar(value="Files")
        ctk.CTkSegmentedButton(
            panel,
            values=["Files", "Audio", "Video", "General"],
            variable=self.settings_page_var,
            command=self._show_settings_page,
            width=360,
        ).grid(row=0, column=0, padx=8, pady=(0, 8))

        pages = ctk.CTkFrame(panel, fg_color="transparent")
        pages.grid(row=1, column=0, padx=0, pady=0, sticky="nsew")
        pages.grid_columnconfigure(0, weight=1)
        pages.grid_rowconfigure(0, weight=1)
        pages.configure(height=190)
        pages.grid_propagate(False)
        self.settings_pages: dict[str, ctk.CTkFrame] = {}
        for name in ["Files", "Audio", "Video", "General"]:
            page = ctk.CTkFrame(pages, fg_color="transparent")
            page.grid_columnconfigure((0, 1), weight=1)
            page.grid_rowconfigure(0, weight=1)
            page.configure(height=190)
            page.grid_propagate(False)
            self.settings_pages[name] = page

        files = self.settings_pages["Files"]
        default_folder = Card(files, "Default Download Folder")
        default_folder.grid(row=0, column=0, padx=8, pady=8, sticky="nsew")
        default_folder.grid_columnconfigure(0, weight=1)
        ctk.CTkEntry(default_folder, textvariable=self.app.default_folder_var, height=34).grid(row=1, column=0, padx=14, pady=(4, 10), sticky="ew")
        ctk.CTkButton(default_folder, text="Browse", width=90, command=self.app._choose_default_folder).grid(row=1, column=1, padx=(0, 8), pady=(4, 10))
        ctk.CTkButton(default_folder, text="Open Folder", width=110, command=lambda: open_folder(self.app.default_folder_var.get())).grid(
            row=1, column=2, padx=(0, 14), pady=(4, 10)
        )
        FilenameCard(files, self.app).grid(row=0, column=1, padx=8, pady=8, sticky="nsew")

        audio_options = Card(self.settings_pages["Audio"], "Audio Options")
        audio_options.grid(row=0, column=0, padx=8, pady=8, sticky="nsew")
        audio_options.grid_columnconfigure((0, 1), weight=1)
        ctk.CTkCheckBox(audio_options, text="Normalize volume", variable=self.app.normalize_var, command=self.app._save_settings).grid(row=1, column=0, padx=14, pady=(0, 8), sticky="w")
        ctk.CTkCheckBox(audio_options, text="Preserve metadata", variable=self.app.preserve_metadata_var, command=self.app._save_settings).grid(row=1, column=1, padx=14, pady=(0, 8), sticky="w")
        ctk.CTkCheckBox(audio_options, text="Embed thumbnail", variable=self.app.embed_thumbnail_var, command=self.app._save_settings).grid(row=2, column=0, padx=14, pady=(0, 8), sticky="w")
        ctk.CTkCheckBox(audio_options, text="Delete temporary files", variable=self.app.delete_temp_var, command=self.app._save_settings).grid(row=2, column=1, padx=14, pady=(0, 12), sticky="w")

        video_options = Card(self.settings_pages["Video"], "Video Options")
        video_options.grid(row=0, column=0, padx=8, pady=8, sticky="nsew")
        video_options.grid_columnconfigure((0, 1), weight=1)
        ctk.CTkLabel(video_options, text="Codec").grid(row=1, column=0, padx=14, pady=(0, 4), sticky="w")
        ctk.CTkOptionMenu(video_options, values=VIDEO_CODECS, variable=self.app.video_codec_var).grid(row=2, column=0, padx=14, pady=(0, 8), sticky="ew")
        ctk.CTkLabel(video_options, text="Frame rate").grid(row=1, column=1, padx=14, pady=(0, 4), sticky="w")
        ctk.CTkOptionMenu(video_options, values=VIDEO_FRAME_RATES, variable=self.app.frame_rate_var).grid(row=2, column=1, padx=14, pady=(0, 8), sticky="ew")
        ctk.CTkLabel(video_options, text="Codec and frame-rate preferences are saved for later fine tuning. Container, quality, and audio track are active now.", wraplength=560, justify="left").grid(
            row=3, column=0, columnspan=2, padx=14, pady=(0, 12), sticky="ew"
        )

        general = Card(self.settings_pages["General"], "General")
        general.grid(row=0, column=0, padx=8, pady=8, sticky="nsew")
        ctk.CTkCheckBox(general, text="Automatically fetch pasted URLs", variable=self.app.auto_fetch_var, command=self.app._save_settings).grid(
            row=1, column=0, padx=14, pady=(0, 8), sticky="w"
        )
        ctk.CTkCheckBox(general, text="Show thumbnails", variable=self.app.show_thumbnails_var, command=self.app._save_settings).grid(
            row=2, column=0, padx=14, pady=(0, 8), sticky="w"
        )
        ctk.CTkLabel(general, text="FFmpeg and yt-dlp use your system PATH.", anchor="w").grid(
            row=3, column=0, padx=14, pady=(0, 12), sticky="ew"
        )

        self._show_settings_page("Files")

        buttons = ctk.CTkFrame(panel, fg_color="transparent")
        buttons.grid(row=2, column=0, padx=8, pady=(4, 0), sticky="ew")
        buttons.grid_columnconfigure(0, weight=1)
        ctk.CTkButton(buttons, text="Save", command=self.app._save_settings).grid(row=0, column=1, padx=6)
        ctk.CTkButton(buttons, text="Cancel", fg_color="#4b5563", hover_color="#374151", command=self.app._load_settings_into_ui).grid(row=0, column=2, padx=6)
        ctk.CTkButton(buttons, text="Restore Defaults", fg_color="#4b5563", hover_color="#374151", command=self.app._restore_defaults).grid(row=0, column=3, padx=6)

    def _show_settings_page(self, selected: str) -> None:
        for name, page in self.settings_pages.items():
            if name == selected:
                page.grid(row=0, column=0, sticky="nsew")
            else:
                page.grid_forget()


class YouTubeToMP3App(ctk.CTk):
    def __init__(self) -> None:
        self.settings_manager = SettingsManager()
        self.settings = self.settings_manager.settings
        ctk.set_appearance_mode(self.settings.theme)
        ctk.set_default_color_theme("blue")
        super().__init__()

        self.title("YouTube Media Downloader")
        self.geometry("1180x860")
        self.minsize(980, 740)
        self.resizable(False, False)

        self.downloader = Downloader()
        self.event_queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self.queue_items: list[dict[str, str]] = []
        self.next_queue_item_id = 1
        self.video_info: VideoInfo | None = None
        self.current_output_path: str | None = None
        self.active_output_path: Path | None = None
        self.download_thread: threading.Thread | None = None
        self.download_process: mp.Process | None = None
        self.download_process_queue: mp.Queue | None = None
        self.cancel_requested = False

        self._build_variables()
        self._build_layout()
        self._load_settings_into_ui()
        self._refresh_history()
        self._refresh_queue()
        self.after(100, self._process_events)

    def _build_variables(self) -> None:
        self.url_var = tk.StringVar()
        self.theme_var = tk.StringVar(value=self.settings.theme)
        self.status_var = tk.StringVar(value="Ready")
        self.status_badge_var = tk.StringVar(value="Ready")
        self.mode_var = tk.StringVar(value=DownloadMode.AUDIO.value)
        self.audio_format_var = tk.StringVar(value=self.settings.default_audio_format)
        self.bitrate_var = tk.StringVar(value=self.settings.default_bitrate)
        self.normalize_var = tk.BooleanVar(value=self.settings.normalize_audio)
        self.preserve_metadata_var = tk.BooleanVar(value=self.settings.preserve_metadata)
        self.embed_thumbnail_var = tk.BooleanVar(value=self.settings.embed_thumbnail)
        self.delete_temp_var = tk.BooleanVar(value=self.settings.delete_temp_files)
        self.video_container_var = tk.StringVar(value=self.settings.default_video_container)
        self.video_quality_var = tk.StringVar(value=self.settings.default_video_resolution)
        self.frame_rate_var = tk.StringVar(value=self.settings.default_frame_rate)
        self.video_codec_var = tk.StringVar(value=self.settings.default_video_codec)
        self.video_audio_track_var = tk.StringVar(value="Best available")
        self.output_folder_var = tk.StringVar(value=self.settings.default_download_folder)
        self.default_folder_var = tk.StringVar(value=self.settings.default_download_folder)
        self.use_default_folder_var = tk.BooleanVar(value=True)
        self.filename_format_var = tk.StringVar(value=self.settings.filename_format)
        self.custom_template_var = tk.StringVar(value=self.settings.custom_filename_template)
        self.filename_preview_var = tk.StringVar(value="Preview: Example Video.mp3")
        self.progress_detail_var = tk.StringVar(value="Waiting for a download.")
        self.auto_fetch_var = tk.BooleanVar(value=self.settings.auto_fetch_pasted_urls)
        self.show_thumbnails_var = tk.BooleanVar(value=self.settings.show_thumbnails)

    def _build_layout(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        Header(self, self).grid(row=0, column=0, sticky="ew")
        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.grid(row=1, column=0, padx=18, pady=16, sticky="nsew")
        self.body.grid_columnconfigure((0, 1), weight=1, uniform="main")
        self.body.grid_rowconfigure(3, weight=3)

        UrlInputCard(self.body, self).grid(row=0, column=0, columnspan=2, pady=(0, 12), sticky="ew")
        self.preview_card = MediaPreviewCard(self.body, self)
        self.preview_card.grid(row=1, column=0, padx=(0, 8), pady=(0, 8), sticky="nsew")
        self.options_card = ModeOptionsCard(self.body, self)
        self.options_card.grid(row=1, column=1, padx=(8, 0), pady=(0, 8), sticky="nsew")
        ProgressCard(self.body, self).grid(row=2, column=0, padx=(0, 8), pady=(0, 4), sticky="ew")
        ActionBar(self.body, self).grid(row=2, column=1, padx=(8, 0), pady=(0, 4), sticky="ew")
        self.tabs = QueueHistoryTabs(self.body, self)
        self.tabs.grid(row=3, column=0, columnspan=2, pady=(4, 0), sticky="nsew")
        ctk.CTkLabel(self.body, textvariable=self.status_var, anchor="w").grid(row=4, column=0, columnspan=2, pady=(8, 0), sticky="ew")

    def _show_settings_tab(self) -> None:
        self.tabs.set("Settings")

    def _mode_changed(self) -> None:
        if hasattr(self, "options_card"):
            if self.mode_var.get() == DownloadMode.VIDEO.value:
                self.options_card.show_video()
            else:
                self.options_card.show_audio()
        self._update_primary_button()
        self._update_filename_preview()

    def _update_primary_button(self) -> None:
        if self.mode_var.get() == DownloadMode.VIDEO.value:
            text = f"Download Video {self.video_container_var.get()}"
        else:
            text = f"Download Audio {self.audio_format_var.get()}"
        self.download_button.configure(text=text)

    def _paste_url(self) -> None:
        try:
            self.url_var.set(self.clipboard_get().strip())
            if self.auto_fetch_var.get() and self._looks_like_url(self.url_var.get()):
                self._fetch_info_async()
        except tk.TclError:
            self._set_status("Clipboard is empty.", "Ready")

    def _fetch_info_async(self) -> None:
        url = self.url_var.get().strip()
        if not self._validate_url(url):
            return
        self._set_status("Fetching media information...", "Fetching")
        threading.Thread(target=self._fetch_info_worker, args=(url,), daemon=True).start()

    def _fetch_info_worker(self, url: str) -> None:
        try:
            self.event_queue.put(("info", self.downloader.fetch_info(url)))
        except Exception as exc:
            self.event_queue.put(("error", self._friendly_error(exc)))

    def _add_to_queue(self) -> None:
        url = self.url_var.get().strip()
        if not self._validate_url(url):
            return
        item_id = str(self.next_queue_item_id)
        self.next_queue_item_id += 1
        self.queue_items.append(self._make_queue_item(item_id, url, "Fetching title..."))
        self._refresh_queue()
        self.url_var.set("")
        self._set_status("Added to queue. Fetching title...", "Ready")
        threading.Thread(target=self._fetch_queue_title_worker, args=(item_id, url), daemon=True).start()

    def _make_queue_item(self, item_id: str, url: str, title: str) -> dict[str, str]:
        return {
            "id": item_id,
            "url": url,
            "title": title,
            "mode": self.mode_var.get(),
            "format": self.audio_format_var.get() if self.mode_var.get() == DownloadMode.AUDIO.value else self.video_container_var.get(),
            "quality": self.bitrate_var.get() if self.mode_var.get() == DownloadMode.AUDIO.value else self.video_quality_var.get(),
            "folder": self.output_folder_var.get(),
            "status": "Queued",
            "thumbnail": "",
        }

    def _fetch_queue_title_worker(self, item_id: str, url: str) -> None:
        try:
            info = self.downloader.fetch_info(url)
            self.event_queue.put(("queue_title", {"id": item_id, "title": info.title, "thumbnail": info.thumbnail}))
        except Exception:
            self.event_queue.put(("queue_title", {"id": item_id, "title": "Title unavailable", "thumbnail": ""}))

    def _start_download(self, prefer_typed_url: bool = True) -> None:
        if self.download_process and self.download_process.is_alive():
            return
        is_video = self.mode_var.get() == DownloadMode.VIDEO.value
        if not is_video and self.audio_format_var.get() != "MP3":
            messagebox.showinfo("Coming soon", "MP3 downloading is currently implemented. Other audio formats are prepared in the UI.")
            return
        if not ffmpeg_available():
            messagebox.showerror("Missing FFmpeg", "FFmpeg was not found on your PATH. Install FFmpeg before downloading media.")
            return

        typed_url = self.url_var.get().strip()
        if prefer_typed_url and typed_url:
            url = typed_url
        elif self.queue_items:
            item = self.queue_items.pop(0)
            url = item["url"]
            self.url_var.set(url)
            self._refresh_queue()
            self._set_status(f"Preparing queued download: {item.get('title', url)}", "Fetching")
        else:
            url = ""
        if not self._validate_url(url):
            return
        folder = self.output_folder_var.get().strip() or self.default_folder_var.get().strip()
        if not folder:
            messagebox.showerror("No folder selected", "Choose a folder or set a default download folder.")
            return
        self._set_downloading_state(True)
        self.progress.set(0)
        self.progress_detail_var.set("Preparing download...")
        self.current_output_path = None
        self.download_thread = threading.Thread(target=self._download_worker, args=(url, folder), daemon=True)
        self.download_thread.start()

    def _download_worker(self, url: str, folder: str) -> None:
        try:
            info = self.video_info if self.video_info and self.video_info.webpage_url == url else self.downloader.fetch_info(url)
            self.event_queue.put(("active_info", info))
            output_format = self.video_container_var.get() if self.mode_var.get() == DownloadMode.VIDEO.value else "mp3"
            output_path = self.downloader.get_output_path(
                info,
                folder,
                self.filename_format_var.get(),
                overwrite=True,
                custom_filename_template=self.custom_template_var.get(),
                output_format=output_format,
            )
            self.active_output_path = output_path
            if output_path.exists():
                self.event_queue.put(("confirm_overwrite", str(output_path)))
                return
            self._start_download_process(url, folder, False, info.title)
        except Exception as exc:
            self.event_queue.put(("error", self._friendly_error(exc)))

    def _download_with_overwrite(self, path: str) -> None:
        url = self.url_var.get().strip()
        folder = str(Path(path).parent)
        self._set_downloading_state(True)
        self.download_thread = threading.Thread(target=self._download_overwrite_worker, args=(url, folder), daemon=True)
        self.download_thread.start()

    def _download_overwrite_worker(self, url: str, folder: str) -> None:
        try:
            info = self.video_info if self.video_info and self.video_info.webpage_url == url else self.downloader.fetch_info(url)
            self.event_queue.put(("active_info", info))
            output_format = self.video_container_var.get() if self.mode_var.get() == DownloadMode.VIDEO.value else "mp3"
            output_path = self.downloader.get_output_path(
                info,
                folder,
                self.filename_format_var.get(),
                overwrite=True,
                custom_filename_template=self.custom_template_var.get(),
                output_format=output_format,
            )
            self.active_output_path = output_path
            self._start_download_process(url, folder, True, info.title)
        except Exception as exc:
            self.event_queue.put(("error", self._friendly_error(exc)))

    def _start_download_process(self, url: str, folder: str, overwrite: bool, title: str) -> None:
        bitrate = self.bitrate_var.get().replace(" ", "")
        if bitrate == "Auto":
            bitrate = "192kbps"
        options = {
            "url": url,
            "folder": folder,
            "bitrate": bitrate,
            "filename_format": self.filename_format_var.get(),
            "normalize_audio": self.normalize_var.get(),
            "overwrite": overwrite,
            "title": title,
            "custom_filename_template": self.custom_template_var.get(),
            "media_type": self.mode_var.get(),
            "video_container": self.video_container_var.get(),
            "video_quality": self.video_quality_var.get(),
            "video_audio_track": self.video_audio_track_var.get(),
        }
        self.cancel_requested = False
        self.download_process_queue = mp.Queue()
        self.download_process = mp.Process(target=run_download_process, args=(options, self.download_process_queue))
        self.download_process.start()
        threading.Thread(target=self._drain_download_process_queue, daemon=True).start()

    def _drain_download_process_queue(self) -> None:
        if not self.download_process or not self.download_process_queue:
            return
        process = self.download_process
        result_queue = self.download_process_queue
        got_terminal_event = False
        while process.is_alive() or not result_queue.empty():
            try:
                event, payload = result_queue.get(timeout=0.2)
            except queue.Empty:
                continue
            if event in {"done", "cancelled", "error"}:
                got_terminal_event = True
            if event != "process_finished":
                self.event_queue.put((event, payload))
        process.join(timeout=1)
        if self.cancel_requested and not process.is_alive():
            self.event_queue.put(("cancelled", "Download cancelled and process stopped."))
        elif process.exitcode not in (0, None) and not got_terminal_event:
            self.event_queue.put(("error", f"Download process exited unexpectedly with code {process.exitcode}."))

    def _cancel_download(self) -> None:
        self.cancel_requested = True
        if self.download_process and self.download_process.is_alive():
            self._terminate_download_process_tree()
            threading.Thread(target=self._confirm_download_process_stopped, daemon=True).start()
        self._set_status("Cancelling...", "Downloading")

    def _terminate_download_process_tree(self) -> None:
        if not self.download_process or self.download_process.pid is None:
            return
        subprocess.run(["taskkill", "/PID", str(self.download_process.pid), "/T", "/F"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)

    def _confirm_download_process_stopped(self) -> None:
        if not self.download_process:
            return
        self.download_process.join(timeout=3)
        if self.download_process.is_alive():
            self._terminate_download_process_tree()
            self.download_process.join(timeout=2)

    def _process_events(self) -> None:
        try:
            while True:
                event, payload = self.event_queue.get_nowait()
                if event == "info":
                    self._show_info(payload)  # type: ignore[arg-type]
                elif event == "active_info":
                    self._show_active_info(payload)  # type: ignore[arg-type]
                elif event == "queue_title":
                    self._update_queue_title(payload)  # type: ignore[arg-type]
                elif event == "progress":
                    self._update_progress(payload)  # type: ignore[arg-type]
                elif event == "done":
                    self._download_done(payload)  # type: ignore[arg-type]
                elif event == "cancelled":
                    self._set_status(str(payload), "Ready")
                    self._set_downloading_state(False)
                    self._cleanup_active_partial_files()
                    self.download_process = None
                    self.download_process_queue = None
                elif event == "confirm_overwrite":
                    self._confirm_overwrite(str(payload))
                elif event == "error":
                    self._set_status(str(payload), "Error")
                    messagebox.showerror("Download error", str(payload))
                    self._set_downloading_state(False)
                    self.download_process = None
                    self.download_process_queue = None
                    self._continue_queue_or_stop()
        except queue.Empty:
            pass
        self.after(100, self._process_events)

    def _show_info(self, info: VideoInfo) -> None:
        self.video_info = info
        self.preview_card.show_info(info)
        self._update_filename_preview()
        self._set_status("Media information loaded.", "Ready")

    def _show_active_info(self, info: VideoInfo) -> None:
        self.video_info = info
        self.preview_card.show_info(info)
        self._set_status(f"Downloading: {info.title}", "Downloading")

    def _update_progress(self, data: dict) -> None:
        status = data.get("status")
        if status == "downloading":
            total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
            downloaded = data.get("downloaded_bytes") or 0
            percent = min(downloaded / total, 1) if total else 0
            self.progress.set(percent)
            speed = data.get("_speed_str", "").strip() or "-"
            eta = data.get("_eta_str", "").strip() or "-"
            filename = Path(data.get("filename") or "").name
            size_text = f"{self._format_bytes(downloaded)} / {self._format_bytes(total)}" if total else self._format_bytes(downloaded)
            stream_label = "video stream" if self.mode_var.get() == DownloadMode.VIDEO.value else "audio stream"
            self.progress_detail_var.set(f"Downloading {stream_label}  {percent:.0%} - {size_text} - {speed} - {eta} remaining - {filename}")
            self._set_status("Downloading...", "Downloading")
        elif status == "finished":
            self.progress.set(1)
            converting_label = "Merging video..." if self.mode_var.get() == DownloadMode.VIDEO.value else "Converting to MP3..."
            self.progress_detail_var.set(converting_label)
            self._set_status(converting_label, "Converting")

    def _download_done(self, payload: dict[str, str]) -> None:
        self.current_output_path = payload["path"]
        self.active_output_path = None
        self.download_process = None
        self.download_process_queue = None
        self._set_downloading_state(False)
        self.progress.set(1)
        self.progress_detail_var.set(f"Complete - {Path(self.current_output_path).name}")
        self._set_status(f"Completed: {Path(self.current_output_path).name}", "Complete")
        self.settings_manager.add_history_item(
            {
                "title": payload.get("title", Path(self.current_output_path).stem),
                "url": payload.get("url", ""),
                "path": self.current_output_path,
                "format": self.audio_format_var.get() if self.mode_var.get() == DownloadMode.AUDIO.value else self.video_container_var.get(),
                "quality": self.bitrate_var.get() if self.mode_var.get() == DownloadMode.AUDIO.value else self.video_quality_var.get(),
            }
        )
        self._refresh_history()
        self._continue_queue_or_stop()

    def _confirm_overwrite(self, path: str) -> None:
        self._set_downloading_state(False)
        if messagebox.askyesno("File exists", f"{Path(path).name} already exists. Overwrite it?"):
            self._download_with_overwrite(path)
        else:
            self._set_status("Download skipped to avoid overwriting.", "Ready")
            self._continue_queue_or_stop()

    def _set_downloading_state(self, downloading: bool) -> None:
        if downloading:
            self.download_button.configure(state="disabled")
            self.cancel_button.grid()
            self.open_file_button.grid_remove()
            self.open_folder_button.grid_remove()
            self.clear_button.grid_remove()
        else:
            self.download_button.configure(state="normal")
            self.cancel_button.grid_remove()
            if self.current_output_path:
                self.open_file_button.grid()
                self.open_folder_button.grid()
                self.clear_button.grid()

    def _continue_queue_or_stop(self) -> None:
        if self.queue_items:
            self._set_status("Moving to next queued download...", "Ready")
            self.after(600, lambda: self._start_download(prefer_typed_url=False))

    def _refresh_queue(self) -> None:
        self.queue_count_label.configure(text=f"Queue ({len(self.queue_items)})")
        self.queue_box.configure(state="normal")
        self.queue_box.delete("1.0", "end")
        for index, item in enumerate(self.queue_items, start=1):
            self.queue_box.insert(
                "end",
                f"{index}. {item['title']}\n"
                f"   {item['mode']} | {item['format']} | {item['quality']} | {item['status']}\n"
                f"   Folder: {item['folder']}\n"
                "   Actions: Pause / Resume / Cancel / Retry / Remove (Coming soon)\n\n",
            )
        self.queue_box.configure(state="disabled")

    def _refresh_history(self) -> None:
        self.history_count_label.configure(text=f"History ({len(self.settings.history)})")
        self.history_box.configure(state="normal")
        self.history_box.delete("1.0", "end")
        for item in self.settings.history:
            path = item.get("path", "")
            size = self._file_size(path)
            self.history_box.insert(
                "end",
                f"{item.get('title', 'Audio')}\n"
                f"   Format: {item.get('format', 'MP3')} | Quality: {item.get('quality', '')} | Size: {size}\n"
                f"   Output: {path}\n"
                "   Actions: Open File / Open Folder / Download Again / Remove from History\n\n",
            )
        self.history_box.configure(state="disabled")

    def _update_queue_title(self, payload: dict[str, str]) -> None:
        for item in self.queue_items:
            if item["id"] == payload["id"]:
                item["title"] = payload["title"]
                item["thumbnail"] = payload.get("thumbnail", "")
                break
        self._refresh_queue()

    def _choose_folder(self) -> None:
        folder = filedialog.askdirectory(title="Choose download folder")
        if folder:
            self.use_default_folder_var.set(False)
            self.output_folder_var.set(folder)

    def _choose_default_folder(self) -> None:
        folder = filedialog.askdirectory(title="Choose default download folder")
        if folder:
            self.default_folder_var.set(folder)
            if self.use_default_folder_var.get():
                self.output_folder_var.set(folder)
            self._save_settings()

    def _toggle_default_folder(self) -> None:
        if self.use_default_folder_var.get():
            self.output_folder_var.set(self.default_folder_var.get())

    def _open_selected_folder(self) -> None:
        open_folder(self.output_folder_var.get())

    def _open_downloaded_file(self) -> None:
        if self.current_output_path:
            open_file(self.current_output_path)

    def _open_downloaded_folder(self) -> None:
        if self.current_output_path:
            open_folder(self.current_output_path)

    def _clear_completed(self) -> None:
        self.current_output_path = None
        self.progress.set(0)
        self.progress_detail_var.set("Waiting for a download.")
        self.open_file_button.grid_remove()
        self.open_folder_button.grid_remove()
        self.clear_button.grid_remove()
        self._set_status("Ready", "Ready")

    def _clear_queue(self) -> None:
        self.queue_items.clear()
        self._refresh_queue()

    def _save_settings(self) -> None:
        self.settings.default_download_folder = self.default_folder_var.get().strip() or str(Path.home() / "Downloads")
        self.settings.theme = self.theme_var.get()
        self.settings.filename_format = self.filename_format_var.get()
        self.settings.custom_filename_template = self.custom_template_var.get()
        self.settings.default_audio_format = self.audio_format_var.get()
        self.settings.default_bitrate = self.bitrate_var.get()
        self.settings.normalize_audio = self.normalize_var.get()
        self.settings.preserve_metadata = self.preserve_metadata_var.get()
        self.settings.embed_thumbnail = self.embed_thumbnail_var.get()
        self.settings.delete_temp_files = self.delete_temp_var.get()
        self.settings.default_video_container = self.video_container_var.get()
        self.settings.default_video_resolution = self.video_quality_var.get()
        self.settings.default_video_codec = self.video_codec_var.get()
        self.settings.default_frame_rate = self.frame_rate_var.get()
        self.settings.auto_fetch_pasted_urls = self.auto_fetch_var.get()
        self.settings.show_thumbnails = self.show_thumbnails_var.get()
        self.settings.show_download_console = False
        self.settings_manager.save()
        self._set_status("Settings saved.", "Ready")

    def _load_settings_into_ui(self) -> None:
        self.default_folder_var.set(self.settings.default_download_folder)
        self.output_folder_var.set(self.settings.default_download_folder)
        self.theme_var.set(self.settings.theme)
        self.filename_format_var.set(self.settings.filename_format)
        self.custom_template_var.set(self.settings.custom_filename_template)
        self.audio_format_var.set(self.settings.default_audio_format)
        self.bitrate_var.set(self.settings.default_bitrate)
        self.normalize_var.set(self.settings.normalize_audio)
        self.preserve_metadata_var.set(self.settings.preserve_metadata)
        self.embed_thumbnail_var.set(self.settings.embed_thumbnail)
        self.delete_temp_var.set(self.settings.delete_temp_files)
        self.auto_fetch_var.set(self.settings.auto_fetch_pasted_urls)
        self.show_thumbnails_var.set(self.settings.show_thumbnails)
        self._mode_changed()

    def _restore_defaults(self) -> None:
        self.default_folder_var.set(str(Path.home() / "Downloads"))
        self.output_folder_var.set(str(Path.home() / "Downloads"))
        self.filename_format_var.set("Title")
        self.custom_template_var.set("{channel} - {title}")
        self.audio_format_var.set("MP3")
        self.bitrate_var.set("192 kbps")
        self.normalize_var.set(False)
        self.preserve_metadata_var.set(True)
        self.embed_thumbnail_var.set(True)
        self.delete_temp_var.set(True)
        self._update_filename_preview()

    def _change_theme(self, theme: str) -> None:
        ctk.set_appearance_mode(theme)
        self._save_settings()

    def _update_filename_preview(self) -> None:
        title = self.video_info.title if self.video_info else "Example Video"
        channel = self.video_info.channel if self.video_info else "Example Channel"
        date = self.video_info.upload_date if self.video_info else "20260715"
        media_id = self.video_info.media_id if self.video_info else "abc123"
        resolution = self.video_info.resolution if self.video_info else "1080p"
        extension = self.audio_format_var.get().lower() if self.mode_var.get() == DownloadMode.AUDIO.value else self.video_container_var.get().lower()
        from app.utils import build_filename_from_template

        filename = build_filename_from_template(
            title,
            channel,
            date,
            self.filename_format_var.get(),
            media_id=media_id,
            resolution=resolution,
            output_format=extension,
            custom_template=self.custom_template_var.get(),
        )
        self.filename_preview_var.set(f"Preview: {filename}.{extension}")

    def _set_status(self, message: str, badge: str | None = None) -> None:
        self.status_var.set(message)
        if badge:
            self.status_badge_var.set(badge)

    def _validate_url(self, url: str) -> bool:
        if not url:
            messagebox.showwarning("Missing URL", "Enter a video URL first.")
            return False
        if not self._looks_like_url(url):
            messagebox.showwarning("Invalid URL", "Enter a valid YouTube URL.")
            return False
        return True

    def _looks_like_url(self, url: str) -> bool:
        return "youtube.com" in url or "youtu.be" in url

    def _cleanup_active_partial_files(self) -> None:
        if not self.active_output_path:
            return
        for candidate in self.active_output_path.parent.glob(f"{self.active_output_path.stem}*"):
            if candidate.suffix.lower() in {".part", ".ytdl", ".webm", ".m4a", ".temp", ".tmp"}:
                candidate.unlink(missing_ok=True)
        self.active_output_path = None

    def _format_bytes(self, value: int) -> str:
        size = float(value or 0)
        for unit in ["B", "KB", "MB", "GB"]:
            if size < 1024:
                return f"{size:.1f} {unit}"
            size /= 1024
        return f"{size:.1f} TB"

    def _file_size(self, path: str) -> str:
        try:
            return self._format_bytes(Path(path).stat().st_size)
        except OSError:
            return "Unknown"

    def _friendly_error(self, exc: Exception) -> str:
        message = re.sub(r"\x1b\[[0-9;]*m|\]\d+;\d+m", "", str(exc)).strip()
        lowered = message.lower()
        if "ffmpeg" in lowered:
            return "FFmpeg is missing or could not convert the audio. Install FFmpeg and make sure it is on PATH."
        if "403" in lowered or "forbidden" in lowered:
            return "YouTube rejected the download request with HTTP 403 Forbidden. Update yt-dlp, then try again."
        if "private" in lowered:
            return "This video appears to be private or unavailable."
        if "unsupported url" in lowered or "invalid url" in lowered:
            return "The URL is not valid or is not supported."
        if "network" in lowered or "timed out" in lowered or "unable to download" in lowered:
            return "Network error while contacting YouTube. Check your connection and try again."
        return message or "Something went wrong."
