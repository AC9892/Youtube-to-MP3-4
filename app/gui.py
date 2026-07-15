from __future__ import annotations

import queue
import multiprocessing as mp
import re
import subprocess
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk
import requests
from PIL import Image

from app.downloader import Downloader, VideoInfo, run_download_process
from app.settings import SettingsManager
from app.utils import ffmpeg_available, open_file, open_folder


BITRATES = ["128kbps", "192kbps", "256kbps", "320kbps"]
FILENAME_FORMATS = ["Title", "Title - Channel", "Title - Date"]


class YouTubeToMP3App(ctk.CTk):
    def __init__(self) -> None:
        self.settings_manager = SettingsManager()
        self.settings = self.settings_manager.settings
        ctk.set_appearance_mode(self.settings.theme)
        ctk.set_default_color_theme("blue")

        super().__init__()

        self.title("YouTube to MP3")
        self.geometry("1040x720")
        self.minsize(900, 620)

        self.downloader = Downloader()
        self.event_queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self.queue_items: list[dict[str, str]] = []
        self.next_queue_item_id = 1
        self.current_output_path: str | None = None
        self.selected_folder = tk.StringVar(value="")
        self.video_info: VideoInfo | None = None
        self.download_thread: threading.Thread | None = None
        self.download_process: mp.Process | None = None
        self.download_process_queue: mp.Queue | None = None
        self.active_output_path: Path | None = None
        self.cancel_requested = False
        self.console_process: subprocess.Popen | None = None
        self.console_log_path = self.settings_manager.config_dir / "download.log"
        self.show_console_for_current_download = False

        self._build_variables()
        self._build_layout()
        self._refresh_history()
        self.after(100, self._process_events)

    def _build_variables(self) -> None:
        self.url_var = tk.StringVar()
        self.bitrate_var = tk.StringVar(value="192kbps")
        self.status_var = tk.StringVar(value="Ready")
        self.default_folder_var = tk.StringVar(value=self.settings.default_download_folder)
        self.theme_var = tk.StringVar(value=self.settings.theme)
        self.filename_format_var = tk.StringVar(value=self.settings.filename_format)
        self.normalize_var = tk.BooleanVar(value=self.settings.normalize_audio)
        self.console_output_var = tk.BooleanVar(value=False)
        self.auto_fetch_var = tk.BooleanVar(value=True)

    def _build_layout(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=0)
        self.grid_rowconfigure(1, weight=1)

        self._build_header()
        self._build_main_panel()
        self._build_settings_panel()

    def _build_header(self) -> None:
        header = ctk.CTkFrame(self, corner_radius=0)
        header.grid(row=0, column=0, columnspan=2, sticky="ew")
        header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header,
            text="YouTube to MP3",
            font=ctk.CTkFont(size=24, weight="bold"),
        ).grid(row=0, column=0, padx=20, pady=16, sticky="w")

        ctk.CTkSegmentedButton(
            header,
            values=["Light", "Dark", "System"],
            variable=self.theme_var,
            command=self._change_theme,
        ).grid(row=0, column=1, padx=20, pady=16, sticky="e")

    def _build_main_panel(self) -> None:
        main = ctk.CTkFrame(self, fg_color="transparent")
        main.grid(row=1, column=0, padx=20, pady=20, sticky="nsew")
        main.grid_columnconfigure(0, weight=1)
        main.grid_rowconfigure(4, weight=1)

        input_row = ctk.CTkFrame(main)
        input_row.grid(row=0, column=0, sticky="ew")
        input_row.grid_columnconfigure(0, weight=1)

        self.url_entry = ctk.CTkEntry(input_row, textvariable=self.url_var, placeholder_text="Paste a YouTube URL")
        self.url_entry.grid(row=0, column=0, padx=12, pady=12, sticky="ew")
        self.url_entry.bind("<Return>", lambda _: self._fetch_info_async())
        ctk.CTkButton(input_row, text="Paste", width=80, command=self._paste_url).grid(row=0, column=1, padx=(0, 12), pady=12)
        ctk.CTkButton(input_row, text="Fetch", width=80, command=self._fetch_info_async).grid(row=0, column=2, padx=(0, 12), pady=12)
        ctk.CTkButton(input_row, text="Add to Queue", width=110, command=self._add_to_queue).grid(row=0, column=3, padx=(0, 12), pady=12)

        controls = ctk.CTkFrame(main)
        controls.grid(row=1, column=0, pady=(14, 0), sticky="ew")
        controls.grid_columnconfigure(3, weight=1)

        ctk.CTkLabel(controls, text="Bitrate").grid(row=0, column=0, padx=(12, 8), pady=12)
        ctk.CTkOptionMenu(controls, values=BITRATES, variable=self.bitrate_var, width=120).grid(row=0, column=1, padx=(0, 16), pady=12)
        ctk.CTkCheckBox(controls, text="Normalize volume", variable=self.normalize_var, command=self._save_settings).grid(row=0, column=2, padx=(0, 16), pady=12)
        ctk.CTkCheckBox(controls, text="Auto-fetch info", variable=self.auto_fetch_var).grid(row=0, column=3, padx=(0, 12), pady=12, sticky="w")
        ctk.CTkButton(controls, text="Choose Folder", command=self._choose_folder, width=130).grid(row=1, column=0, columnspan=2, padx=12, pady=(0, 12), sticky="w")

        self.folder_label = ctk.CTkLabel(
            controls,
            text=f"Using default folder: {self.settings.default_download_folder}",
            anchor="w",
        )
        self.folder_label.grid(row=1, column=2, columnspan=2, padx=(0, 12), pady=(0, 12), sticky="ew")

        preview = ctk.CTkFrame(main)
        preview.grid(row=2, column=0, pady=(14, 0), sticky="ew")
        preview.grid_columnconfigure(1, weight=1)

        self.thumbnail_label = ctk.CTkLabel(preview, text="", width=160, height=90)
        self.thumbnail_label.grid(row=0, column=0, padx=12, pady=12)
        self.title_label = ctk.CTkLabel(preview, text="No video loaded", font=ctk.CTkFont(size=16, weight="bold"), anchor="w")
        self.title_label.grid(row=0, column=1, padx=(0, 12), pady=(12, 2), sticky="ew")
        self.channel_label = ctk.CTkLabel(preview, text="", anchor="w")
        self.channel_label.grid(row=1, column=1, padx=(0, 12), pady=(0, 12), sticky="ew")

        actions = ctk.CTkFrame(main)
        actions.grid(row=3, column=0, pady=(14, 0), sticky="ew")
        actions.grid_columnconfigure(4, weight=1)

        self.download_button = ctk.CTkButton(actions, text="Download MP3", command=self._start_download)
        self.download_button.grid(row=0, column=0, padx=12, pady=12)
        self.cancel_button = ctk.CTkButton(actions, text="Cancel", state="disabled", fg_color="#9b2c2c", hover_color="#7f1d1d", command=self._cancel_download)
        self.cancel_button.grid(row=0, column=1, padx=(0, 12), pady=12)
        self.open_file_button = ctk.CTkButton(actions, text="Play Audio", state="disabled", command=self._open_downloaded_file)
        self.open_file_button.grid(row=0, column=2, padx=(0, 12), pady=12)
        self.open_folder_button = ctk.CTkButton(actions, text="Open Folder", state="disabled", command=self._open_downloaded_folder)
        self.open_folder_button.grid(row=0, column=3, padx=(0, 12), pady=12)

        self.progress = ctk.CTkProgressBar(actions)
        self.progress.set(0)
        self.progress.grid(row=0, column=4, padx=(0, 12), pady=12, sticky="ew")

        body = ctk.CTkTabview(main)
        body.grid(row=4, column=0, pady=(14, 0), sticky="nsew")
        self.queue_tab = body.add("Queue")
        self.history_tab = body.add("History")
        self.queue_tab.grid_columnconfigure(0, weight=1)
        self.history_tab.grid_columnconfigure(0, weight=1)

        self.queue_box = ctk.CTkTextbox(self.queue_tab, height=180)
        self.queue_box.grid(row=0, column=0, padx=8, pady=8, sticky="nsew")
        self.history_box = ctk.CTkTextbox(self.history_tab, height=180)
        self.history_box.grid(row=0, column=0, padx=8, pady=8, sticky="nsew")

        ctk.CTkLabel(main, textvariable=self.status_var, anchor="w").grid(row=5, column=0, pady=(10, 0), sticky="ew")

    def _build_settings_panel(self) -> None:
        panel = ctk.CTkFrame(self, width=280)
        panel.grid(row=1, column=1, padx=(0, 20), pady=20, sticky="ns")
        panel.grid_propagate(False)
        panel.grid_columnconfigure(0, weight=1)
        panel.grid_rowconfigure(8, weight=1)

        ctk.CTkLabel(panel, text="Settings", font=ctk.CTkFont(size=18, weight="bold")).grid(row=0, column=0, padx=16, pady=(18, 10), sticky="w")
        ctk.CTkLabel(panel, text="Default folder", anchor="w").grid(row=1, column=0, padx=16, pady=(8, 4), sticky="ew")
        ctk.CTkEntry(panel, textvariable=self.default_folder_var).grid(row=2, column=0, padx=16, pady=(0, 8), sticky="ew")
        ctk.CTkButton(panel, text="Browse", command=self._choose_default_folder).grid(row=3, column=0, padx=16, pady=(0, 18), sticky="ew")

        ctk.CTkLabel(panel, text="Filename format", anchor="w").grid(row=4, column=0, padx=16, pady=(0, 4), sticky="ew")
        ctk.CTkOptionMenu(
            panel,
            values=FILENAME_FORMATS,
            variable=self.filename_format_var,
            command=lambda _: self._save_settings(),
        ).grid(row=5, column=0, padx=16, pady=(0, 18), sticky="ew")

        ctk.CTkButton(panel, text="Save Settings", command=self._save_settings).grid(row=6, column=0, padx=16, pady=(0, 12), sticky="ew")
        ctk.CTkButton(panel, text="Open Default Folder", command=lambda: open_folder(self.default_folder_var.get())).grid(row=7, column=0, padx=16, pady=(0, 12), sticky="ew")

    def _paste_url(self) -> None:
        try:
            self.url_var.set(self.clipboard_get().strip())
            if self.auto_fetch_var.get():
                self._fetch_info_async()
        except tk.TclError:
            self._set_status("Clipboard is empty.")

    def _choose_folder(self) -> None:
        folder = filedialog.askdirectory(title="Choose download folder")
        if folder:
            self.selected_folder.set(folder)
            self.folder_label.configure(text=folder)

    def _choose_default_folder(self) -> None:
        folder = filedialog.askdirectory(title="Choose default download folder")
        if folder:
            self.default_folder_var.set(folder)
            self._save_settings()

    def _save_settings(self) -> None:
        self.settings.default_download_folder = self.default_folder_var.get().strip() or str(Path.home() / "Downloads")
        self.settings.theme = self.theme_var.get()
        self.settings.filename_format = self.filename_format_var.get()
        self.settings.normalize_audio = self.normalize_var.get()
        self.settings.show_download_console = False
        self.settings_manager.save()
        self._set_status("Settings saved.")

    def _change_theme(self, theme: str) -> None:
        ctk.set_appearance_mode(theme)
        self._save_settings()

    def _fetch_info_async(self) -> None:
        url = self.url_var.get().strip()
        if not self._validate_url(url):
            return
        self._set_status("Fetching video info...")
        threading.Thread(target=self._fetch_info_worker, args=(url,), daemon=True).start()

    def _fetch_info_worker(self, url: str) -> None:
        try:
            info = self.downloader.fetch_info(url)
            self.event_queue.put(("info", info))
        except Exception as exc:
            self.event_queue.put(("error", self._friendly_error(exc)))

    def _add_to_queue(self) -> None:
        url = self.url_var.get().strip()
        if not self._validate_url(url):
            return
        item_id = str(self.next_queue_item_id)
        self.next_queue_item_id += 1
        self.queue_items.append({"id": item_id, "url": url, "title": "Fetching title..."})
        self._refresh_queue()
        self.url_var.set("")
        self._set_status("Added to queue. Fetching title...")
        threading.Thread(target=self._fetch_queue_title_worker, args=(item_id, url), daemon=True).start()

    def _fetch_queue_title_worker(self, item_id: str, url: str) -> None:
        try:
            info = self.downloader.fetch_info(url)
            self.event_queue.put(("queue_title", {"id": item_id, "title": info.title}))
        except Exception:
            self.event_queue.put(("queue_title", {"id": item_id, "title": "Title unavailable"}))

    def _start_download(self, prefer_typed_url: bool = True) -> None:
        if self.download_thread and self.download_thread.is_alive():
            return
        if self.download_process and self.download_process.is_alive():
            return
        if not ffmpeg_available():
            messagebox.showerror("Missing FFmpeg", "FFmpeg was not found on your PATH. Install FFmpeg before downloading MP3 files.")
            return

        typed_url = self.url_var.get().strip()
        if prefer_typed_url and typed_url:
            url = typed_url
        elif self.queue_items:
            item = self.queue_items.pop(0)
            url = item["url"]
            self.url_var.set(url)
            self._refresh_queue()
            self._set_status(f"Preparing queued download: {item.get('title', url)}")
        else:
            url = ""

        if not self._validate_url(url):
            return

        folder = self.selected_folder.get().strip() or self.default_folder_var.get().strip()
        if not folder:
            messagebox.showerror("No folder selected", "Choose a folder or set a default download folder.")
            return

        self._set_downloading_state(True)
        self.show_console_for_current_download = False
        self.cancel_requested = False
        self.progress.set(0)
        self.current_output_path = None
        self.open_file_button.configure(state="disabled")
        self.open_folder_button.configure(state="disabled")
        self.download_thread = threading.Thread(target=self._download_worker, args=(url, folder), daemon=True)
        self.download_thread.start()

    def _download_worker(self, url: str, folder: str) -> None:
        try:
            info = self.video_info if self.video_info and self.video_info.webpage_url == url else self.downloader.fetch_info(url)
            self.event_queue.put(("active_info", info))
            output_path = self.downloader.get_output_path(info, folder, self.filename_format_var.get(), overwrite=True)
            self.active_output_path = output_path
            overwrite = True
            if output_path.exists():
                self.event_queue.put(("confirm_overwrite", str(output_path)))
                return

            self._start_download_console(url, output_path)
            self._start_download_process(url, folder, overwrite, info.title)
        except Exception as exc:
            self.event_queue.put(("error", self._friendly_error(exc)))

    def _download_with_overwrite(self, path: str) -> None:
        url = self.url_var.get().strip()
        folder = str(Path(path).parent)
        self._set_downloading_state(True)
        self.show_console_for_current_download = False
        self.cancel_requested = False
        self.download_thread = threading.Thread(target=self._download_overwrite_worker, args=(url, folder), daemon=True)
        self.download_thread.start()

    def _download_overwrite_worker(self, url: str, folder: str) -> None:
        try:
            info = self.video_info if self.video_info and self.video_info.webpage_url == url else self.downloader.fetch_info(url)
            self.event_queue.put(("active_info", info))
            output_path = self.downloader.get_output_path(info, folder, self.filename_format_var.get(), overwrite=True)
            self.active_output_path = output_path
            self._start_download_console(url, output_path)
            self._start_download_process(url, folder, True, info.title)
        except Exception as exc:
            self.event_queue.put(("error", self._friendly_error(exc)))

    def _cancel_download(self) -> None:
        self.cancel_requested = True
        self.downloader.cancel()
        if self.download_process and self.download_process.is_alive():
            self._terminate_download_process_tree()
            threading.Thread(target=self._confirm_download_process_stopped, daemon=True).start()
        self._set_status("Cancelling...")

    def _terminate_download_process_tree(self) -> None:
        if not self.download_process or self.download_process.pid is None:
            return
        subprocess.run(
            ["taskkill", "/PID", str(self.download_process.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )

    def _start_download_process(self, url: str, folder: str, overwrite: bool, title: str) -> None:
        options = {
            "url": url,
            "folder": folder,
            "bitrate": self.bitrate_var.get(),
            "filename_format": self.filename_format_var.get(),
            "normalize_audio": self.normalize_var.get(),
            "overwrite": overwrite,
            "title": title,
        }
        self.download_process_queue = mp.Queue()
        self.download_process = mp.Process(
            target=run_download_process,
            args=(options, self.download_process_queue),
        )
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
                elif event == "download_log":
                    self._write_console_log(str(payload))
                elif event == "done":
                    self._download_done(payload)  # type: ignore[arg-type]
                elif event == "cancelled":
                    self._set_status(str(payload))
                    self._set_downloading_state(False)
                    self._close_download_console()
                    self._cleanup_active_partial_files()
                    self.download_process = None
                    self.download_process_queue = None
                elif event == "confirm_overwrite":
                    self._confirm_overwrite(str(payload))
                elif event == "error":
                    self._set_status(str(payload))
                    messagebox.showerror("Download error", str(payload))
                    self._set_downloading_state(False)
                    self._close_download_console()
                    self.download_process = None
                    self.download_process_queue = None
                    self._continue_queue_or_stop()
        except queue.Empty:
            pass
        self.after(100, self._process_events)

    def _show_info(self, info: VideoInfo) -> None:
        self.video_info = info
        self.title_label.configure(text=info.title)
        self.channel_label.configure(text=info.channel)
        self._load_thumbnail(info.thumbnail)
        self._set_status("Video info loaded.")

    def _show_active_info(self, info: VideoInfo) -> None:
        self.video_info = info
        self.title_label.configure(text=info.title)
        self.channel_label.configure(text=info.channel)
        self._load_thumbnail(info.thumbnail)
        self._set_status(f"Downloading: {info.title}")

    def _update_queue_title(self, payload: dict[str, str]) -> None:
        for item in self.queue_items:
            if item["id"] == payload["id"]:
                item["title"] = payload["title"]
                break
        self._refresh_queue()

    def _load_thumbnail(self, url: str) -> None:
        if not url:
            return
        try:
            response = requests.get(url, timeout=8)
            response.raise_for_status()
            image_path = Path(self.settings_manager.config_dir) / "thumbnail.jpg"
            self.settings_manager.config_dir.mkdir(parents=True, exist_ok=True)
            image_path.write_bytes(response.content)
            image = ctk.CTkImage(Image.open(image_path), size=(160, 90))
            self.thumbnail_label.configure(image=image)
            self.thumbnail_label.image = image
        except Exception:
            self.thumbnail_label.configure(text="No thumbnail")

    def _update_progress(self, data: dict) -> None:
        status = data.get("status")
        if status == "downloading":
            total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
            downloaded = data.get("downloaded_bytes") or 0
            if total:
                self.progress.set(min(downloaded / total, 1))
            speed = data.get("_speed_str", "").strip()
            eta = data.get("_eta_str", "").strip()
            self._set_status(f"Downloading... {speed} ETA {eta}".strip())
        elif status == "finished":
            self.progress.set(1)
            self._set_status("Converting to MP3...")

    def _download_done(self, payload: dict[str, str]) -> None:
        self.current_output_path = payload["path"]
        self.active_output_path = None
        self._set_downloading_state(False)
        self.download_process = None
        self.download_process_queue = None
        self._close_download_console()
        self.open_file_button.configure(state="normal")
        self.open_folder_button.configure(state="normal")
        self._set_status(f"Completed: {Path(self.current_output_path).name}")
        self.settings_manager.add_history_item(
            {"title": payload.get("title", Path(self.current_output_path).stem), "url": payload.get("url", ""), "path": self.current_output_path}
        )
        self._refresh_history()
        self._continue_queue_or_stop()

    def _confirm_overwrite(self, path: str) -> None:
        self._set_downloading_state(False)
        self._close_download_console()
        overwrite = messagebox.askyesno("File exists", f"{Path(path).name} already exists. Overwrite it?")
        if overwrite:
            self._download_with_overwrite(path)
        else:
            self._set_status("Download skipped to avoid overwriting.")
            self._continue_queue_or_stop()

    def _open_downloaded_file(self) -> None:
        if self.current_output_path:
            open_file(self.current_output_path)

    def _open_downloaded_folder(self) -> None:
        if self.current_output_path:
            open_folder(self.current_output_path)

    def _refresh_queue(self) -> None:
        self.queue_box.configure(state="normal")
        self.queue_box.delete("1.0", "end")
        for index, item in enumerate(self.queue_items, start=1):
            self.queue_box.insert("end", f"{index}. {item.get('title') or item['url']}\n")
        self.queue_box.configure(state="disabled")

    def _refresh_history(self) -> None:
        self.history_box.configure(state="normal")
        self.history_box.delete("1.0", "end")
        for item in self.settings.history:
            self.history_box.insert("end", f"{item.get('title', 'Audio')}\n{item.get('path', '')}\n\n")
        self.history_box.configure(state="disabled")

    def _set_downloading_state(self, downloading: bool) -> None:
        self.download_button.configure(state="disabled" if downloading else "normal")
        self.cancel_button.configure(state="normal" if downloading else "disabled")

    def _continue_queue_or_stop(self) -> None:
        if self.queue_items:
            self._set_status("Moving to next queued download...")
            self.after(600, lambda: self._start_download(prefer_typed_url=False))
            return
        self._close_download_console()

    def _start_download_console(self, url: str, output_path: Path) -> None:
        return
        self._prepare_console_log(url, output_path)
        if not self.show_console_for_current_download or self.console_process:
            return

        log_path = str(self.console_log_path).replace("'", "''")
        script = (
            f"$host.UI.RawUI.WindowTitle = 'YouTube to MP3 download'; "
            f"Get-Content -LiteralPath '{log_path}' -Wait"
        )
        self.console_process = subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-Command", script],
            creationflags=subprocess.CREATE_NEW_CONSOLE,
        )

    def _prepare_console_log(self, url: str, output_path: Path) -> None:
        self.settings_manager.config_dir.mkdir(parents=True, exist_ok=True)
        header = [
            "YouTube to MP3 download log",
            f"Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"URL: {url}",
            f"Target: {output_path}",
            "",
        ]
        self.console_log_path.write_text("\n".join(header), encoding="utf-8")

    def _write_console_log(self, message: str) -> None:
        timestamp = datetime.now().strftime("%H:%M:%S")
        with self.console_log_path.open("a", encoding="utf-8") as log_file:
            log_file.write(f"[{timestamp}] {message}\n")

    def _close_download_console(self) -> None:
        if not self.console_process:
            return
        if self.console_process.poll() is None:
            self.console_process.terminate()
        self.console_process = None

    def _cleanup_active_partial_files(self) -> None:
        if not self.active_output_path:
            return
        for candidate in self.active_output_path.parent.glob(f"{self.active_output_path.stem}*"):
            if candidate.suffix.lower() in {".part", ".ytdl", ".webm", ".m4a", ".temp", ".tmp"}:
                candidate.unlink(missing_ok=True)
        self.active_output_path = None

    def _set_status(self, message: str) -> None:
        self.status_var.set(message)

    def _validate_url(self, url: str) -> bool:
        if not url:
            messagebox.showwarning("Missing URL", "Enter a YouTube URL first.")
            return False
        if "youtube.com" not in url and "youtu.be" not in url:
            messagebox.showwarning("Invalid URL", "Enter a valid YouTube URL.")
            return False
        return True

    def _friendly_error(self, exc: Exception) -> str:
        message = re.sub(r"\x1b\[[0-9;]*m|\]\d+;\d+m", "", str(exc)).strip()
        lowered = message.lower()
        if "ffmpeg" in lowered:
            return "FFmpeg is missing or could not convert the audio. Install FFmpeg and make sure it is on PATH."
        if "403" in lowered or "forbidden" in lowered:
            return (
                "YouTube rejected the download request with HTTP 403 Forbidden. "
                "Update yt-dlp, then try again. If this video still fails, it may require browser cookies or be temporarily blocked by YouTube."
            )
        if "private" in lowered:
            return "This video appears to be private or unavailable."
        if "unsupported url" in lowered or "invalid url" in lowered:
            return "The URL is not valid or is not supported."
        if "network" in lowered or "timed out" in lowered or "unable to download" in lowered:
            return "Network error while contacting YouTube. Check your connection and try again."
        return message or "Something went wrong."
