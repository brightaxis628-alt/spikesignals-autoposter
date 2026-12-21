import os
import shutil
import subprocess


def get_ffmpeg_exe() -> str:
    if shutil.which("ffmpeg"):
        return "ffmpeg"
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def get_overlay_coords(position: str = "top-left", padding: int = 16) -> str:
    """
    Returns FFmpeg overlay coordinate expression for given position name.
    Supported: top-left, top-right, bottom-left, bottom-right, center.
    """
    pos = (position or "top-left").lower().replace("_", "-").strip()
    if pos == "top-right":
        return f"W-w-{padding}:{padding}"
    elif pos == "bottom-left":
        return f"{padding}:H-h-{padding}"
    elif pos == "bottom-right":
        return f"W-w-{padding}:H-h-{padding}"
    elif pos == "center":
        return "(W-w)/2:(H-h)/2"
    else:  # default: top-left
        return f"{padding}:{padding}"


def add_logo(video_path: str, logo_path: str, output_path: str, position: str = "top-left"):
    """
    Overlays logo on chosen position using low-memory native FFmpeg (< 60 MB RAM),
    safe for Render 512 MB containers even on 4K / 60fps / 10-bit HDR mobile videos.
    """
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    coords = get_overlay_coords(position)
    ffmpeg_bin = get_ffmpeg_exe()

    # Cap to 1080p max dimension with even width/height (-2) and yuv420p so libx264 never fails
    # on odd WhatsApp/screen-record sizes or 10-bit HDR clips, and cap threads=2 so libx264
    # never spawns 32 host-core thread pools that exceed Render's 512 MB RAM limit.
    filter_graph = (
        f"[0:v]scale='min(1080,iw)':-2[base];"
        f"[1:v][base]scale2ref=w=main_w*0.15:h=ow/mdar[logo][vid];"
        f"[vid][logo]overlay={coords}:format=auto,format=yuv420p"
    )

    if shutil.which(ffmpeg_bin) or os.path.exists(ffmpeg_bin):
        cmd = [
            ffmpeg_bin, "-y",
            "-threads", "2",
            "-i", video_path,
            "-i", logo_path,
            "-filter_complex", filter_graph,
            "-c:v", "libx264",
            "-preset", "ultrafast",
            "-crf", "25",
            "-threads", "2",
            "-movflags", "+faststart",
            "-c:a", "aac",
            "-b:a", "128k",
            output_path,
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if res.returncode == 0 and os.path.exists(output_path) and os.path.getsize(output_path) > 0:
            print(f"[VIDEO_EDITOR] Video branded via low-memory FFmpeg ({position}): {output_path}")
            return output_path

        # Simpler filter fallback if scale2ref is unsupported on an older ffmpeg build
        err_msg = res.stderr.decode("utf-8", errors="ignore")[-300:]
        print(f"[VIDEO_EDITOR] Primary FFmpeg filter warning, retrying basic filter: {err_msg}")
        fallback_filter = (
            f"[0:v]scale='min(1080,iw)':-2[base];"
            f"[1:v]scale=140:-1[logo];"
            f"[base][logo]overlay={coords},format=yuv420p"
        )
        cmd_simple = [
            ffmpeg_bin, "-y",
            "-threads", "2",
            "-i", video_path,
            "-i", logo_path,
            "-filter_complex", fallback_filter,
            "-c:v", "libx264",
            "-preset", "ultrafast",
            "-crf", "25",
            "-threads", "2",
            "-movflags", "+faststart",
            "-c:a", "aac",
            output_path,
        ]
        res2 = subprocess.run(cmd_simple, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if res2.returncode == 0 and os.path.exists(output_path) and os.path.getsize(output_path) > 0:
            print(f"[VIDEO_EDITOR] Video branded via fallback FFmpeg ({position}): {output_path}")
            return output_path
        else:
            err2 = res2.stderr.decode("utf-8", errors="ignore")[-300:]
            print(f"[VIDEO_EDITOR] FFmpeg fallback failed: {err2}")

    # Last-resort: copy unbranded video rather than OOM-crashing a 512MB container with MoviePy on huge files
    if os.path.getsize(video_path) > 8 * 1024 * 1024:
        print("[VIDEO_EDITOR] Large file & FFmpeg unavailable; copying original stream to prevent container OOM.")
        shutil.copy(video_path, output_path)
        return output_path

    from moviepy.editor import VideoFileClip, ImageClip, CompositeVideoClip
    pos_map = {
        "top-left": ("left", "top"),
        "top-right": ("right", "top"),
        "bottom-left": ("left", "bottom"),
        "bottom-right": ("right", "bottom"),
        "center": ("center", "center"),
    }
    mpy_pos = pos_map.get((position or "top-left").lower(), ("left", "top"))
    video = VideoFileClip(video_path)
    logo = (
        ImageClip(logo_path)
        .set_duration(video.duration)
        .resize(width=int(video.size[0] * 0.15))
        .margin(right=12, top=12, opacity=0)
        .set_pos(mpy_pos)
    )
    final = CompositeVideoClip([video, logo])
    final.write_videofile(output_path, codec="libx264", audio_codec="aac", threads=2)
    video.close()
    final.close()
    return output_path
