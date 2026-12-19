# ============================================================
#  R.S. - Red Shirt AI Assistant
#  downloader.py — Universal file downloader
#  RS downloads anything — files, videos, images, documents
# ============================================================

import os
import re
import time
import requests
import threading
from pathlib import Path
from urllib.parse import urlparse, unquote

# ── Download folders ─────────────────────────────────────────
BASE_DOWNLOAD_DIR = "downloads"
FOLDERS = {
    "video"    : os.path.join(BASE_DOWNLOAD_DIR, "videos"),
    "audio"    : os.path.join(BASE_DOWNLOAD_DIR, "audio"),
    "image"    : os.path.join(BASE_DOWNLOAD_DIR, "images"),
    "document" : os.path.join(BASE_DOWNLOAD_DIR, "documents"),
    "other"    : os.path.join(BASE_DOWNLOAD_DIR, "other"),
}

# Create all folders
for folder in FOLDERS.values():
    os.makedirs(folder, exist_ok=True)

# ── File type mapping ─────────────────────────────────────────
FILE_TYPES = {
    "video"    : [".mp4", ".avi", ".mkv", ".mov", ".wmv", ".flv", ".webm"],
    "audio"    : [".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a"],
    "image"    : [".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".bmp"],
    "document" : [".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt",
                  ".pptx", ".txt", ".csv", ".zip", ".rar"],
}

# ── Active downloads tracker ─────────────────────────────────
_active_downloads = {}


# ============================================================
#  PART 1 — DETECT FILE TYPE
# ============================================================

def get_file_type(filename_or_url):
    """
    Detects what type of file it is based on extension.
    Returns: 'video', 'audio', 'image', 'document', 'other'
    """
    ext = os.path.splitext(filename_or_url)[1].lower()

    for file_type, extensions in FILE_TYPES.items():
        if ext in extensions:
            return file_type

    return "other"


def get_save_folder(filename_or_url):
    """Returns the correct save folder for a file type"""
    file_type = get_file_type(filename_or_url)
    return FOLDERS.get(file_type, FOLDERS["other"])


def get_filename_from_url(url):
    """Extracts filename from a URL"""
    parsed   = urlparse(url)
    filename = unquote(os.path.basename(parsed.path))

    if not filename or '.' not in filename:
        filename = f"download_{int(time.time())}"

    return filename


# ============================================================
#  PART 2 — DOWNLOAD ANY FILE
# ============================================================

def download_file(url, filename=None, folder=None, show_progress=True):
    """
    Downloads any file from a URL.

    url           : direct download URL
    filename      : save as this name (auto-detected if not given)
    folder        : save to this folder (auto-organized if not given)
    show_progress : prints download progress

    Returns: file path if successful, None if failed
    """
    try:
        print(f"⬇️  Downloading: {url}")

        # Figure out filename
        if not filename:
            filename = get_filename_from_url(url)

        # Figure out save folder
        if not folder:
            folder = get_save_folder(filename)

        save_path = os.path.join(folder, filename)

        # Start download with streaming (handles large files)
        headers  = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
        }
        response = requests.get(url, headers=headers,
                                stream=True, timeout=30)
        response.raise_for_status()

        # Get total file size
        total_size     = int(response.headers.get('content-length', 0))
        downloaded     = 0
        chunk_size     = 8192  # 8KB chunks

        # Write file
        with open(save_path, 'wb') as f:
            for chunk in response.iter_content(chunk_size=chunk_size):
                if chunk:
                    f.write(chunk)
                    downloaded += len(chunk)

                    # Show progress
                    if show_progress and total_size:
                        percent = int((downloaded / total_size) * 100)
                        bar     = "█" * (percent // 5) + "░" * (20 - percent // 5)
                        print(f"\r   [{bar}] {percent}% "
                              f"({_format_size(downloaded)}/{_format_size(total_size)})",
                              end="", flush=True)

        if show_progress:
            print()  # New line after progress bar

        print(f"✅ Downloaded: {save_path}")
        return save_path

    except Exception as e:
        print(f"❌ Download error: {e}")
        return None


def download_multiple(urls, folder=None):
    """
    Downloads multiple files one by one.
    Returns list of saved file paths.
    """
    results = []
    total   = len(urls)

    print(f"⬇️  Downloading {total} files...")

    for i, url in enumerate(urls, 1):
        print(f"\n[{i}/{total}] ", end="")
        path = download_file(url, folder=folder)
        if path:
            results.append(path)

    print(f"\n✅ Downloaded {len(results)}/{total} files")
    return results


def download_in_background(url, filename=None, folder=None, callback=None):
    """
    Downloads a file in background thread.
    RS can continue doing other things while downloading.
    callback: function to call when download is complete
    """
    def _download():
        path = download_file(url, filename, folder)
        if callback:
            callback(path)
        # Remove from active downloads
        _active_downloads.pop(url, None)

    thread = threading.Thread(target=_download, daemon=True)
    _active_downloads[url] = thread
    thread.start()

    print(f"⬇️  Background download started: {url}")
    return thread


# ============================================================
#  PART 3 — YOUTUBE DOWNLOADER
# ============================================================

def download_youtube(query_or_url, mode='audio', quality='best'):
    """
    Downloads YouTube video or audio.

    query_or_url : YouTube URL or search query
    mode         : 'audio' (MP3) or 'video' (MP4)
    quality      : 'best', '720p', '480p', '360p'

    Returns: file path if successful
    """
    try:
        import yt_dlp

        print(f"⬇️  YouTube download: {query_or_url} [{mode}]")

        # If search query (not URL), add ytsearch prefix
        if not query_or_url.startswith('http'):
            query_or_url = f"ytsearch1:{query_or_url}"

        # Quality format selector
        quality_formats = {
            'best' : 'bestvideo+bestaudio/best',
            '1080p': 'bestvideo[height<=1080]+bestaudio/best',
            '720p' : 'bestvideo[height<=720]+bestaudio/best',
            '480p' : 'bestvideo[height<=480]+bestaudio/best',
            '360p' : 'bestvideo[height<=360]+bestaudio/best',
        }

        if mode == 'audio':
            save_folder = FOLDERS["audio"]
            ydl_opts = {
                'format'         : 'bestaudio/best',
                'outtmpl'        : os.path.join(save_folder, '%(title)s.%(ext)s'),
                'postprocessors' : [{
                    'key'            : 'FFmpegExtractAudio',
                    'preferredcodec' : 'mp3',
                    'preferredquality': '192',
                }],
                'quiet'          : False,
                'no_warnings'    : True,
            }
        else:
            save_folder = FOLDERS["video"]
            ydl_opts = {
                'format' : quality_formats.get(quality, 'bestvideo+bestaudio/best'),
                'outtmpl': os.path.join(save_folder, '%(title)s.%(ext)s'),
                'quiet'  : False,
                'merge_output_format': 'mp4',
            }

        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(query_or_url, download=True)
            if 'entries' in info:
                info = info['entries'][0]
            title = info.get('title', 'download')

        ext       = 'mp3' if mode == 'audio' else 'mp4'
        save_path = os.path.join(save_folder, f"{title}.{ext}")

        print(f"✅ YouTube download complete: {save_path}")
        return save_path

    except Exception as e:
        print(f"❌ YouTube download error: {e}")
        return None


def download_youtube_playlist(playlist_url, mode='audio'):
    """Downloads entire YouTube playlist"""
    try:
        import yt_dlp

        print(f"⬇️  Downloading playlist: {playlist_url}")

        save_folder = FOLDERS["audio"] if mode == 'audio' else FOLDERS["video"]

        ydl_opts = {
            'format'         : 'bestaudio/best' if mode == 'audio' else 'bestvideo+bestaudio',
            'outtmpl'        : os.path.join(save_folder, '%(playlist_title)s/%(title)s.%(ext)s'),
            'postprocessors' : [{
                'key'            : 'FFmpegExtractAudio',
                'preferredcodec' : 'mp3',
            }] if mode == 'audio' else [],
            'quiet'          : False,
        }

        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([playlist_url])

        print(f"✅ Playlist downloaded to: {save_folder}")
        return save_folder

    except Exception as e:
        print(f"❌ Playlist download error: {e}")
        return None


# ============================================================
#  PART 4 — IMAGE DOWNLOADER
# ============================================================

def download_image(url, filename=None):
    """Downloads a single image"""
    if not filename:
        filename = get_filename_from_url(url)
        if not any(filename.endswith(ext) for ext in FILE_TYPES["image"]):
            filename += ".jpg"

    return download_file(url, filename=filename, folder=FOLDERS["image"])


def download_images_from_page(page_url, max_images=10):
    """
    Downloads all images from a webpage.
    Returns list of saved file paths.
    """
    try:
        print(f"🖼️  Finding images on: {page_url}")

        headers  = {"User-Agent": "Mozilla/5.0"}
        response = requests.get(page_url, headers=headers, timeout=15)
        content  = response.text

        # Find all image URLs
        img_urls = re.findall(
            r'<img[^>]+src=["\']([^"\']+)["\']',
            content, re.IGNORECASE
        )

        # Make relative URLs absolute
        base_url  = f"{urlparse(page_url).scheme}://{urlparse(page_url).netloc}"
        full_urls = []
        for url in img_urls[:max_images]:
            if url.startswith('http'):
                full_urls.append(url)
            elif url.startswith('/'):
                full_urls.append(base_url + url)

        print(f"   Found {len(full_urls)} images")
        return download_multiple(full_urls, folder=FOLDERS["image"])

    except Exception as e:
        print(f"❌ Image scrape error: {e}")
        return []


# ============================================================
#  PART 5 — DOWNLOAD MANAGER
# ============================================================

def get_download_status():
    """Returns status of all active downloads"""
    if not _active_downloads:
        return "No active downloads"

    status = []
    for url, thread in _active_downloads.items():
        state = "downloading" if thread.is_alive() else "complete"
        status.append(f"{os.path.basename(url)}: {state}")

    return "\n".join(status)


def list_downloads(folder=None):
    """Lists all downloaded files"""
    results = []

    if folder:
        folders_to_check = [folder]
    else:
        folders_to_check = list(FOLDERS.values())

    for f in folders_to_check:
        if os.path.exists(f):
            for file in os.listdir(f):
                full_path = os.path.join(f, file)
                size      = os.path.getsize(full_path)
                results.append({
                    'name'  : file,
                    'path'  : full_path,
                    'size'  : _format_size(size),
                    'type'  : get_file_type(file)
                })

    return results


def open_downloads_folder():
    """Opens the downloads folder in Windows Explorer"""
    import subprocess
    abs_path = os.path.abspath(BASE_DOWNLOAD_DIR)
    subprocess.Popen(['explorer', abs_path])
    print(f"📁 Opened downloads folder: {abs_path}")


# ============================================================
#  PART 6 — HELPER FUNCTIONS
# ============================================================

def _format_size(bytes_size):
    """Converts bytes to human readable size"""
    if bytes_size < 1024:
        return f"{bytes_size}B"
    elif bytes_size < 1024 ** 2:
        return f"{bytes_size/1024:.1f}KB"
    elif bytes_size < 1024 ** 3:
        return f"{bytes_size/1024**2:.1f}MB"
    else:
        return f"{bytes_size/1024**3:.1f}GB"


# ============================================================
#  PART 7 — MASTER DOWNLOAD COMMAND HANDLER
# ============================================================

def handle_download_command(command):
    """
    Master handler — RS calls this with natural language.

    Examples:
        handle_download_command("download song shape of you")
        handle_download_command("download video minecraft")
        handle_download_command("download file https://example.com/file.pdf")
        handle_download_command("list downloads")
        handle_download_command("open downloads folder")
    """
    command = command.lower().strip()

    # List downloads
    if "list download" in command:
        files = list_downloads()
        if files:
            for f in files:
                print(f"  📄 {f['name']} ({f['size']})")
        else:
            print("No downloads found")
        return files

    # Open downloads folder
    elif "open download" in command:
        return open_downloads_folder()

    # Download song/audio
    elif any(w in command for w in ["download song", "download audio",
                                     "download music"]):
        query = re.sub(r'download (song|audio|music)\s*', '', command).strip()
        return download_youtube(query, mode='audio')

    # Download video
    elif "download video" in command:
        query = command.replace("download video", "").strip()
        return download_youtube(query, mode='video')

    # Download file from URL
    elif "download file" in command or "download https" in command:
        url = re.search(r'https?://\S+', command)
        if url:
            return download_file(url.group())
        print("❌ No URL found in command")
        return False

    # Generic download (try YouTube first)
    elif command.startswith("download "):
        query = command.replace("download ", "").strip()
        if query.startswith("http"):
            return download_file(query)
        else:
            return download_youtube(query, mode='audio')

    else:
        print(f"❌ Unknown download command: {command}")
        return False


# ============================================================
#  MAIN — Test when run directly
# ============================================================

if __name__ == "__main__":
    print("=" * 50)
    print("  RS Downloader — Test Mode")
    print("=" * 50)
    print()
    print("  1 → Download YouTube audio (MP3)")
    print("  2 → Download YouTube video (MP4)")
    print("  3 → Download file from URL")
    print("  4 → List all downloads")
    print("  5 → Open downloads folder")
    print()

    choice = input("Enter choice: ").strip()

    if choice == "1":
        query = input("Song name or YouTube URL: ")
        path  = download_youtube(query, mode='audio')
        if path:
            print(f"\n✅ Saved to: {path}")

    elif choice == "2":
        query   = input("Video name or YouTube URL: ")
        quality = input("Quality (best/1080p/720p/480p/360p): ") or "720p"
        path    = download_youtube(query, mode='video', quality=quality)
        if path:
            print(f"\n✅ Saved to: {path}")

    elif choice == "3":
        url  = input("File URL: ")
        path = download_file(url)
        if path:
            print(f"\n✅ Saved to: {path}")

    elif choice == "4":
        files = list_downloads()
        if files:
            print(f"\nFound {len(files)} files:")
            for f in files:
                print(f"  {f['type']:10} {f['size']:10} {f['name']}")
        else:
            print("No downloads yet")

    elif choice == "5":
        open_downloads_folder()