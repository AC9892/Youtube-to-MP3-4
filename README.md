# YouTube Media Downloader

A Windows-friendly desktop app for downloading YouTube audio and video files.

## Features

- YouTube URL input with paste-from-clipboard.
- Audio and video download modes.
- MP3 and basic video downloads using `yt-dlp`.
- Bitrate selector: 128, 192, 256, and 320 kbps.
- Manual save folder picker, with fallback to a saved default folder.
- Local settings file stored in your user config folder.
- Download progress, status, completion, and error messages.
- Windows-safe filename handling.
- Duplicate file protection with a confirmation dialog.
- Cancel download button.
- Open downloaded file and open containing folder after completion.
- Download history.
- Optional metadata fetch for video title and thumbnail.
- Dark/light appearance toggle.
- Queue support for multiple links.
- Filename template setting with custom placeholders.
- Optional audio volume normalization.

## Requirements

- Python 3.10 or newer.
- FFmpeg installed and available on your `PATH`.

`yt-dlp` needs FFmpeg to convert downloaded audio into MP3.

### Install FFmpeg on Windows

The easiest options are:

```powershell
winget install Gyan.FFmpeg
```

or download a build from [ffmpeg.org](https://ffmpeg.org/download.html), then add the `bin` folder to your Windows `PATH`.

## Install

From this project folder:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Run

```powershell
python main.py
```

You can also double-click `Run App.bat`. It starts the app from the local virtual environment and creates one if needed.

## Build a Windows EXE

After installing dependencies:

```powershell
pyinstaller --noconfirm --onefile --windowed --name YouTubeToMP3 main.py
```

The executable will be created at:

```text
dist\YouTubeToMP3.exe
```

## Settings File

Settings are saved locally at:

```text
%APPDATA%\YouTubeToMP3\config.json
```

The app stores:

- Default download folder.
- Theme.
- Filename format.
- Volume normalization preference.
- Download history.

## Notes

- Private, age-restricted, removed, or region-blocked videos may fail depending on YouTube access restrictions.
- If conversion fails, check that FFmpeg is installed and available from a new terminal window with:

```powershell
ffmpeg -version
```

- Use this app only for content you have the right to download.
