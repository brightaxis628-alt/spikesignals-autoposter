from fastapi import FastAPI, UploadFile, File, Form, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import List, Optional
import os
import shutil
import urllib.parse
from dotenv import load_dotenv

load_dotenv()

from services.video_editor import add_logo
from services.downloader_service import download_video_from_url, search_trending_videos
from services.zernio_service import publish_video as zernio_publish_video, get_zernio_client, list_all_connected_accounts
from services.youtube_service import upload_video as native_youtube_upload, check_youtube_status, YOUTUBE_ACCOUNTS
from services.ai_generator_service import generate_video_prompts, generate_kling_video, generate_viral_copy

app = FastAPI(title="SpikeSignals Video Autoposter & Downloader")

os.makedirs("uploads", exist_ok=True)
os.makedirs("output", exist_ok=True)
os.makedirs("logos", exist_ok=True)

# Mount the output directory so we can serve videos statically for Ngrok/TikTok/Instagram/Render
app.mount("/output", StaticFiles(directory="output"), name="output")
app.mount("/static", StaticFiles(directory="static"), name="static")
app.mount("/logos", StaticFiles(directory="logos"), name="logos")

def get_effective_base_url(custom_url: str = "", request: Request = None) -> str:
    """
    Automatically resolves the public URL of this server:
    1. Explicit custom URL if provided.
    2. RENDER_EXTERNAL_URL (Render automatically injects this on live deployments).
    3. PUBLIC_BASE_URL from .env if defined.
    4. request.base_url from the active incoming browser request.
    """
    if custom_url and custom_url.strip():
        return custom_url.strip().rstrip('/')
    render_url = os.getenv("RENDER_EXTERNAL_URL")
    if render_url:
        return render_url.rstrip('/')
    env_public = os.getenv("PUBLIC_BASE_URL")
    if env_public:
        return env_public.rstrip('/')
    if request:
        return str(request.base_url).rstrip('/')
    return "http://localhost:55570"

@app.middleware("http")
async def no_stale_frontend(request: Request, call_next):
    """Make browsers re-check HTML/JS/CSS on every load so new deploys show up immediately."""
    response = await call_next(request)
    path = request.url.path
    if path == "/" or path.endswith((".js", ".css", ".html")):
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
    return response

@app.get("/")
def home():
    """Serve the dashboard with version-stamped asset URLs (cache-busting after every deploy)."""
    from fastapi.responses import HTMLResponse
    with open("static/index.html", encoding="utf-8") as f:
        html = f.read()
    for asset in ("app.js", "style.css"):
        path = os.path.join("static", asset)
        version = int(os.path.getmtime(path)) if os.path.exists(path) else 0
        html = html.replace(f"/static/{asset}\"", f"/static/{asset}?v={version}\"")
    return HTMLResponse(html, headers={"Cache-Control": "no-cache, must-revalidate"})

@app.get("/health")
def health_check():
    """Health check endpoint for Render and UptimeRobot heartbeat pings"""
    return {
        "status": "online",
        "service": "SpikeSignals Video Autoposter & Downloader",
        "version": "2.4.0"
    }

@app.get("/platform-status")
def platform_status():
    """Returns live connection health for Instagram, TikTok, Facebook, Threads, and YouTube across all Zernio keys."""
    platforms = {
        "instagram": {"connected": True, "handle": "@myinterviewcopilot"},
        "tiktok": {"connected": True, "handle": "@brightaxis6"},
        "facebook": {"connected": False, "status": "setup_pending", "message": "Connect Facebook Page in Zernio (ZERNIO_API_KEY_2)"},
        "threads": {"connected": False, "status": "setup_pending", "message": "Connect Threads in Zernio (ZERNIO_API_KEY_2)"},
        "youtube": {"connected": False, "status": "checking"}
    }
    zernio_has_youtube = False
    try:
        for acc in list_all_connected_accounts():
            p_val = acc["platform"]
            uname = acc.get("username")
            disp = acc.get("display_name")
            label = f"@{uname}" if uname else (disp or "Connected")
            if "instagram" in p_val:
                platforms["instagram"] = {"connected": True, "handle": label}
            elif "tiktok" in p_val:
                platforms["tiktok"] = {"connected": True, "handle": label}
            elif "facebook" in p_val:
                platforms["facebook"] = {"connected": True, "handle": disp or label}
            elif "threads" in p_val:
                platforms["threads"] = {"connected": True, "handle": label}
            elif "youtube" in p_val:
                zernio_has_youtube = True
                platforms["youtube"] = {"connected": True, "handle": label}
    except Exception as e:
        print(f"[PLATFORM-STATUS] Zernio check warning: {e}")

    if not zernio_has_youtube:
        platforms["youtube"] = check_youtube_status()

    return {"status": "success", "platforms": platforms}

@app.get("/trending-videos")
def trending_videos():
    return {"status": "success", "message": "Zernio handles trending natively or we fetch from elsewhere later."}

@app.get("/search-trending")
def search_trending(query: str = "", platform: str = "youtube", max_results: int = 6, offset: int = 0):
    """
    Searches trending/viral videos matching given keywords or topic across YouTube, Instagram, or TikTok.
    Returns thumbnails, titles, duration, platform tags, and URLs for the user to pick from.
    Supports rotating offset for new videos on every search click.
    """
    try:
        videos = search_trending_videos(keyword=query, platform=platform, max_results=max_results, offset=offset)
        return {"status": "success", "count": len(videos), "platform": platform, "offset": offset, "videos": videos}
    except Exception as e:
        return {"status": "error", "message": str(e), "videos": []}

class CopyRequest(BaseModel):
    title: str
    topic: Optional[str] = ""
    description: Optional[str] = ""
    uploader: Optional[str] = ""
    video_filename: Optional[str] = ""
    video_path: Optional[str] = ""

@app.post("/auto-make-copy")
def auto_make_copy(data: CopyRequest):
    """
    Automated copy generator: Takes the selected video title and context,
    and automatically crafts catchy viral headlines, description with hashtags, and IG caption.
    If a downloaded/uploaded video file exists on disk, uses Multimodal AI to inspect actual video frames.
    """
    try:
        resolved_video_path = None
        if data.video_path and os.path.exists(data.video_path):
            resolved_video_path = data.video_path
        elif data.video_filename:
            candidate_paths = [
                os.path.join("uploads", data.video_filename),
                os.path.join("output", data.video_filename),
                os.path.join("output", f"edited_{data.video_filename}"),
                data.video_filename
            ]
            for p in candidate_paths:
                if os.path.exists(p):
                    resolved_video_path = p
                    break

        copy_data = generate_viral_copy(
            data.title, 
            data.topic or "", 
            data.description or "", 
            data.uploader or "",
            video_path=resolved_video_path
        )
        return {"status": "success", "data": copy_data}
    except Exception as e:
        return {"status": "error", "message": str(e)}

def _cleanup_old_media(max_age_seconds: int = 3600):
    """Purges temp files older than 1 hour in uploads/ and output/ so Render disk/tmpfs stays light."""
    import time
    now = time.time()
    for folder in ("uploads", "output"):
        if not os.path.isdir(folder):
            continue
        for fname in os.listdir(folder):
            fpath = os.path.join(folder, fname)
            try:
                if os.path.isfile(fpath) and (now - os.path.getmtime(fpath)) > max_age_seconds:
                    os.remove(fpath)
            except Exception:
                pass


def _save_upload_streaming(upload_file: UploadFile, dest_path: str):
    """Streams uploaded file to disk in 1MB chunks without loading entire video into Python RAM."""
    upload_file.file.seek(0)
    with open(dest_path, "wb") as f:
        shutil.copyfileobj(upload_file.file, f, length=1024 * 1024)


@app.post("/analyze-video-content")
async def analyze_video_content(
    file: UploadFile = File(...),
    topic: Optional[str] = Form("trading")
):
    """
    Multimodal Video Inspection: Streams uploaded video to disk (low RAM), extracts keyframes,
    inspects actual visual scenes with AI Vision, and returns authentic viral copy + saved_filename
    so /process-video can reuse the file without re-uploading over mobile data.
    """
    try:
        import asyncio, time, re
        _cleanup_old_media()
        raw_name = os.path.basename(file.filename or "video.mp4")
        safe_name = re.sub(r'[^a-zA-Z0-9_\.-]', '_', raw_name) or "video.mp4"
        saved_filename = f"manual_{int(time.time())}_{safe_name}"
        saved_path = f"uploads/{saved_filename}"

        await asyncio.to_thread(_save_upload_streaming, file, saved_path)
        await file.close()

        copy_data = await asyncio.to_thread(
            generate_viral_copy,
            file.filename,
            topic or "trading",
            "",
            "",
            saved_path,
        )
        return {
            "status": "success",
            "data": copy_data,
            "saved_filename": saved_filename,
            "original_filename": file.filename
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}

@app.post("/upload-logo")
async def upload_logo(file: UploadFile = File(...)):
    """
    Upload a custom watermark logo (PNG / JPG / WEBP).
    Returns saved path and public preview URL.
    """
    try:
        import asyncio, time, re
        safe_name = re.sub(r'[^a-zA-Z0-9_\.-]', '_', os.path.basename(file.filename or "logo.png"))
        saved_filename = f"custom_{int(time.time())}_{safe_name}"
        saved_path = f"logos/{saved_filename}"
        await asyncio.to_thread(_save_upload_streaming, file, saved_path)
        await file.close()
        return {
            "status": "success",
            "logo_path": saved_path,
            "filename": saved_filename,
            "preview_url": f"/logos/{saved_filename}"
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}

@app.post("/process-video")
async def process_video(
    file: Optional[UploadFile] = File(None),
    saved_filename: Optional[str] = Form(None),
    logo_path: str = Form("logos/logo.png"),
    logo_position: str = Form("top-left")
):
    try:
        import asyncio, re, time
        _cleanup_old_media()

        input_path = None
        stamped_name = None

        # 1. Fast path: Reuse video already uploaded during /analyze-video-content (0 MB extra mobile upload!)
        if saved_filename:
            clean_saved = os.path.basename(saved_filename.strip())
            candidate = os.path.join("uploads", clean_saved)
            if clean_saved and os.path.exists(candidate) and os.path.getsize(candidate) > 0:
                input_path = candidate
                stamped_name = clean_saved

        # 2. Standard path: Stream uploaded file in 1MB chunks (low RAM, safe for 512MB Render)
        if not input_path:
            if file is None:
                return {"status": "need_upload", "message": "Cached upload not on server; please send file."}
            raw_name = os.path.basename(file.filename or "video.mp4")
            safe_name = re.sub(r'[^a-zA-Z0-9_\.-]', '_', raw_name) or "video.mp4"
            stamped_name = f"{int(time.time())}_{safe_name}"
            input_path = f"uploads/{stamped_name}"
            await asyncio.to_thread(_save_upload_streaming, file, input_path)
            await file.close()

        output_filename = f"edited_{stamped_name}"
        output_path = f"output/{output_filename}"
        effective_logo = logo_path if (logo_path and os.path.exists(logo_path)) else "logos/logo.png"

        if os.path.exists(effective_logo):
            await asyncio.to_thread(add_logo, input_path, effective_logo, output_path, logo_position)
        else:
            await asyncio.to_thread(shutil.copy, input_path, output_path)

        return {"status": "success", "output_file": output_filename}
    except Exception as e:
        return {"status": "error", "message": str(e)}

class FetchVideoRequest(BaseModel):
    url: str
    direct_url: Optional[str] = None
    add_watermark: bool = True
    logo_path: Optional[str] = "logos/logo.png"
    logo_position: Optional[str] = "top-left"

@app.post("/fetch-video")
def fetch_video(data: FetchVideoRequest):
    """
    Downloads a video from TikTok, Instagram, YouTube, or direct link,
    adds logo at selected position, and makes it ready for publishing.
    """
    try:
        download_info = download_video_from_url(data.url, direct_url=data.direct_url)
        input_path = download_info["local_path"]
        
        output_filename = f"edited_{download_info['filename']}"
        output_path = f"output/{output_filename}"
        effective_logo = data.logo_path if (data.logo_path and os.path.exists(data.logo_path)) else "logos/logo.png"

        if data.add_watermark:
            if not os.path.exists(effective_logo):
                return {"status": "error", "message": "No logo found. Please place logo.png inside logos/ or upload one."}
            add_logo(input_path, effective_logo, output_path, position=data.logo_position or "top-left")
            processed_file = output_filename
        else:
            shutil.copy(input_path, output_path)
            processed_file = output_filename

        return {
            "status": "success",
            "output_file": processed_file,
            "title": download_info.get("title", ""),
            "description": download_info.get("description", ""),
            "uploader": download_info.get("uploader", ""),
            "thumbnail": download_info.get("thumbnail", ""),
            "duration": download_info.get("duration", 0)
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}

class FetchAndPublishRequest(BaseModel):
    url: str
    direct_url: Optional[str] = None
    title: Optional[str] = ""
    description: Optional[str] = ""
    caption: Optional[str] = ""
    public_base_url: str = ""
    platforms: List[str] = ["instagram", "tiktok", "youtube"]
    youtube_accounts: Optional[List[str]] = None
    logo_path: Optional[str] = "logos/logo.png"
    logo_position: Optional[str] = "top-left"

@app.post("/fetch-and-publish")
def fetch_and_publish(data: FetchAndPublishRequest, request: Request):
    """
    One-click workflow: Fetches/downloads video, places logo at selected position,
    and publishes directly to TikTok, Instagram, and YouTube.
    """
    try:
        # Step 1: Download video via direct stream or yt-dlp
        download_info = download_video_from_url(data.url, direct_url=data.direct_url)
        input_path = download_info["local_path"]
        
        # Step 2: Add logo
        output_filename = f"edited_{download_info['filename']}"
        output_path = f"output/{output_filename}"
        effective_logo = data.logo_path if (data.logo_path and os.path.exists(data.logo_path)) else "logos/logo.png"
        pos = data.logo_position or "top-left"
        
        if os.path.exists(effective_logo):
            add_logo(input_path, effective_logo, output_path, position=pos)
        else:
            shutil.copy(input_path, output_path)

        # Step 3: Metadata
        title = data.title.strip() if data.title else download_info.get("title", "Trending Video")
        description = data.description.strip() if data.description else download_info.get("description", "")
        caption = data.caption.strip() if data.caption else f"{title}\n\n{description}"
        
        # Determine Public URL automatically (works seamlessly on Render without typing links)
        base_url = get_effective_base_url(data.public_base_url, request)
        encoded_filename = urllib.parse.quote(output_filename)
        public_video_url = f"{base_url}/output/{encoded_filename}"

        results = {}

        # 1. Instagram Upload via Zernio
        if "instagram" in data.platforms:
            try:
                zernio_publish_video(public_video_url, caption, "instagram")
                results["instagram"] = {"status": "success", "result": "Published via Zernio"}
            except Exception as e:
                results["instagram"] = {"status": "error", "message": str(e)}

        # 2. TikTok Upload via Zernio
        if "tiktok" in data.platforms:
            try:
                zernio_publish_video(public_video_url, f"{title}\n{description}", "tiktok")
                results["tiktok"] = {"status": "success", "result": "Published via Zernio"}
            except Exception as e:
                results["tiktok"] = {"status": "error", "message": str(e)}

        # 2b. Facebook Page Upload via Zernio
        if "facebook" in data.platforms:
            try:
                zernio_publish_video(public_video_url, caption, "facebook")
                results["facebook"] = {"status": "success", "result": "Published to Facebook Page via Zernio"}
            except Exception as e:
                results["facebook"] = {"status": "error", "message": str(e)}

        # 2c. Meta Threads Upload via Zernio
        if "threads" in data.platforms:
            try:
                threads_text = f"{title}\n\n{description}".strip() if (title or description) else caption
                zernio_publish_video(public_video_url, threads_text, "threads")
                results["threads"] = {"status": "success", "result": "Published to Threads via Zernio"}
            except Exception as e:
                results["threads"] = {"status": "error", "message": str(e)}

        # 3. YouTube Upload (Supports choosing @BrightAxisCo, @MyInterviewCopilot, or both)
        if "youtube" in data.platforms:
            yt_targets = [a for a in (data.youtube_accounts or ["brightaxis"]) if a in YOUTUBE_ACCOUNTS] or ["brightaxis"]
            for acct_key in yt_targets:
                acct_label = YOUTUBE_ACCOUNTS[acct_key]["label"]
                res_key = f"youtube ({acct_label})"
                try:
                    yt_res = native_youtube_upload(output_path, title, description, account_key=acct_key)
                    results[res_key] = {"status": "success", "result": f"Published to {acct_label} (Video ID: {yt_res})"}
                except Exception as e:
                    results[res_key] = {"status": "error", "message": str(e)}

        return {
            "status": "success",
            "video_title": title,
            "output_file": output_filename,
            "public_video_url_used": public_video_url,
            "results": results
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}

class PublishRequest(BaseModel):
    video_filename: str
    title: str
    description: str
    caption: str
    public_base_url: str = "" # Provide ngrok URL or Render URL
    platforms: List[str] = ["instagram", "tiktok", "youtube"]
    youtube_accounts: Optional[List[str]] = None

class AIGenerationRequest(BaseModel):
    search_heading: str
    public_base_url: str = ""
    platforms: List[str] = ["instagram", "tiktok", "youtube"]

@app.post("/generate-ai-media")
async def generate_ai_media(data: AIGenerationRequest, request: Request):
    try:
        prompts = generate_video_prompts(data.search_heading)
        results = {}
        
        for platform in data.platforms:
            if platform not in prompts:
                continue
                
            prompt = prompts[platform]
            
            # Step A: Generate Video via Kling 3.0
            raw_video_filename = generate_kling_video(prompt, platform)
            
            # Step B: Add Logo
            input_path = f"output/{raw_video_filename}"
            final_filename = f"final_{raw_video_filename}"
            output_path = f"output/{final_filename}"
            logo_path = "logos/logo.png"
            
            add_logo(input_path, logo_path, output_path)
            
            # Step C: Publish
            base_url = data.public_base_url.strip().rstrip('/') if data.public_base_url else str(request.base_url).rstrip('/')
            encoded_filename = urllib.parse.quote(final_filename)
            public_video_url = f"{base_url}/output/{encoded_filename}"
            
            if platform == "instagram":
                try:
                    zernio_publish_video(public_video_url, f"Generated by AI: {prompt}", "instagram")
                    results["instagram"] = {"status": "success", "result": "Published AI video via Zernio"}
                except Exception as e:
                    results["instagram"] = {"status": "error", "message": str(e)}
                    
            elif platform == "tiktok":
                try:
                    zernio_publish_video(public_video_url, f"{data.search_heading}\n{prompt}", "tiktok")
                    results["tiktok"] = {"status": "success", "result": "Published AI video via Zernio"}
                except Exception as e:
                    results["tiktok"] = {"status": "error", "message": str(e)}
                    
            elif platform == "youtube":
                try:
                    yt_res = native_youtube_upload(output_path, data.search_heading, prompt)
                    results["youtube"] = {"status": "success", "result": f"Published natively. Video ID: {yt_res}"}
                except Exception as e:
                    results["youtube"] = {"status": "error", "message": str(e)}
                    
        return {
            "status": "success",
            "search_heading": data.search_heading,
            "prompts_used": prompts,
            "results": results
        }
        
    except Exception as e:
        return {"status": "error", "message": str(e)}

@app.post("/publish-all")
def publish_all(data: PublishRequest, request: Request):
    try:
        edited_video_path = f"output/{data.video_filename}"
        
        if not os.path.exists(edited_video_path):
            return {"status": "error", "message": f"File {edited_video_path} not found. Please process the video first."}

        # Determine Public URL for Zernio to fetch media automatically
        base_url = get_effective_base_url(data.public_base_url, request)
        encoded_filename = urllib.parse.quote(data.video_filename)
        public_video_url = f"{base_url}/output/{encoded_filename}"

        results = {}

        # 1. Instagram Upload via Zernio
        if "instagram" in data.platforms:
            try:
                zernio_publish_video(public_video_url, data.caption, "instagram")
                results["instagram"] = {"status": "success", "result": "Published via Zernio"}
            except Exception as e:
                results["instagram"] = {"status": "error", "message": str(e)}

        # 2. TikTok Upload via Zernio
        if "tiktok" in data.platforms:
            try:
                zernio_publish_video(public_video_url, f"{data.title}\n{data.description}", "tiktok")
                results["tiktok"] = {"status": "success", "result": "Published via Zernio"}
            except Exception as e:
                results["tiktok"] = {"status": "error", "message": str(e)}

        # 2b. Facebook Page Upload via Zernio
        if "facebook" in data.platforms:
            try:
                fb_caption = data.caption.strip() if data.caption else f"{data.title}\n\n{data.description}"
                zernio_publish_video(public_video_url, fb_caption, "facebook")
                results["facebook"] = {"status": "success", "result": "Published to Facebook Page via Zernio"}
            except Exception as e:
                results["facebook"] = {"status": "error", "message": str(e)}

        # 2c. Meta Threads Upload via Zernio
        if "threads" in data.platforms:
            try:
                threads_text = f"{data.title}\n\n{data.description}".strip() if (data.title or data.description) else data.caption
                zernio_publish_video(public_video_url, threads_text, "threads")
                results["threads"] = {"status": "success", "result": "Published to Threads via Zernio"}
            except Exception as e:
                results["threads"] = {"status": "error", "message": str(e)}

        # 3. YouTube Upload (Supports choosing @BrightAxisCo, @MyInterviewCopilot, or both)
        if "youtube" in data.platforms:
            yt_targets = [a for a in (data.youtube_accounts or ["brightaxis"]) if a in YOUTUBE_ACCOUNTS] or ["brightaxis"]
            for acct_key in yt_targets:
                acct_label = YOUTUBE_ACCOUNTS[acct_key]["label"]
                res_key = f"youtube ({acct_label})"
                try:
                    yt_res = native_youtube_upload(edited_video_path, data.title, data.description, account_key=acct_key)
                    results[res_key] = {"status": "success", "result": f"Published to {acct_label} (Video ID: {yt_res})"}
                except Exception as e:
                    results[res_key] = {"status": "error", "message": str(e)}

        return {
            "status": "success",
            "public_video_url_used": public_video_url,
            "results": results
        }

    except Exception as e:
        return {"status": "error", "message": str(e)}
