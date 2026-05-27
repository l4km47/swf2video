# SWF2Video Pro Dashboard
**Author:** l4km47

A powerful, multi-threaded web application for converting Adobe Flash (SWF) animations into highly optimized video formats using a custom-compiled `ruffle_exporter` and FFmpeg.

## Features
- **Parallel Extraction**: Divides the frame range across multiple threads to dramatically accelerate rendering. The pipeline uses split chunk encoding to speed up the process.
- **Smart Workspace Isolation**: Run multiple conversions safely at the same time in isolated workspace directories. The app will automatically generate timestamped project folders (e.g., `my_animation_12345`) to prevent collisions.
- **Persistent Processing**: Background jobs survive browser reloads. Simply select your active workspace from the dropdown to snap back to live progress.
- **Dynamic File Size Analytics**: As you adjust your settings (Scale, FPS, Codec), the dashboard analyzes your SWF frame size in real-time and mathematically estimates the final video footprint and storage requirements (KB/MB/GB/TB).
- **Advanced Codecs & Containers**: Export to H.264, H.265 (HEVC), or Apple ProRes. Choose between `.mp4`, `.mkv`, and `.mov` container formats to match your production needs (e.g. strict formats for vMix).
- **Customizable Framerates**: Adjust target FPS to stretch or condense your animation to perfectly match your audio track duration.
- **Precise Progress Telemetry**: Watch deep insights as the system distinguishes between "fast-forward simulation" skips and actual PNG frame rendering, displaying exact frame counts in real-time.
- **Integrated Download Manager**: A dedicated Downloads section dynamically tracks your final output videos, individual video chunks, and original source files for easy downloading.

## Prerequisites
- Windows Subsystem for Linux (WSL) running Ubuntu/Debian.
- Python 3.10+
- FFmpeg (`sudo apt install ffmpeg`)

## Quick Start
1. Open your WSL terminal and navigate to this directory (`swf2video_package`).
2. Run the start script:
   ```bash
   ./start.sh
   ```
3. Open your browser to `http://127.0.0.1:5000`

## Usage Workflow
1. Use the automatically generated **Workspace** or select an existing one.
2. Upload your `.swf` and `.mp3` files.
3. Configure your desired Scale Factor, Target FPS, Video Codec, and Format.
4. Click **Load Preview** to ensure your quality settings are correct, and observe the estimated storage requirements.
5. Set your Frame Range and Threads, then click **Start Processing**. 

If you disable **Auto-Create Video**, the process will pause after frame extraction, allowing you to manually verify the frames before clicking **Create Video** to finalize the muxing.

## Extracting SWF from Projector EXEs
If your Flash animation is embedded inside a Windows Projector executable (`.exe`), you can extract the raw `.swf` file using the bundled python script:

```bash
python3 tools/extract_swf.py path/to/your_animation.exe -o extracted_swfs/
```
The script will scan the binary, extract the `.swf` file(s), and save them to the output directory. You can then upload these extracted files directly into the web dashboard!

## Extracting Audio from SWF Files
If your SWF file contains an embedded audio track (like an MP3), you can extract it automatically using the bundled wrapper for JPEXS Free Flash Decompiler (FFDec):

```bash
python3 tools/extract_audio.py path/to/your_animation.swf -o extracted_audio/
```
The script will save all embedded audio tracks to the output directory. You can then select the correct audio file when starting a new workspace in the dashboard.

## Architecture
- **app/main.py**: The Flask backend that manages workspaces, calculates estimations, and spawns parallel worker threads.
- **app/templates/index.html**: The modern, responsive UI.
- **tools/ruffle_exporter**: A custom-compiled Rust binary optimized for emitting deep JSON progress logs for the web dashboard.
- **workspace/**: The directory where all projects and generated files are isolated.
