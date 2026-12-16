"""
Starlette/ASGI Backend Server for ViralClip AI Dashboard
100% pure Python implementation with zero dependency on Rust/pydantic_core.
Runs reliably across Windows (Smart App Control compliant), Linux Docker (Render), and macOS.
"""

import os
import sys
import json
import asyncio
import logging
import threading
import requests
from typing import Dict, Any, List, Optional
from dotenv import load_dotenv, set_key

from starlette.applications import Starlette
from starlette.responses import FileResponse, JSONResponse, HTMLResponse
from starlette.staticfiles import StaticFiles
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.routing import Route, Mount

from src.downloader import YouTubeDownloader
from src.analyzer import AudioTranscriber, ViralMomentsAnalyzer
from src.voice_gen import VoiceoverGenerator
from src.video_editor import VideoEditor
from src.uploader import YouTubeUploader, SCOPES as YT_SCOPES
from src.fb_uploader import FacebookReelsUploader
from src.channel_manager import ChannelManager
from src.local_editor import LocalVideoEditor
from src.channel_analyzer import ChannelHealthAnalyzer
from src.ai_video_gen import AIVideoGenerator
from src.seo_growth import SitesManager, SiteAuditor, ContentEngine, MultiCMSPublisher, DistributionAgent
from src.studio_3d_gen import Studio3DGenerator

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("APIServer")

# Directory setup
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT_DIR = os.path.dirname(BASE_DIR)
FRONTEND_DIR = os.path.join(ROOT_DIR, "frontend")
if not os.path.exists(FRONTEND_DIR):
    FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")

FINAL_SHORTS_DIR = os.path.join(BASE_DIR, "workspace", "final_shorts")
TEMP_DIR = os.path.join(BASE_DIR, "workspace", "temp")
RAW_UPLOADS_DIR = os.path.join(BASE_DIR, "workspace", "raw_uploads")
os.makedirs(FINAL_SHORTS_DIR, exist_ok=True)
os.makedirs(TEMP_DIR, exist_ok=True)
os.makedirs(RAW_UPLOADS_DIR, exist_ok=True)

channel_manager = ChannelManager(BASE_DIR)

# In-memory Pipeline State
pipeline_state = {
    "status": "idle",  # "idle", "processing", "completed", "error"
    "progress": 0,
    "message": "Ready to clip videos",
    "current_url": None,
    "error": None
}

def background_video_worker(req: Dict[str, Any]):
    global pipeline_state
    pipeline_state["status"] = "processing"
    pipeline_state["current_url"] = req.get("url")
    pipeline_state["progress"] = 10
    pipeline_state["message"] = "Downloading YouTube video & extracting audio..."

    try:
        # Step 1: Downloader (supports dynamic Hindi dubbed or English/original audio)
        audio_language = req.get("audio_language", "en")
        pipeline_state["message"] = f"Downloading YouTube video ({'Hindi Audio' if audio_language == 'hi' else 'English/Original Audio'})..."
        downloader = YouTubeDownloader()
        dl_data = downloader.download(req["url"], audio_language=audio_language)
        video_id = dl_data["video_id"]
        video_path = dl_data["video_path"]
        audio_path = dl_data["audio_path"]

        pipeline_state["progress"] = 30
        pipeline_state["message"] = "Transcribing audio with faster-whisper..."

        # Step 2: Transcriber
        import gc
        default_whisper = "tiny" if os.getenv("RENDER") else "base"
        whisper_model = req.get("whisper_model", default_whisper)
        transcriber = AudioTranscriber(model_size=whisper_model)
        transcript_data = transcriber.transcribe(
            audio_path,
            video_id,
            language_hint=("hi" if audio_language == "hi" else None)
        )
        del transcriber
        gc.collect()

        pipeline_state["progress"] = 55
        pipeline_state["message"] = "Analyzing viral hooks with Google Gemini AI..."

        # Step 3: Viral Moments
        max_clips = int(req.get("max_clips", 10))
        analyzer = ViralMomentsAnalyzer()
        viral_clips = analyzer.analyze_viral_moments(
            transcript_data,
            max_clips=max_clips,
            audio_language=audio_language
        )

        if not viral_clips:
            raise RuntimeError("Gemini failed to identify viral moments.")

        # Step 4: Render Shorts
        pipeline_state["progress"] = 70
        pipeline_state["message"] = f"Editing & face-cropping {len(viral_clips)} vertical Shorts..."

        enable_vo = req.get("enable_voiceover", False)
        speed_factor = float(req.get("speed_factor", 1.0))
        subtitle_color = str(req.get("subtitle_color", "yellow"))
        bgm_volume = float(req.get("bgm_volume", 0.12))
        detected_lang = transcript_data.get("language", audio_language)

        voice_gen = VoiceoverGenerator() if enable_vo else None
        editor = VideoEditor()
        lang_tag = "_hi" if (audio_language == "hi" or str(detected_lang).startswith("hi")) else ""

        for idx, clip in enumerate(viral_clips, 1):
            clip_id = clip.get("clip_id", idx)
            vo_script = clip.get("voiceover_intro", "")
            vo_path = None

            if enable_vo and vo_script:
                try:
                    vo_path = voice_gen.generate_voiceover(vo_script, f"vo_{video_id}{lang_tag}_{clip_id}.mp3")
                except Exception as e:
                    logger.warning(f"Voiceover skip: {e}")

            editor.render_short(
                video_path=video_path,
                clip_data=clip,
                words_data=transcript_data.get("words", []),
                voiceover_path=vo_path,
                output_filename=f"short_{video_id}{lang_tag}_clip_{clip_id}.mp4",
                speed_factor=speed_factor,
                color_theme=subtitle_color,
                bgm_volume=bgm_volume
            )
            progress_step = int(70 + (25 * (idx / len(viral_clips))))
            pipeline_state["progress"] = min(98, progress_step)
            pipeline_state["message"] = f"Rendered clip {idx}/{len(viral_clips)}: {clip.get('title', '')[:30]}..."

        pipeline_state["progress"] = 100
        pipeline_state["status"] = "completed"
        pipeline_state["message"] = f"Completed! Generated {len(viral_clips)} Shorts."

    except Exception as e:
        logger.error(f"Worker Error: {e}", exc_info=True)
        pipeline_state["status"] = "error"
        pipeline_state["message"] = str(e)


# Route Handlers
async def serve_index(request):
    index_path = os.path.join(FRONTEND_DIR, "index.html")
    if os.path.exists(index_path):
        return FileResponse(index_path)
    return JSONResponse({
        "status": "online",
        "service": "ViralClip AI Backend Engine",
        "version": "1.0.0",
        "health": "/api/health"
    })

async def get_status(request):
    return JSONResponse(pipeline_state)

async def health_check(request):
    import shutil
    import yt_dlp.version
    ffmpeg_avail = bool(shutil.which("ffmpeg") or os.path.exists(os.path.join(os.path.dirname(sys.executable), "ffmpeg.exe")))
    return JSONResponse({
        "status": "healthy",
        "yt_dlp_version": yt_dlp.version.__version__,
        "ffmpeg": ffmpeg_avail,
        "cookies_file": os.path.exists("cookies.txt") or os.path.exists(os.path.join(BASE_DIR, "cookies.txt")),
        "gemini_configured": bool(os.getenv("GEMINI_API_KEY")),
        "facebook_configured": bool(os.getenv("FB_PAGE_ID") and os.getenv("FB_PAGE_ACCESS_TOKEN")),
        "youtube_configured": len(channel_manager.list_channels().get("channels", [])) > 0,
        "youtube_channels_count": len(channel_manager.list_channels().get("channels", [])),
    })

async def start_generation(request):
    global pipeline_state
    if pipeline_state["status"] == "processing":
        return JSONResponse({"detail": "A video is already being processed!"}, status_code=400)

    try:
        req_data = await request.json()
    except Exception:
        return JSONResponse({"detail": "Invalid JSON body"}, status_code=400)

    threading.Thread(target=background_video_worker, args=(req_data,), daemon=True).start()
    return JSONResponse({"message": "Pipeline triggered in background"})

async def list_clips(request):
    if not os.path.exists(FINAL_SHORTS_DIR):
        return JSONResponse([])

    files = [
        f for f in os.listdir(FINAL_SHORTS_DIR)
        if f.endswith(".mp4") and not f.startswith("test_") and os.path.getsize(os.path.join(FINAL_SHORTS_DIR, f)) > 50000
    ]
    files.sort(key=lambda x: os.path.getmtime(os.path.join(FINAL_SHORTS_DIR, x)), reverse=True)

    all_metadata = {}
    for temp_f in os.listdir(TEMP_DIR):
        if temp_f.endswith("_viral_clips.json") or temp_f.endswith("_metadata.json"):
            try:
                with open(os.path.join(TEMP_DIR, temp_f), "r", encoding="utf-8") as f:
                    clips_list = json.load(f)
                    if isinstance(clips_list, list):
                        for c in clips_list:
                            all_metadata[c.get("clip_id")] = c
            except Exception:
                pass

    cat_file = os.path.join(TEMP_DIR, "clip_categories.json")
    clip_categories = {}
    if os.path.exists(cat_file):
        try:
            with open(cat_file, "r", encoding="utf-8") as cf:
                clip_categories = json.load(cf)
        except Exception:
            pass

    results = []
    for f in files:
        clip_id = None
        if "_clip_" in f:
            try:
                clip_id = int(f.split("_clip_")[1].replace(".mp4", ""))
            except ValueError:
                pass
        elif f.startswith("pro_edit_") and f.endswith(".mp4"):
            clip_id = f[len("pro_edit_"):-len(".mp4")]
        elif f.startswith("ai_gen_") and f.endswith(".mp4"):
            clip_id = f[:-len(".mp4")]

        meta = all_metadata.get(clip_id, {})
        thumb_f = f.replace(".mp4", "_thumb.jpg")
        thumb_url = f"/media/shorts/{thumb_f}" if os.path.exists(os.path.join(FINAL_SHORTS_DIR, thumb_f)) else None

        duration_val = meta.get("duration")
        if duration_val is None:
            duration_val = int(meta.get("end_time", 30) - meta.get("start_time", 0)) if meta else 45

        default_cat = "AI Studio" if f.startswith("ai_gen_") else ("Pro Edits" if f.startswith("pro_edit_") else "Uncategorized")
        results.append({
            "filename": f,
            "video_url": f"/media/shorts/{f}",
            "thumbnail_url": thumb_url,
            "clip_id": clip_id,
            "is_pro_edit": f.startswith("pro_edit_"),
            "category": clip_categories.get(f, default_cat),
            "title": meta.get("title", f.replace(".mp4", "")),
            "description": meta.get("description", ""),
            "hook_reason": meta.get("hook_reason", ""),
            "duration": duration_val
        })

    return JSONResponse(results)

async def set_clip_category(request):
    req_data = await request.json()
    filename = os.path.basename(req_data.get("filename", ""))
    category = str(req_data.get("category", "Uncategorized")).strip() or "Uncategorized"
    if not filename:
        return JSONResponse({"detail": "Invalid filename"}, status_code=400)
    cat_file = os.path.join(TEMP_DIR, "clip_categories.json")
    data = {}
    if os.path.exists(cat_file):
        try:
            with open(cat_file, "r", encoding="utf-8") as cf:
                data = json.load(cf)
        except Exception:
            data = {}
    data[filename] = category
    with open(cat_file, "w", encoding="utf-8") as cf:
        json.dump(data, cf, indent=2)
    return JSONResponse({"success": True, "filename": filename, "category": category})

async def delete_clips_batch(request):
    req_data = await request.json()
    filenames = req_data.get("filenames", [])
    deleted = []
    for raw_name in filenames:
        filename = os.path.basename(str(raw_name))
        if not filename or not filename.endswith(".mp4"):
            continue
        video_path = os.path.join(FINAL_SHORTS_DIR, filename)
        if os.path.exists(video_path):
            os.remove(video_path)
            deleted.append(filename)
        thumb_path = video_path.replace(".mp4", "_thumb.jpg")
        if os.path.exists(thumb_path):
            os.remove(thumb_path)
    return JSONResponse({"success": True, "deleted_count": len(deleted), "deleted": deleted})

async def delete_clip(request):
    filename = os.path.basename(request.path_params.get("filename", ""))
    if not filename or not filename.endswith(".mp4"):
        return JSONResponse({"detail": "Invalid filename"}, status_code=400)
    video_path = os.path.join(FINAL_SHORTS_DIR, filename)
    if not os.path.exists(video_path):
        return JSONResponse({"detail": "Clip not found"}, status_code=404)
    os.remove(video_path)
    thumb_path = video_path.replace(".mp4", "_thumb.jpg")
    if os.path.exists(thumb_path):
        os.remove(thumb_path)
    return JSONResponse({"success": True, "deleted": filename})

async def get_settings(request):
    load_dotenv(override=True)
    return JSONResponse({
        "gemini_key": os.getenv("GEMINI_API_KEY", "")[:10] + "..." if os.getenv("GEMINI_API_KEY") else "",
        "gemini_key_backup": os.getenv("GEMINI_API_KEY_BACKUP", "")[:10] + "..." if os.getenv("GEMINI_API_KEY_BACKUP") else "",
        "pexels_key": os.getenv("PEXELS_API_KEY", "")[:10] + "..." if os.getenv("PEXELS_API_KEY") else "",
        "serper_key": os.getenv("SERPER_API_KEY", "")[:10] + "..." if os.getenv("SERPER_API_KEY") else "",
        "tripo_key": os.getenv("TRIPO_API_KEY", "")[:10] + "..." if os.getenv("TRIPO_API_KEY") else "",
        "meshy_key": os.getenv("MESHY_API_KEY", "")[:10] + "..." if os.getenv("MESHY_API_KEY") else "",
        "tts_voice": "en-US-ChristopherNeural",
        "fb_page_id": os.getenv("FB_PAGE_ID", ""),
        "fb_access_token": os.getenv("FB_PAGE_ACCESS_TOKEN", "")[:10] + "..." if os.getenv("FB_PAGE_ACCESS_TOKEN") else ""
    })

async def save_settings(request):
    req_data = await request.json()
    env_file = os.path.join(BASE_DIR, ".env")
    gemini_key = req_data.get("gemini_key")
    gemini_key_backup = req_data.get("gemini_key_backup")
    pexels_key = req_data.get("pexels_key")
    fb_page_id = req_data.get("fb_page_id")
    fb_access_token = req_data.get("fb_access_token")

    if gemini_key and not gemini_key.endswith("..."):
        set_key(env_file, "GEMINI_API_KEY", gemini_key)
        os.environ["GEMINI_API_KEY"] = gemini_key
    if gemini_key_backup and not gemini_key_backup.endswith("..."):
        set_key(env_file, "GEMINI_API_KEY_BACKUP", gemini_key_backup)
        os.environ["GEMINI_API_KEY_BACKUP"] = gemini_key_backup
    if pexels_key and not pexels_key.endswith("..."):
        set_key(env_file, "PEXELS_API_KEY", pexels_key)
        os.environ["PEXELS_API_KEY"] = pexels_key
    serper_key = req_data.get("serper_key")
    if serper_key and not serper_key.endswith("..."):
        set_key(env_file, "SERPER_API_KEY", serper_key)
        os.environ["SERPER_API_KEY"] = serper_key
    for env_k, req_k in [("TRIPO_API_KEY", "tripo_key"), ("MESHY_API_KEY", "meshy_key")]:
        val = req_data.get(req_k)
        if val and not val.endswith("..."):
            set_key(env_file, env_k, val)
            os.environ[env_k] = val
    if fb_page_id:
        set_key(env_file, "FB_PAGE_ID", fb_page_id)
        os.environ["FB_PAGE_ID"] = fb_page_id
    if fb_access_token and not fb_access_token.endswith("..."):
        set_key(env_file, "FB_PAGE_ACCESS_TOKEN", fb_access_token)
        os.environ["FB_PAGE_ACCESS_TOKEN"] = fb_access_token
    return JSONResponse({"message": "All settings saved successfully"})

async def test_gemini_key(request):
    req_data = await request.json()
    api_key = req_data.get("api_key", "").strip()
    if not api_key:
        return JSONResponse({"valid": False, "message": "API key cannot be empty"})

    candidate_models = ["gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-3.8-flash"]
    last_err = None
    for model_name in candidate_models:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"
            resp = requests.post(
                url,
                headers={"Content-Type": "application/json"},
                json={"contents": [{"parts": [{"text": "Hi"}]}]},
                timeout=10
            )
            if resp.status_code == 200:
                return JSONResponse({"valid": True, "message": f"Key is active and working with {model_name}!"})
            else:
                last_err = f"HTTP {resp.status_code}: {resp.text[:150]}"
        except Exception as e:
            last_err = str(e)
            continue
    return JSONResponse({"valid": False, "message": str(last_err)})

async def facebook_status(request):
    uploader = FacebookReelsUploader()
    return JSONResponse(uploader.test_connection())

async def upload_to_facebook(request):
    req_data = await request.json()
    filename = req_data.get("filename", "")
    title = req_data.get("title")
    description = req_data.get("description")
    video_path = os.path.join(FINAL_SHORTS_DIR, filename)

    if not os.path.exists(video_path):
        return JSONResponse({"detail": "Video file not found"}, status_code=404)

    try:
        uploader = FacebookReelsUploader()
        res = uploader.upload_reel(
            video_path=video_path,
            title=title or f"Viral Short #{filename[:15]}",
            description=description
        )
        return JSONResponse(res)
    except Exception as e:
        return JSONResponse({"detail": str(e)}, status_code=500)

async def upload_client_secret(request):
    form = await request.form()
    file = form.get("file")
    if not file:
        return JSONResponse({"detail": "No file uploaded"}, status_code=400)
    target_path = os.path.join(BASE_DIR, "client_secret.json")
    content = await file.read()
    with open(target_path, "wb") as f:
        f.write(content)
    return JSONResponse({"success": True, "message": "client_secret.json uploaded successfully!"})

async def upload_cookies_file(request):
    form = await request.form()
    file = form.get("file")
    if not file:
        return JSONResponse({"detail": "No cookies.txt file uploaded"}, status_code=400)
    target_path = os.path.join(BASE_DIR, "cookies.txt")
    content = await file.read()
    with open(target_path, "wb") as f:
        f.write(content)
    return JSONResponse({"success": True, "message": "cookies.txt uploaded! Cloud YouTube downloads unlocked."})

async def upload_youtube_token(request):
    form = await request.form()
    file = form.get("file")
    if not file:
        return JSONResponse({"detail": "No token.json file uploaded"}, status_code=400)
    creds_json = (await file.read()).decode("utf-8")
    slot = form.get("slot") or channel_manager.get_next_available_slot() or "ch_1"
    client_file = os.path.join(BASE_DIR, "client_secret.json")
    entry = channel_manager.register_channel(slot, creds_json, client_file)
    return JSONResponse({"success": True, "channel": entry, "message": f"Channel connected on slot {slot}!"})

async def youtube_status(request):
    client_file = os.path.join(BASE_DIR, "client_secret.json")
    ch_data = channel_manager.list_channels()
    channels = ch_data.get("channels", [])
    default_ch = next((c for c in channels if c.get("is_default")), channels[0] if channels else None)
    return JSONResponse({
        "connected": len(channels) > 0,
        "has_client_secret": os.path.exists(client_file),
        "channel_title": default_ch["name"] if default_ch else None,
        "channels": channels,
        "default_channel_id": ch_data.get("default_channel_id"),
        "max_channels": ch_data.get("max_channels", 5)
    })

async def list_youtube_channels(request):
    client_file = os.path.join(BASE_DIR, "client_secret.json")
    ch_data = channel_manager.list_channels()
    ch_data["has_client_secret"] = os.path.exists(client_file)
    return JSONResponse(ch_data)

async def set_default_youtube_channel(request):
    req_data = await request.json()
    channel_id = req_data.get("channel_id")
    if not channel_id or not channel_manager.set_default_channel(channel_id):
        return JSONResponse({"detail": "Channel not found"}, status_code=404)
    return JSONResponse({"success": True, **channel_manager.list_channels()})

async def remove_youtube_channel(request):
    req_data = await request.json()
    channel_id = req_data.get("channel_id")
    if not channel_id or not channel_manager.remove_channel(channel_id):
        return JSONResponse({"detail": "Channel not found"}, status_code=404)
    return JSONResponse({"success": True, **channel_manager.list_channels()})

async def youtube_auth_flow(request):
    requested_slot = request.query_params.get("slot")
    if not requested_slot:
        requested_slot = channel_manager.get_next_available_slot() or "ch_1"

    client_file = channel_manager.get_client_secrets_path(requested_slot)
    if not os.path.exists(client_file):
        alt_path = os.path.join(BASE_DIR, "ai-viral-clipper", "client_secret.json")
        if os.path.exists(alt_path):
            client_file = alt_path
        else:
            return HTMLResponse(
                "<body style='background:#0b0f17;color:#fff;font-family:sans-serif;padding:30px;'>"
                "<h2 style='color:#f43f5e;'>client_secret.json missing!</h2>"
                "<p>Please download your OAuth client_secret.json from Google Cloud Console and place it into the ai-viral-clipper folder.</p>"
                "</body>"
            )

    try:
        import wsgiref.simple_server
        from google_auth_oauthlib.flow import (
            InstalledAppFlow,
            _RedirectWSGIApp,
            _ExclusiveWSGIServer,
            _WSGIRequestHandler
        )

        flow = InstalledAppFlow.from_client_secrets_file(client_file, YT_SCOPES)
        success_message = f"""
        <html>
          <head><title>YouTube Connected</title></head>
          <body style="background:#0b0f17;color:#fff;font-family:sans-serif;display:flex;align-items:center;justify-content:center;height:90vh;margin:0;text-align:center;">
            <div style="background:#131b2e;padding:40px;border-radius:24px;border:1px solid #1e293b;max-width:400px;box-shadow:0 20px 40px rgba(0,0,0,0.5);">
              <h2 style="color:#10b981;margin-bottom:10px;">YouTube Channel Connected! 🎉</h2>
              <p style="color:#94a3b8;font-size:14px;">Channel slot <b>{requested_slot}</b> authorized. This window will close automatically.</p>
            </div>
            <script>
              if (window.opener) {{
                try {{ window.opener.checkYouTubeStatus(); }} catch(e){{}}
              }}
              setTimeout(() => {{ window.close(); }}, 2000);
            </script>
          </body>
        </html>
        """
        class _HtmlRedirectWSGIApp:
            """WSGI app that renders HTML (not text/plain) so the OAuth popup closes cleanly."""
            def __init__(self, html_body: str):
                self._html = html_body.encode("utf-8")
                self.last_request_uri = None

            def __call__(self, environ, start_response):
                from wsgiref.util import request_uri
                self.last_request_uri = request_uri(environ)
                start_response(
                    "200 OK",
                    [
                        ("Content-Type", "text/html; charset=utf-8"),
                        ("Content-Length", str(len(self._html))),
                    ],
                )
                return [self._html]

        wsgi_app = _HtmlRedirectWSGIApp(success_message)
        local_server = wsgiref.simple_server.make_server(
            "localhost",
            0,
            wsgi_app,
            server_class=_ExclusiveWSGIServer,
            handler_class=_WSGIRequestHandler,
        )
        flow.redirect_uri = f"http://localhost:{local_server.server_port}/"
        auth_url, _ = flow.authorization_url(prompt="consent", access_type="offline")

        def listen_in_background():
            try:
                local_server.timeout = 180
                local_server.handle_request()
                authorization_response = wsgi_app.last_request_uri.replace("http", "https")
                flow.fetch_token(authorization_response=authorization_response)
                creds_json = flow.credentials.to_json()
                channel_manager.register_channel(requested_slot, creds_json, client_file)
                logger.info(f"Successfully saved YouTube OAuth credentials for slot {requested_slot}")
            except Exception as ex:
                logger.error(f"YouTube OAuth background listener error: {ex}")
            finally:
                try:
                    local_server.server_close()
                except Exception:
                    pass

        threading.Thread(target=listen_in_background, daemon=True).start()

        # Instantly navigate the popup window directly to Google's sign-in URL
        return HTMLResponse(
            f"""<!DOCTYPE html>
            <html>
              <head>
                <meta http-equiv="refresh" content="0; url='{auth_url}'" />
                <title>Redirecting to Google...</title>
                <script>window.location.href = "{auth_url}";</script>
              </head>
              <body style="background:#0b0f17;color:#fff;font-family:sans-serif;display:flex;align-items:center;justify-content:center;height:90vh;text-align:center;">
                <div>
                  <h3 style="color:#38bdf8;">Connecting Channel ({requested_slot})...</h3>
                  <p style="color:#94a3b8;">Redirecting you to Google sign-in. If it doesn't open automatically, <a href="{auth_url}" style="color:#f43f5e;font-weight:bold;">click here</a>.</p>
                </div>
              </body>
            </html>"""
        )
    except Exception as e:
        logger.error(f"Failed to start YouTube OAuth flow: {e}", exc_info=True)
        return HTMLResponse(
            f"<body style='background:#0b0f17;color:#fff;font-family:sans-serif;padding:30px;'>"
            f"<h2 style='color:#f43f5e;'>Authentication Failed</h2><p>{e}</p></body>"
        )

async def upload_to_youtube(request):
    req_data = await request.json()
    filename = req_data.get("filename", "")
    privacy = req_data.get("privacy", "public")
    title = req_data.get("title") or f"Viral Short #{filename[:15]} #Shorts"
    description = req_data.get("description") or "Auto-generated viral short! #Shorts #Viral"
    publish_at = req_data.get("publish_at")
    category_id = req_data.get("category_id", "24")
    tags = req_data.get("tags")
    channel_id = req_data.get("channel_id")
    video_path = os.path.join(FINAL_SHORTS_DIR, filename)

    if not os.path.exists(video_path):
        return JSONResponse({"detail": "Video file not found"}, status_code=404)

    # Format publish_at if provided (ensure ISO 8601 UTC with 'Z')
    if publish_at:
        try:
            # Handle formats like 2026-11-24T18:00 or 2026-11-24T18:00:00
            import datetime
            if "Z" not in publish_at and "+" not in publish_at:
                dt = datetime.datetime.fromisoformat(publish_at)
                # Convert to UTC ISO string
                publish_at = dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        except Exception as e:
            logger.warning(f"Publish_at format notice: {e}")

    # Check for auto-extracted high-CTR poster thumbnail
    thumb_path = video_path.replace(".mp4", "_thumb.jpg")
    thumbnail_path = thumb_path if os.path.exists(thumb_path) else None

    try:
        token_path = channel_manager.get_token_path(channel_id)
        uploader = YouTubeUploader(
            client_secrets_file=channel_manager.get_client_secrets_path(channel_id),
            token_file=token_path
        )
        await asyncio.to_thread(uploader.authenticate)
        res = await asyncio.to_thread(
            uploader.upload_short,
            video_path=video_path,
            title=title,
            description=description,
            tags=tags,
            category_id=category_id,
            privacy_status=privacy,
            publish_at=publish_at,
            thumbnail_path=thumbnail_path
        )
        return JSONResponse(res)
    except PermissionError as e:
        return JSONResponse({"detail": str(e)}, status_code=401)
    except Exception as e:
        logger.error(f"YouTube upload error: {e}", exc_info=True)
        return JSONResponse({"detail": str(e)}, status_code=500)

async def batch_schedule_youtube(request):
    req_data = await request.json()
    items = req_data.get("items", [])
    channel_id = req_data.get("channel_id")
    if not items:
        return JSONResponse({"detail": "No items provided"}, status_code=400)

    token_path = channel_manager.get_token_path(channel_id)
    uploader = YouTubeUploader(
        client_secrets_file=channel_manager.get_client_secrets_path(channel_id),
        token_file=token_path
    )
    try:
        await asyncio.to_thread(uploader.authenticate)
    except Exception as e:
        return JSONResponse({"detail": f"YouTube Authentication Failed: {e}"}, status_code=401)

    results = []
    errors = []
    for item in items:
        filename = item.get("filename")
        video_path = os.path.join(FINAL_SHORTS_DIR, filename)
        if not os.path.exists(video_path):
            errors.append(f"{filename}: File not found")
            continue

        title = item.get("title") or f"Viral Short #{filename[:15]} #Shorts"
        description = item.get("description") or "Auto-generated viral short! #Shorts #Viral"
        publish_at = item.get("publish_at")
        privacy = item.get("privacy", "private" if publish_at else "public")
        category_id = item.get("category_id", "24")
        tags = item.get("tags")

        if publish_at:
            try:
                import datetime
                if "Z" not in publish_at and "+" not in publish_at:
                    dt = datetime.datetime.fromisoformat(publish_at)
                    publish_at = dt.strftime("%Y-%m-%dT%H:%M:%SZ")
            except Exception:
                pass

        # Check for auto-extracted high-CTR poster thumbnail
        thumb_path = video_path.replace(".mp4", "_thumb.jpg")
        thumbnail_path = thumb_path if os.path.exists(thumb_path) else None

        try:
            res = await asyncio.to_thread(
                uploader.upload_short,
                video_path=video_path,
                title=title,
                description=description,
                tags=tags,
                category_id=category_id,
                privacy_status=privacy,
                publish_at=publish_at,
                thumbnail_path=thumbnail_path
            )
            results.append(res)
        except Exception as e:
            errors.append(f"{filename}: {str(e)}")

    return JSONResponse({
        "success": True,
        "scheduled_count": len(results),
        "results": results,
        "errors": errors
    })


# 2X Views Channel & Niche Preset Optimizer
NICHE_PRESETS = {
    "mrbeast": {
        "niche_name": "MrBeast / High-Energy Challenges",
        "category_id": "24",  # Entertainment
        "tags": ["MrBeast", "MrBeastShorts", "Challenge", "Insane", "Wild", "ViralShorts", "Trending", "Crazy", "Money", "Shorts"],
        "hashtags": "#MrBeast #MrBeastShorts #Challenge #Insane #Shorts #Trending",
        "timing_strategy": "evening",
        "daily_target": 2,
        "strategy_tip": "High energy titles in CAPS with exclamation marks produce 2.3x higher click-through on MrBeast style shorts! Post during prime evening hours (5-9 PM)."
    },
    "motivation": {
        "niche_name": "Motivation & Mindset",
        "category_id": "27",  # Education
        "tags": ["Motivation", "Mindset", "SuccessQuotes", "Discipline", "Stoicism", "Grindset", "Inspirational", "SelfImprovement", "Shorts"],
        "hashtags": "#Motivation #Mindset #Quotes #Success #Discipline #Stoic #Shorts",
        "timing_strategy": "peak",
        "daily_target": 3,
        "strategy_tip": "Motivation clips peak early morning (6-8 AM) and late evening (8-10 PM) when viewers look for daily inspiration and bedtime reflection."
    },
    "podcast": {
        "niche_name": "Podcasts & Deep Talks",
        "category_id": "22",  # People & Blogs
        "tags": ["Podcast", "JoeRogan", "DeepTalk", "LifeAdvice", "Wisdom", "Mindblown", "Interview", "Truth", "Shorts"],
        "hashtags": "#Podcast #DeepTalk #Interview #Wisdom #LifeLessons #Shorts #Viral",
        "timing_strategy": "evening",
        "daily_target": 2,
        "strategy_tip": "Focus on 30-50s revelation moments. Captions with high contrast and cliffhanger hooks boost completion rate by up to 85%."
    },
    "tech": {
        "niche_name": "Tech & AI Gadgets",
        "category_id": "28",  # Science & Tech
        "tags": ["Tech", "AI", "ArtificialIntelligence", "FutureTech", "Gadgets", "Innovation", "OpenAI", "Coding", "Shorts"],
        "hashtags": "#Tech #AI #ArtificialIntelligence #Gadgets #FutureTech #Shorts",
        "timing_strategy": "peak",
        "daily_target": 2,
        "strategy_tip": "Tech audiences engage during work/lunch hours (11 AM - 3 PM). Use specific keywords like 'AI tool you won't believe' for maximum CTR."
    },
    "gaming": {
        "niche_name": "Gaming Highlights & Fails",
        "category_id": "20",  # Gaming
        "tags": ["Gaming", "Gamer", "GTA5", "Minecraft", "FunnyMoments", "EpicClutch", "GamerLife", "GamePlay", "Shorts"],
        "hashtags": "#Gaming #Gamer #FunnyMoments #EpicFail #Minecraft #GTA #Shorts",
        "timing_strategy": "evening",
        "daily_target": 3,
        "strategy_tip": "Fast-paced action with sound effects and humor keeps gamers watching. Weekend and late evenings have 3x higher gaming traffic."
    },
    "comedy": {
        "niche_name": "Comedy & Skits",
        "category_id": "23",  # Comedy
        "tags": ["Comedy", "Funny", "Humor", "Relatable", "Prank", "LOL", "Funniest", "Memes", "Shorts"],
        "hashtags": "#Comedy #Funny #Relatable #Humor #Memes #Shorts #Trending",
        "timing_strategy": "evening",
        "daily_target": 2,
        "strategy_tip": "Relatable humor reaches casual audiences rapidly. The first 2 seconds must show the punchline tension."
    }
}

async def optimize_niche(request):
    req_data = await request.json()
    niche_key = req_data.get("niche", "").lower().strip()
    custom_topic = req_data.get("custom_topic", "").strip()

    if niche_key in NICHE_PRESETS:
        preset = NICHE_PRESETS[niche_key]
        return JSONResponse({
            "success": True,
            **preset
        })

    # Custom Topic analysis (using Gemini REST API if available)
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    topic_query = custom_topic or niche_key or "General Entertainment"

    if gemini_key:
        prompt = (
            f"Act as a world-class YouTube Shorts growth strategist. Analyze this channel niche / topic: '{topic_query}'.\n"
            f"Provide an optimized JSON configuration to get 2x more views on YouTube Shorts:\n"
            f"Return ONLY valid JSON with keys:\n"
            f"- 'niche_name': readable title\n"
            f"- 'category_id': one of '24' (Entertainment), '27' (Education), '28' (Tech), '20' (Gaming), '22' (People/Blogs), '23' (Comedy)\n"
            f"- 'tags': list of 8-10 high search volume tags\n"
            f"- 'hashtags': space-separated string of 5-6 viral hashtags starting with #\n"
            f"- 'timing_strategy': one of 'peak', 'evening', 'spaced4', 'spaced6'\n"
            f"- 'daily_target': number (1, 2, or 3)\n"
            f"- 'strategy_tip': 1-2 sentence actionable tip to maximize algorithmic CTR and retention for this niche."
        )
        candidate_models = ["gemini-2.5-flash", "gemini-1.5-flash", "gemini-2.0-flash"]
        for m in candidate_models:
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={gemini_key}"
                resp = requests.post(
                    url,
                    headers={"Content-Type": "application/json"},
                    json={"contents": [{"parts": [{"text": prompt}]}]},
                    timeout=10
                )
                if resp.status_code == 200:
                    raw_text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                    clean_json = raw_text.strip()
                    if "```json" in clean_json:
                        clean_json = clean_json.split("```json")[1].split("```")[0].strip()
                    elif "```" in clean_json:
                        clean_json = clean_json.split("```")[1].split("```")[0].strip()
                    parsed = json.loads(clean_json)
                    return JSONResponse({"success": True, **parsed})
            except Exception as e:
                logger.warning(f"Gemini niche analysis attempt failed on {m}: {e}")
                continue

    # Fallback if no Gemini key or offline
    words = [w.capitalize() for w in topic_query.replace("-", " ").split() if w]
    clean_topic = "".join(words) or "Viral"
    fallback_tags = [clean_topic, f"{clean_topic}Shorts", "Viral", "Trending", "Shorts", "Explore", "ForYou"]
    fallback_hashtags = f"#{clean_topic} #{clean_topic}Shorts #Shorts #Viral #Trending"
    return JSONResponse({
        "success": True,
        "niche_name": f"{topic_query.capitalize()} Custom Niche",
        "category_id": "24",
        "tags": fallback_tags,
        "hashtags": fallback_hashtags,
        "timing_strategy": "peak",
        "daily_target": 2,
        "strategy_tip": f"For {topic_query}, keep titles concise, include the main keyword in the first 3 words, and post 2 high-quality clips daily during peak traffic hours."
    })


# =========================================================
# Local Video Editor (CapCut-Style) Endpoints
# =========================================================
editor_state = {
    "status": "idle",  # "idle", "processing", "completed", "error"
    "progress": 0,
    "message": "Ready to edit raw video",
    "result": None,
    "error": None
}

def _run_local_editor_worker(raw_path: str, options: Dict[str, Any]):
    global editor_state
    editor_state["status"] = "processing"
    editor_state["progress"] = 5
    editor_state["message"] = "Initializing AI CapCut Editor..."
    editor_state["result"] = None
    editor_state["error"] = None

    def progress_cb(pct: int, msg: str):
        editor_state["progress"] = pct
        editor_state["message"] = msg

    try:
        editor = LocalVideoEditor(temp_dir=TEMP_DIR, output_dir=FINAL_SHORTS_DIR)
        res = editor.render_pro_edit(raw_path, options, progress_cb=progress_cb)
        editor_state["status"] = "completed"
        editor_state["progress"] = 100
        editor_state["message"] = "Pro CapCut-Style Video Ready!"
        editor_state["result"] = res
    except Exception as e:
        logger.error(f"Local Editor error: {e}", exc_info=True)
        editor_state["status"] = "error"
        editor_state["error"] = str(e)
        editor_state["message"] = f"Edit failed: {e}"

async def get_editor_status(request):
    return JSONResponse(editor_state)

async def upload_and_render_local_video(request):
    if editor_state["status"] == "processing":
        return JSONResponse({"detail": "An edit job is already running"}, status_code=400)

    form = await request.form()
    file = form.get("file")
    if not file:
        return JSONResponse({"detail": "No video file uploaded"}, status_code=400)

    options_raw = form.get("options", "{}")
    try:
        options = json.loads(options_raw) if isinstance(options_raw, str) else {}
    except Exception:
        options = {}

    safe_name = f"raw_{int(threading.get_ident())}_{os.path.basename(file.filename or 'video.mp4')}"
    raw_path = os.path.join(RAW_UPLOADS_DIR, safe_name)

    with open(raw_path, "wb") as out_f:
        while True:
            chunk = await file.read(1024 * 1024)
            if not chunk:
                break
            out_f.write(chunk)

    threading.Thread(target=_run_local_editor_worker, args=(raw_path, options), daemon=True).start()
    return JSONResponse({"status": "started", "message": "Raw video uploaded! AI Editor started."})


async def analyze_channel_health_endpoint(request):
    try:
        req_data = await request.json()
    except Exception:
        return JSONResponse({"detail": "Invalid JSON body"}, status_code=400)
    channel_url = (req_data.get("channel_url") or "").strip()
    if not channel_url:
        return JSONResponse({"detail": "Please paste a YouTube channel URL!"}, status_code=400)
    try:
        analyzer = ChannelHealthAnalyzer()
        result = analyzer.analyze_channel_health(channel_url)
        return JSONResponse(result)
    except Exception as e:
        logger.error(f"Channel health analysis error: {e}", exc_info=True)
        return JSONResponse({"detail": str(e)}, status_code=400)


# Routes Assembly
ai_gen_state = {
    "status": "idle",
    "progress": 0,
    "message": "Ready to generate original 9:16 Shorts.",
    "result": None,
    "error": None,
}


async def ai_gen_ideas(request):
    try:
        req_data = await request.json()
        niche = req_data.get("niche", "")
        mode = req_data.get("mode", "quiz")
        language = req_data.get("language", "hinglish")
        gen = AIVideoGenerator(temp_dir=TEMP_DIR, output_dir=FINAL_SHORTS_DIR)
        ideas = await asyncio.to_thread(gen.find_ideas, niche, mode, language)
        return JSONResponse({"success": True, "ideas": ideas})
    except Exception as e:
        logger.error(f"AI idea finder error: {e}", exc_info=True)
        return JSONResponse({"detail": str(e)}, status_code=500)


async def ai_gen_script(request):
    try:
        req_data = await request.json()
        topic = (req_data.get("topic") or "").strip()
        if not topic:
            return JSONResponse({"detail": "Topic is required"}, status_code=400)
        mode = req_data.get("mode", "quiz")
        language = req_data.get("language", "hinglish")
        num_items = int(req_data.get("num_items", 4))
        gen = AIVideoGenerator(temp_dir=TEMP_DIR, output_dir=FINAL_SHORTS_DIR)
        script = await asyncio.to_thread(gen.generate_script, topic, mode, language, num_items)
        return JSONResponse({"success": True, "script": script})
    except Exception as e:
        logger.error(f"AI script generation error: {e}", exc_info=True)
        return JSONResponse({"detail": str(e)}, status_code=500)


async def ai_gen_status(request):
    return JSONResponse(ai_gen_state)


async def ai_gen_render(request):
    global ai_gen_state
    if ai_gen_state.get("status") == "processing":
        return JSONResponse({"detail": "An AI Short is already rendering. Please wait."}, status_code=409)

    req_data = await request.json()
    script_data = req_data.get("script")
    topic = (req_data.get("topic") or "").strip()
    mode = req_data.get("mode", "quiz")
    language = req_data.get("language", "hinglish")
    voice = req_data.get("voice", "en-IN-PrabhatNeural")
    num_items = int(req_data.get("num_items", 4))
    kids_mode = bool(req_data.get("kids_mode", True))
    auto_upload = bool(req_data.get("auto_upload", False))
    channel_id = req_data.get("channel_id")
    privacy = req_data.get("privacy", "private")

    if not script_data and not topic:
        return JSONResponse({"detail": "Provide either a topic or generated script."}, status_code=400)

    ai_gen_state = {
        "status": "processing",
        "progress": 5,
        "message": "Initializing AI Video Studio...",
        "result": None,
        "error": None,
    }

    def _worker():
        global ai_gen_state
        try:
            gen = AIVideoGenerator(temp_dir=TEMP_DIR, output_dir=FINAL_SHORTS_DIR)
            active_script = script_data
            if not active_script:
                ai_gen_state["message"] = f"Writing {mode.title()} script with Gemini 2.5 Flash..."
                ai_gen_state["progress"] = 10
                active_script = gen.generate_script(topic, mode, language, num_items)

            def _cb(msg, pct):
                ai_gen_state["message"] = msg
                ai_gen_state["progress"] = pct

            if (active_script.get("mode") or mode) == "quiz":
                res = gen.render_quiz_short(active_script, voice=voice, kids_mode=kids_mode, progress_cb=_cb)
            else:
                res = gen.render_story_short(active_script, voice=voice, kids_mode=kids_mode, progress_cb=_cb)

            if auto_upload:
                ai_gen_state["message"] = "Uploading rendered Short to YouTube..."
                ai_gen_state["progress"] = 95
                video_path = os.path.join(FINAL_SHORTS_DIR, res["filename"])
                thumb_path = video_path.replace(".mp4", "_thumb.jpg")
                token_path = channel_manager.get_token_path(channel_id)
                uploader = YouTubeUploader(
                    client_secrets_file=channel_manager.get_client_secrets_path(channel_id),
                    token_file=token_path,
                )
                uploader.authenticate()
                yt_res = uploader.upload_short(
                    video_path=video_path,
                    title=res.get("title", "AI Short #Shorts"),
                    description=res.get("description", ""),
                    tags=res.get("tags", ["Shorts"]),
                    privacy_status=privacy,
                    thumbnail_path=thumb_path if os.path.exists(thumb_path) else None,
                )
                res["youtube_url"] = yt_res.get("url")

            ai_gen_state = {
                "status": "completed",
                "progress": 100,
                "message": "100% Original 9:16 Short Ready!",
                "result": res,
                "error": None,
            }
        except Exception as ex:
            logger.error(f"AI Video Gen worker error: {ex}", exc_info=True)
            ai_gen_state = {
                "status": "error",
                "progress": 0,
                "message": f"Error: {ex}",
                "result": None,
                "error": str(ex),
            }

    threading.Thread(target=_worker, daemon=True).start()
    return JSONResponse({"success": True, "message": "AI Short rendering started."})


SEO_OUTPUT_DIR = os.path.join(BASE_DIR, "workspace", "seo_output")
os.makedirs(SEO_OUTPUT_DIR, exist_ok=True)
sites_manager = SitesManager(os.path.join(BASE_DIR, "sites_config.json"))


async def seo_list_sites(request):
    return JSONResponse({"success": True, "sites": sites_manager.list_sites()})


async def seo_save_site(request):
    req_data = await request.json()
    if not (req_data.get("url") or "").strip():
        return JSONResponse({"detail": "Website URL is required"}, status_code=400)
    saved = sites_manager.save_site(req_data)
    return JSONResponse({"success": True, "site": saved, "sites": sites_manager.list_sites()})


async def seo_delete_site(request):
    site_id = request.path_params.get("site_id", "")
    ok = sites_manager.delete_site(site_id)
    return JSONResponse({"success": ok, "sites": sites_manager.list_sites()})


async def seo_run_audit(request):
    try:
        req_data = await request.json()
        url = (req_data.get("url") or "").strip()
        niche = (req_data.get("niche") or "").strip()
        if not url:
            return JSONResponse({"detail": "Website URL is required"}, status_code=400)
        auditor = SiteAuditor()
        res = await asyncio.to_thread(auditor.run_full_audit, url, niche, SEO_OUTPUT_DIR)
        return JSONResponse({"success": True, **res})
    except Exception as e:
        logger.error(f"SEO audit error: {e}", exc_info=True)
        return JSONResponse({"detail": str(e)}, status_code=500)


async def seo_rewrite_weak(request):
    try:
        req_data = await request.json()
        weak_page = req_data.get("weak_page") or {}
        url = (req_data.get("url") or "").strip()
        niche = (req_data.get("niche") or "").strip()
        internal_links = req_data.get("internal_links") or [url]
        if not url or not weak_page:
            return JSONResponse({"detail": "Website URL and weak_page are required"}, status_code=400)
        engine = ContentEngine(SEO_OUTPUT_DIR)
        article = await asyncio.to_thread(engine.rewrite_weak_blog, weak_page, url, niche, internal_links)
        return JSONResponse({"success": True, "article": article})
    except Exception as e:
        logger.error(f"SEO rewrite weak error: {e}", exc_info=True)
        return JSONResponse({"detail": str(e)}, status_code=500)


async def seo_generate_blog(request):
    try:
        req_data = await request.json()
        url = (req_data.get("url") or "").strip()
        niche = (req_data.get("niche") or "").strip()
        keyword = (req_data.get("keyword") or "").strip()
        tone = (req_data.get("tone") or "Helpful, engaging, authoritative").strip()
        internal_links = req_data.get("internal_links") or [url]
        if not url or not keyword:
            return JSONResponse({"detail": "Website URL and target keyword are required"}, status_code=400)
        engine = ContentEngine(SEO_OUTPUT_DIR)
        article = await asyncio.to_thread(
            engine.generate_blog_and_faq, url, niche, keyword, tone, internal_links
        )
        return JSONResponse({"success": True, "article": article})
    except Exception as e:
        logger.error(f"SEO blog generation error: {e}", exc_info=True)
        return JSONResponse({"detail": str(e)}, status_code=500)


async def seo_publish_article(request):
    try:
        req_data = await request.json()
        article = req_data.get("article")
        url = (req_data.get("url") or "").strip()
        method = req_data.get("method", "local")
        webhook_url = req_data.get("webhook_url", "")
        if not article or not url:
            return JSONResponse({"detail": "Article data and website URL are required"}, status_code=400)
        pub = MultiCMSPublisher()
        res = await asyncio.to_thread(pub.publish, article, url, method, webhook_url)
        return JSONResponse({"success": True, **res})
    except Exception as e:
        logger.error(f"SEO publish error: {e}", exc_info=True)
        return JSONResponse({"detail": str(e)}, status_code=500)


async def seo_social_and_community(request):
    try:
        req_data = await request.json()
        url = (req_data.get("url") or "").strip()
        niche = (req_data.get("niche") or "").strip()
        title = (req_data.get("title") or niche or url).strip()
        summary = (req_data.get("summary") or "").strip()
        query = (req_data.get("query") or niche or title).strip()
        agent = DistributionAgent()
        social_kit = await asyncio.to_thread(agent.generate_social_kit, url, niche, title, summary)
        reddit_threads = await asyncio.to_thread(agent.scout_reddit_threads, url, niche, query)
        return JSONResponse({
            "success": True,
            "social_kit": social_kit,
            "reddit_threads": reddit_threads,
        })
    except Exception as e:
        logger.error(f"SEO social/community error: {e}", exc_info=True)
        return JSONResponse({"detail": str(e)}, status_code=500)


MODELS_DIR = os.path.join(BASE_DIR, "workspace", "models")
os.makedirs(MODELS_DIR, exist_ok=True)


async def studio3d_generate(request):
    ref_tmp = None
    try:
        ctype = request.headers.get("content-type", "")
        if "multipart/form-data" in ctype:
            form = await request.form()
            prompt = str(form.get("prompt") or "").strip()
            style = str(form.get("style") or "Stylized Character")
            engine = str(form.get("engine") or "huggingface")
            up_file = form.get("image")
            if up_file and hasattr(up_file, "read"):
                raw_bytes = await up_file.read()
                if raw_bytes:
                    ref_tmp = os.path.join(TEMP_DIR, f"s3d_ref_{int(time.time())}.png")
                    with open(ref_tmp, "wb") as rf:
                        rf.write(raw_bytes)
        else:
            req_data = await request.json()
            prompt = (req_data.get("prompt") or "").strip()
            style = req_data.get("style", "Stylized Character")
            engine = req_data.get("engine", "huggingface")

        if not prompt and not ref_tmp:
            return JSONResponse({"detail": "Provide a 3D prompt or reference image"}, status_code=400)
        if not prompt:
            prompt = "stylized 3d character from reference image"

        gen = Studio3DGenerator(MODELS_DIR)
        model = await asyncio.to_thread(gen.generate_model, prompt, style, engine, ref_tmp)
        return JSONResponse({"success": True, "model": model})
    except Exception as e:
        logger.error(f"3D generation error: {e}", exc_info=True)
        return JSONResponse({"detail": str(e)}, status_code=500)
    finally:
        if ref_tmp and os.path.exists(ref_tmp):
            os.remove(ref_tmp)


async def studio3d_list_models(request):
    gen = Studio3DGenerator(MODELS_DIR)
    return JSONResponse({"success": True, "models": gen.list_models()})


async def studio3d_delete_model(request):
    filename = request.path_params.get("filename", "")
    gen = Studio3DGenerator(MODELS_DIR)
    ok = gen.delete_model(filename)
    return JSONResponse({"success": ok})


routes = [
    Route("/", endpoint=serve_index, methods=["GET"]),
    Route("/api/status", endpoint=get_status, methods=["GET"]),
    Route("/api/health", endpoint=health_check, methods=["GET"]),
    Route("/api/generate", endpoint=start_generation, methods=["POST"]),
    Route("/api/clips", endpoint=list_clips, methods=["GET"]),
    Route("/api/clips/category", endpoint=set_clip_category, methods=["POST"]),
    Route("/api/clips/delete-batch", endpoint=delete_clips_batch, methods=["POST"]),
    Route("/api/clips/{filename}", endpoint=delete_clip, methods=["DELETE"]),
    Route("/api/settings", endpoint=get_settings, methods=["GET"]),
    Route("/api/settings", endpoint=save_settings, methods=["POST"]),
    Route("/api/settings/cookies", endpoint=upload_cookies_file, methods=["POST"]),
    Route("/api/gemini/test", endpoint=test_gemini_key, methods=["POST"]),
    Route("/api/facebook/status", endpoint=facebook_status, methods=["GET"]),
    Route("/api/facebook/upload", endpoint=upload_to_facebook, methods=["POST"]),
    Route("/api/youtube/status", endpoint=youtube_status, methods=["GET"]),
    Route("/api/youtube/channels", endpoint=list_youtube_channels, methods=["GET"]),
    Route("/api/youtube/channels/default", endpoint=set_default_youtube_channel, methods=["POST"]),
    Route("/api/youtube/channels/remove", endpoint=remove_youtube_channel, methods=["POST"]),
    Route("/api/youtube/auth", endpoint=youtube_auth_flow, methods=["GET"]),
    Route("/api/youtube/upload", endpoint=upload_to_youtube, methods=["POST"]),
    Route("/api/youtube/schedule-batch", endpoint=batch_schedule_youtube, methods=["POST"]),
    Route("/api/youtube/optimize-niche", endpoint=optimize_niche, methods=["POST"]),
    Route("/api/channel/analyze", endpoint=analyze_channel_health_endpoint, methods=["POST"]),
    Route("/api/youtube/upload-secret", endpoint=upload_client_secret, methods=["POST"]),
    Route("/api/youtube/upload-token", endpoint=upload_youtube_token, methods=["POST"]),
    Route("/api/editor/status", endpoint=get_editor_status, methods=["GET"]),
    Route("/api/editor/render", endpoint=upload_and_render_local_video, methods=["POST"]),
    Route("/api/ai-gen/ideas", endpoint=ai_gen_ideas, methods=["POST"]),
    Route("/api/ai-gen/script", endpoint=ai_gen_script, methods=["POST"]),
    Route("/api/ai-gen/render", endpoint=ai_gen_render, methods=["POST"]),
    Route("/api/ai-gen/status", endpoint=ai_gen_status, methods=["GET"]),
    Route("/api/seo/sites", endpoint=seo_list_sites, methods=["GET"]),
    Route("/api/seo/sites", endpoint=seo_save_site, methods=["POST"]),
    Route("/api/seo/sites/{site_id}", endpoint=seo_delete_site, methods=["DELETE"]),
    Route("/api/seo/audit", endpoint=seo_run_audit, methods=["POST"]),
    Route("/api/seo/rewrite-weak", endpoint=seo_rewrite_weak, methods=["POST"]),
    Route("/api/seo/generate-blog", endpoint=seo_generate_blog, methods=["POST"]),
    Route("/api/seo/publish", endpoint=seo_publish_article, methods=["POST"]),
    Route("/api/seo/social-kit", endpoint=seo_social_and_community, methods=["POST"]),
    Route("/api/3d/generate", endpoint=studio3d_generate, methods=["POST"]),
    Route("/api/3d/models", endpoint=studio3d_list_models, methods=["GET"]),
    Route("/api/3d/models/{filename}", endpoint=studio3d_delete_model, methods=["DELETE"]),
    Mount("/media/shorts", app=StaticFiles(directory=FINAL_SHORTS_DIR), name="media_shorts"),
    Mount("/media/models", app=StaticFiles(directory=MODELS_DIR), name="media_models"),
]

if os.path.exists(FRONTEND_DIR):
    routes.append(Mount("/static", app=StaticFiles(directory=FRONTEND_DIR), name="static"))
    css_dir = os.path.join(FRONTEND_DIR, "css")
    js_dir = os.path.join(FRONTEND_DIR, "js")
    if os.path.exists(css_dir):
        routes.append(Mount("/css", app=StaticFiles(directory=css_dir), name="css"))
    if os.path.exists(js_dir):
        routes.append(Mount("/js", app=StaticFiles(directory=js_dir), name="js"))

middleware = [
    Middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
]

app = Starlette(routes=routes, middleware=middleware)

if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    print("\n" + "=" * 60)
    print(f"🚀 ViralClip AI Web Server starting on port: {port}")
    print("=" * 60 + "\n")
    uvicorn.run("src.api:app", host="0.0.0.0", port=port, reload=False)
