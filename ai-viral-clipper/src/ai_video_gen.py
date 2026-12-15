"""
AI Original Shorts Generator (9:16 Vertical 1080x1920)
Supports:
1. Viral Idea Finder & Script Writer via Gemini 2.5 Flash
2. Mode 1: Quiz Mode (Pillow 9:16 cards + 5s animated countdown bar + green answer reveal + Edge-TTS)
3. Mode 2: Story / Facts Mode (Pexels 9:16 stock clips + Edge-TTS + burned bold centered subtitles)
"""

import os
import re
import sys
import json
import time
import math
import shutil
import asyncio
import logging
import subprocess
import textwrap
from typing import Dict, Any, List, Optional, Tuple

import requests
import edge_tts
from PIL import Image, ImageDraw, ImageFont

from src.asset_vault import AssetVault

logger = logging.getLogger(__name__)

WIDTH = 1080
HEIGHT = 1920
FPS = 30


def _find_ffmpeg() -> str:
    sys_ffmpeg = shutil.which("ffmpeg")
    if sys_ffmpeg:
        return sys_ffmpeg
    venv_ffmpeg = os.path.join(os.path.dirname(sys.executable), "ffmpeg.exe")
    if os.path.exists(venv_ffmpeg):
        return venv_ffmpeg
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def _find_font(bold: bool = True, hindi: bool = False) -> Optional[str]:
    """Finds a reliable TTF/TTC font on Windows or Linux (with Devanagari support for Hindi)."""
    if hindi:
        candidates = [
            r"C:\Windows\Fonts\NirmalaB.ttf" if bold else r"C:\Windows\Fonts\Nirmala.ttf",
            r"C:\Windows\Fonts\Nirmala.ttc",
            r"C:\Windows\Fonts\mangalb.ttf",
            r"C:\Windows\Fonts\mangal.ttf",
            "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
        ]
    else:
        candidates = [
            r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf",
            r"C:\Windows\Fonts\segoeuib.ttf" if bold else r"C:\Windows\Fonts\segoeui.ttf",
            r"C:\Windows\Fonts\calibrib.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
    for path in candidates:
        if os.path.exists(path):
            return path
    return None


def _load_font(size: int, bold: bool = True, hindi: bool = False) -> ImageFont.FreeTypeFont:
    path = _find_font(bold=bold, hindi=hindi)
    if path:
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            pass
    return ImageFont.load_default()


def _has_devanagari(text: str) -> bool:
    return any("\u0900" <= ch <= "\u097F" for ch in (text or ""))


def _extract_json(raw: str) -> Any:
    text = (raw or "").strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence:
        text = fence.group(1).strip()
    return json.loads(text)


def _format_ass_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    cs = int(round((seconds - int(seconds)) * 100))
    if cs >= 100:
        cs = 99
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


class AIVideoGenerator:
    """Generates 100% original 9:16 vertical Shorts in Quiz or Story/Facts mode."""

    def __init__(self, temp_dir: str, output_dir: str):
        self.temp_dir = os.path.abspath(temp_dir)
        self.output_dir = os.path.abspath(output_dir)
        os.makedirs(self.temp_dir, exist_ok=True)
        os.makedirs(self.output_dir, exist_ok=True)
        self.ffmpeg_path = _find_ffmpeg()
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.vault = AssetVault(os.path.join(base_dir, "assets"))

    def _call_gemini(self, prompt: str) -> str:
        from google import genai
        keys = [
            os.getenv("GEMINI_API_KEY", "").strip(),
            os.getenv("GEMINI_API_KEY_BACKUP", "").strip(),
        ]
        keys = [k for k in keys if k]
        if not keys:
            raise RuntimeError("GEMINI_API_KEY is not configured. Please add it in API Keys & Cookies.")

        candidate_models = [
            "gemini-3.5-flash-lite",
            "gemini-3.5-flash",
            "gemini-3.8-flash",
        ]
        last_err = None
        for idx, key in enumerate(keys):
            client = genai.Client(api_key=key)
            for model_name in candidate_models:
                for attempt in range(2):
                    try:
                        resp = client.models.generate_content(
                            model=model_name,
                            contents=prompt,
                        )
                        if resp.text:
                            return resp.text
                    except Exception as e:
                        last_err = e
                        err_str = str(e)
                        logger.warning(f"Gemini key #{idx + 1} model '{model_name}' (try {attempt + 1}) failed: {e}")
                        if ("503" in err_str or "429" in err_str) and attempt == 0:
                            time.sleep(1.5)
                            continue
                        break
        raise RuntimeError(f"Gemini API error: {last_err}")

    def find_ideas(self, niche: str = "", mode: str = "quiz", language: str = "hinglish") -> List[Dict[str, str]]:
        niche_txt = niche.strip() or "General Knowledge, Amazing Facts & Psychology"
        lang_hint = {
            "hindi": "Hindi (Devanagari or easy spoken Hindi)",
            "english": "English",
            "hinglish": "Hinglish (catchy Indian YouTube Shorts style, Roman Hindi + English)",
        }.get(language, "Hinglish")

        prompt = f"""
You are a viral YouTube Shorts strategist.
Generate 5 high-CTR, high-retention 9:16 YouTube Shorts ideas for:
- Mode: {"Interactive MCQ Quiz Shorts" if mode == "quiz" else "45-second Mind-Blowing Story/Facts Shorts"}
- Niche/Topic area: {niche_txt}
- Language style: {lang_hint}

Return ONLY valid JSON as an array of 5 objects with these exact keys:
[
  {{
    "title": "Catchy Short title under 65 chars",
    "topic": "Exact topic prompt to feed into the generator",
    "hook": "Opening 3-second hook line",
    "why_viral": "Short 1-line reason why viewers watch till end"
  }}
]
"""
        raw = self._call_gemini(prompt)
        data = _extract_json(raw)
        if not isinstance(data, list):
            raise ValueError("Gemini did not return a JSON list of ideas.")
        return data[:5]

    def generate_script(
        self,
        topic: str,
        mode: str = "quiz",
        language: str = "hinglish",
        num_items: int = 4,
    ) -> Dict[str, Any]:
        lang_instruction = {
            "hindi": "Write spoken narration and on-screen text in clear, natural Hindi (Devanagari script for Hindi narration, simple words).",
            "english": "Write crisp, punchy American-style YouTube Shorts English.",
            "hinglish": "Write in catchy Hinglish (Roman script mixing simple Hindi + English words, easy to read on screen and natural for Indian voiceover).",
        }.get(language, "Write in catchy Hinglish.")

        if mode == "quiz":
            num_items = max(3, min(5, int(num_items or 4)))
            prompt = f"""
Create a viral YouTube Shorts MCQ Quiz script on the topic: "{topic}"
Number of questions: {num_items}
Language: {lang_instruction}

Rules:
- Each question must be concise (under 95 characters) so it fits cleanly on a 9:16 mobile card.
- Exactly 4 short options per question (each under 32 characters).
- Include `correct_index` (0, 1, 2, or 3), a punchy 1-line `explanation` (under 80 characters), `prop_keyword` (2-3 simple ENGLISH words for 3D icon lookup, e.g. "ringed planet", "lion", "microscope", "rocket", "trophy"), and `character_role` ("boy", "girl", "male", or "female").
- Also generate SEO-optimized YouTube `title` (with #Shorts), `description`, and `tags` (list of 8-12 strings).

Return ONLY valid JSON:
{{
  "mode": "quiz",
  "title": "...",
  "description": "...",
  "tags": ["Quiz", "GK", "Shorts"],
  "bgm_mood": "happy",
  "hook_text": "Short 4-6 word hook",
  "questions": [
    {{
      "question": "...",
      "options": ["...", "...", "...", "..."],
      "correct_index": 0,
      "explanation": "...",
      "prop_keyword": "ringed planet",
      "character_role": "boy"
    }}
  ]
}}
"""
        else:
            prompt = f"""
Create a 45-second viral YouTube Shorts Story/Facts script on the topic: "{topic}"
Language: {lang_instruction}

Rules:
- Break the 45-second script into 7 to 9 fast-paced scenes (each scene ~4-5 seconds so visuals change every 4-5 seconds!).
- Scene 1 MUST be a scroll-stopping 3-second hook.
- Total spoken words across all scenes should be around 95-115 words (~40-48 seconds).
- For each scene, provide:
  - `narration`: spoken voiceover line for that scene (10-16 words)
  - `prop_keyword`: 2-3 simple ENGLISH keywords for our 3D Prop Vault (e.g. "rocket", "brain", "earth", "money", "lion", "fire", "trophy", "microscope")
  - `character_mood`: one of "curious", "thinking", "happy", "excited"
  - `bg_theme`: one of "cosmic_purple", "cyber_navy", "crimson_energy", "emerald_deep", "golden_royal", "kids_bright"
  - `pexels_query`: 2-4 simple ENGLISH keywords for stock video search
  - `highlight_word`: 1-2 word badge shown at top of screen
- Also generate SEO-optimized YouTube `title` (with #Shorts), `description`, and `tags` (list of 8-12 strings).

Return ONLY valid JSON:
{{
  "mode": "story",
  "title": "...",
  "description": "...",
  "tags": ["Facts", "Story", "Shorts"],
  "bgm_mood": "viral",
  "scenes": [
    {{
      "narration": "...",
      "prop_keyword": "rocket space",
      "character_mood": "excited",
      "bg_theme": "cosmic_purple",
      "pexels_query": "galaxy stars dark",
      "highlight_word": "MIND BLOWN"
    }}
  ]
}}
"""
        raw = self._call_gemini(prompt)
        data = _extract_json(raw)
        data["mode"] = mode
        return data

    def _clean_tts_text(self, text: str) -> str:
        # Remove emojis/non-speech symbols while keeping Devanagari, Latin, digits, and punctuation
        cleaned = re.sub(r"[^\w\s.,!?;:'\"()\-\u0900-\u097F]", " ", text or "")
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        return cleaned or "Hello friends, let us begin!"

    async def _tts_with_boundaries(
        self, text: str, voice: str, out_mp3: str
    ) -> Tuple[float, List[Dict[str, Any]]]:
        """Generates Edge-TTS MP3 and captures WordBoundary timestamps (in seconds)."""
        clean_text = self._clean_tts_text(text)
        fallback_voices = [
            voice,
            "en-IN-PrabhatNeural",
            "hi-IN-SwaraNeural",
            "en-IN-NeerjaNeural",
            "en-US-ChristopherNeural",
        ]
        # Deduplicate while preserving order
        seen = set()
        candidates = [v for v in fallback_voices if v and not (v in seen or seen.add(v))]

        last_err = None
        for v in candidates:
            try:
                communicate = edge_tts.Communicate(clean_text, v)
                boundaries: List[Dict[str, Any]] = []
                got_audio = False
                with open(out_mp3, "wb") as f:
                    async for chunk in communicate.stream():
                        ctype = chunk.get("type")
                        if ctype == "audio":
                            f.write(chunk["data"])
                            got_audio = True
                        elif ctype == "WordBoundary":
                            start_s = chunk.get("offset", 0) / 10_000_000.0
                            dur_s = chunk.get("duration", 0) / 10_000_000.0
                            boundaries.append({
                                "text": chunk.get("text", ""),
                                "start": start_s,
                                "end": start_s + max(dur_s, 0.15),
                            })
                if got_audio and os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 100:
                    dur = self._get_media_duration(out_mp3)
                    return dur, boundaries
            except Exception as ex:
                last_err = ex
                logger.warning(f"Edge-TTS voice '{v}' failed ({ex}); trying fallback...")
        raise RuntimeError(f"All Edge-TTS voices failed: {last_err}")

    def _run_tts(self, text: str, voice: str, out_mp3: str) -> Tuple[float, List[Dict[str, Any]]]:
        return asyncio.run(self._tts_with_boundaries(text, voice, out_mp3))

    def _get_media_duration(self, path: str) -> float:
        cmd = [self.ffmpeg_path, "-i", path]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr or "")
        if m:
            h, mn, s = int(m.group(1)), int(m.group(2)), float(m.group(3))
            return max(0.5, h * 3600 + mn * 60 + s)
        return 3.0

    def _run_ffmpeg(self, args: List[str], desc: str = "ffmpeg"):
        cmd = [self.ffmpeg_path, "-y", "-hide_banner", "-loglevel", "error"] + args
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"{desc} failed: {proc.stderr.strip()}")

    def _paste_3d_asset(
        self,
        base_img: Image.Image,
        asset_path: Optional[str],
        cx: int,
        cy: int,
        target_size: int = 160,
        bob_tick: int = 0,
    ) -> bool:
        """Pastes a transparent 3D PNG prop/character onto base_img with smooth vertical bobbing."""
        if not asset_path or not os.path.exists(asset_path):
            return False
        try:
            with Image.open(asset_path) as icon:
                rgba = icon.convert("RGBA")
                rgba.thumbnail((target_size, target_size), Image.Resampling.LANCZOS)
                bob = int(math.sin(bob_tick * 0.65) * 7)
                px = int(cx - rgba.width // 2)
                py = int(cy - rgba.height // 2 + bob)
                if base_img.mode != "RGBA":
                    tmp = base_img.convert("RGBA")
                    tmp.alpha_composite(rgba, (px, py))
                    base_img.paste(tmp.convert("RGB"))
                else:
                    base_img.alpha_composite(rgba, (px, py))
                return True
        except Exception:
            return False

    # ------------------------------------------------------------------
    # KIDS AI MASCOT & WORD-MATCHED CARTOON GRAPHICS
    # ------------------------------------------------------------------
    def _detect_topic_visual(self, text: str) -> str:
        t = (text or "").lower()
        if any(k in t for k in ["planet", "moon", "sun", "star", "space", "mars", "saturn", "jupiter", "galaxy", "rocket", "earth", "astronaut", "chand", "suraj", "taara"]):
            return "space"
        if any(k in t for k in ["atom", "science", "brain", "water", "light", "energy", "magnet", "gravity", "oxygen", "vigyan", "experiment"]):
            return "science"
        if any(k in t for k in ["animal", "lion", "tiger", "cat", "dog", "bird", "fish", "ocean", "whale", "elephant", "janwar", "sher", "machli"]):
            return "animal"
        if any(k in t for k in ["tree", "plant", "flower", "forest", "leaf", "nature", "green", "ped", "paudha", "phool"]):
            return "nature"
        if any(k in t for k in ["number", "math", "count", "clock", "hour", "minute", "second", "plus", "multiply", "ginti", "kitne"]):
            return "math"
        if any(k in t for k in ["fruit", "apple", "mango", "banana", "food", "eat", "sweet", "vitamin", "phal", "seb", "aam"]):
            return "food"
        return "trophy"

    def _draw_topic_graphic(self, draw: ImageDraw.ImageDraw, cx: int, cy: int, visual_type: str, frame_tick: int = 0):
        """Draws a crisp, colorful cartoon graphic matching the question keywords."""
        bob = int(math.sin(frame_tick * 0.6) * 6)
        cy += bob
        # Soft glowing badge circle
        draw.ellipse([(cx - 72, cy - 72), (cx + 72, cy + 72)], fill=(255, 255, 255, 35) if False else (42, 52, 102), outline=(250, 204, 21), width=4)

        if visual_type == "space":
            # Cute ringed planet (Saturn)
            draw.ellipse([(cx - 34, cy - 34), (cx + 34, cy + 34)], fill=(251, 191, 36), outline=(245, 158, 11), width=3)
            draw.arc([(cx - 58, cy - 16), (cx + 58, cy + 16)], start=0, end=180, fill=(56, 189, 248), width=6)
            draw.ellipse([(cx + 38, cy - 48), (cx + 48, cy - 38)], fill=(255, 255, 255))
        elif visual_type == "science":
            # Atom rings + glowing core
            draw.ellipse([(cx - 46, cy - 18), (cx + 46, cy + 18)], outline=(56, 189, 248), width=4)
            draw.ellipse([(cx - 18, cy - 46), (cx + 18, cy + 46)], outline=(167, 139, 250), width=4)
            draw.ellipse([(cx - 14, cy - 14), (cx + 14, cy + 14)], fill=(244, 63, 94))
        elif visual_type == "animal":
            # Cute paw print
            draw.ellipse([(cx - 24, cy - 4), (cx + 24, cy + 34)], fill=(251, 146, 60))
            for ox, oy in [(-26, -16), (-9, -28), (9, -28), (26, -16)]:
                draw.ellipse([(cx + ox - 9, cy + oy - 9), (cx + ox + 9, cy + oy + 9)], fill=(251, 146, 60))
        elif visual_type == "nature":
            # Cute green leaf + sun dot
            draw.ellipse([(cx - 30, cy - 28), (cx + 30, cy + 32)], fill=(34, 197, 94), outline=(187, 247, 208), width=3)
            draw.line([(cx, cy + 32), (cx, cy - 18)], fill=(255, 255, 255), width=4)
            draw.ellipse([(cx + 22, cy - 46), (cx + 44, cy - 24)], fill=(250, 204, 21))
        elif visual_type == "math":
            f_sym = _load_font(42, bold=True)
            draw.text((cx - 18, cy - 18), "+", font=f_sym, fill=(56, 189, 248), anchor="mm")
            draw.text((cx + 20, cy - 18), "×", font=f_sym, fill=(244, 63, 94), anchor="mm")
            draw.text((cx - 18, cy + 20), "÷", font=f_sym, fill=(250, 204, 21), anchor="mm")
            draw.text((cx + 20, cy + 20), "=", font=f_sym, fill=(52, 211, 153), anchor="mm")
        elif visual_type == "food":
            # Cute red apple
            draw.ellipse([(cx - 32, cy - 20), (cx + 32, cy + 36)], fill=(239, 68, 68))
            draw.line([(cx, cy - 20), (cx + 6, cy - 40)], fill=(180, 83, 9), width=5)
            draw.ellipse([(cx + 4, cy - 38), (cx + 26, cy - 24)], fill=(34, 197, 94))
        else:
            # Golden Trophy / Star
            draw.polygon([
                (cx, cy - 42), (cx + 12, cy - 14), (cx + 42, cy - 14),
                (cx + 18, cy + 6), (cx + 28, cy + 36), (cx, cy + 18),
                (cx - 28, cy + 36), (cx - 18, cy + 6), (cx - 42, cy - 14),
                (cx - 12, cy - 14),
            ], fill=(250, 204, 21), outline=(255, 255, 255), width=2)

    def _draw_kids_mascot(
        self,
        draw: ImageDraw.ImageDraw,
        cx: int,
        cy: int,
        expression: str = "curious",  # "curious" | "thinking" | "happy" | "excited"
        mouth_open: bool = False,
        blink: bool = False,
        frame_tick: int = 0,
    ):
        """Draws a cute animated Kids AI Buddy mascot with dynamic facial expressions."""
        bob = int(math.sin(frame_tick * 0.7) * (8 if expression == "happy" else 4))
        cy += bob

        # Glowing antenna on top
        draw.line([(cx, cy - 86), (cx, cy - 118)], fill=(148, 163, 184), width=6)
        ant_color = (16, 185, 129) if expression == "happy" else ((250, 204, 21) if expression == "thinking" else (244, 63, 94))
        draw.ellipse([(cx - 13, cy - 132), (cx + 13, cy - 106)], fill=ant_color, outline=(255, 255, 255), width=3)

        # Cute side ears/headphones
        draw.rounded_rectangle([(cx - 102, cy - 30), (cx - 76, cy + 28)], radius=12, fill=(99, 102, 241))
        draw.rounded_rectangle([(cx + 76, cy - 30), (cx + 102, cy + 28)], radius=12, fill=(99, 102, 241))

        # Main rounded head
        head_fill = (56, 189, 248) if expression != "happy" else (52, 211, 153)
        draw.rounded_rectangle([(cx - 86, cy - 86), (cx + 86, cy + 78)], radius=46, fill=head_fill, outline=(255, 255, 255), width=5)

        # Screen face visor
        draw.rounded_rectangle([(cx - 68, cy - 60), (cx + 68, cy + 56)], radius=32, fill=(15, 23, 42))

        # Rosy cheeks
        cheek_color = (251, 113, 133) if expression == "happy" else (244, 114, 182)
        draw.ellipse([(cx - 56, cy + 4), (cx - 34, cy + 20)], fill=cheek_color)
        draw.ellipse([(cx + 34, cy + 4), (cx + 56, cy + 20)], fill=cheek_color)

        # Eyes by expression
        if expression == "happy":
            # Joyful curved ^ ^ eyes
            draw.arc([(cx - 46, cy - 36), (cx - 14, cy - 8)], start=190, end=350, fill=(52, 211, 153), width=6)
            draw.arc([(cx + 14, cy - 36), (cx + 46, cy - 8)], start=190, end=350, fill=(52, 211, 153), width=6)
            # Celebration sparkles around buddy
            for sx, sy, sc in [(-118, -75, (250, 204, 21)), (118, -75, (244, 63, 94)), (-112, 45, (56, 189, 248)), (112, 45, (250, 204, 21))]:
                off = (frame_tick % 2) * 5
                draw.ellipse([(cx + sx - 8, cy + sy - 8 - off), (cx + sx + 8, cy + sy + 8 - off)], fill=sc)
        elif blink:
            draw.line([(cx - 44, cy - 22), (cx - 16, cy - 22)], fill=(255, 255, 255), width=5)
            draw.line([(cx + 16, cy - 22), (cx + 44, cy - 22)], fill=(255, 255, 255), width=5)
        elif expression == "thinking":
            # Curious raised eyebrow + pupils looking up-right
            draw.line([(cx - 44, cy - 42), (cx - 18, cy - 48)], fill=(250, 204, 21), width=4)
            draw.line([(cx + 18, cy - 46), (cx + 44, cy - 38)], fill=(250, 204, 21), width=4)
            draw.ellipse([(cx - 44, cy - 36), (cx - 16, cy - 8)], fill=(255, 255, 255))
            draw.ellipse([(cx + 16, cy - 36), (cx + 44, cy - 8)], fill=(255, 255, 255))
            draw.ellipse([(cx - 32, cy - 32), (cx - 20, cy - 20)], fill=(15, 23, 42))
            draw.ellipse([(cx + 28, cy - 32), (cx + 40, cy - 20)], fill=(15, 23, 42))
            f_qmark = _load_font(44, bold=True)
            draw.text((cx + 115, cy - 88), "?", font=f_qmark, fill=(250, 204, 21), anchor="mm")
        else:
            # Curious / Excited sparkling eyes
            draw.ellipse([(cx - 45, cy - 38), (cx - 15, cy - 8)], fill=(255, 255, 255))
            draw.ellipse([(cx + 15, cy - 38), (cx + 45, cy - 8)], fill=(255, 255, 255))
            draw.ellipse([(cx - 36, cy - 29), (cx - 20, cy - 13)], fill=(15, 23, 42))
            draw.ellipse([(cx + 20, cy - 29), (cx + 36, cy - 13)], fill=(15, 23, 42))
            draw.ellipse([(cx - 34, cy - 28), (cx - 28, cy - 22)], fill=(255, 255, 255))
            draw.ellipse([(cx + 22, cy - 28), (cx + 28, cy - 22)], fill=(255, 255, 255))

        # Mouth by expression & talking state
        if expression == "happy":
            if mouth_open:
                draw.chord([(cx - 30, cy + 4), (cx + 30, cy + 44)], start=0, end=180, fill=(244, 63, 94), outline=(255, 255, 255), width=3)
            else:
                draw.arc([(cx - 30, cy + 6), (cx + 30, cy + 38)], start=10, end=170, fill=(255, 255, 255), width=6)
        elif expression == "thinking":
            draw.arc([(cx - 18, cy + 16), (cx + 18, cy + 34)], start=180, end=360, fill=(250, 204, 21), width=5)
        else:
            if mouth_open:
                draw.ellipse([(cx - 18, cy + 12), (cx + 18, cy + 38)], fill=(244, 63, 94), outline=(255, 255, 255), width=3)
            else:
                draw.arc([(cx - 22, cy + 10), (cx + 22, cy + 32)], start=15, end=165, fill=(255, 255, 255), width=5)

    # ------------------------------------------------------------------
    # MODE 1: QUIZ RENDERER
    # ------------------------------------------------------------------
    def _draw_quiz_card(
        self,
        q_idx: int,
        total_q: int,
        question: str,
        options: List[str],
        correct_index: int,
        phase: str,  # "question" | "countdown" | "reveal"
        countdown_ratio: float = 1.0,
        countdown_sec: int = 5,
        explanation: str = "",
        hook_text: str = "TEST YOUR BRAIN!",
        kids_mode: bool = True,
        frame_tick: int = 0,
        prop_keyword: str = "",
        character_role: str = "boy",
    ) -> Image.Image:
        img = Image.new("RGB", (WIDTH, HEIGHT), (15, 18, 40))
        draw = ImageDraw.Draw(img)
        palettes = [
            ((24, 30, 82), (88, 28, 135)),
            ((14, 48, 86), (20, 108, 118)),
            ((52, 20, 84), (132, 28, 86)),
            ((22, 38, 82), (68, 48, 138)),
        ]
        top_c, bot_c = palettes[q_idx % len(palettes)]
        for y in range(0, HEIGHT, 4):
            t = y / HEIGHT
            r = int(top_c[0] + (bot_c[0] - top_c[0]) * t)
            g = int(top_c[1] + (bot_c[1] - top_c[1]) * t)
            b = int(top_c[2] + (bot_c[2] - top_c[2]) * t)
            draw.rectangle([(0, y), (WIDTH, y + 4)], fill=(r, g, b))

        # Playful twinkling background stars in kids_mode
        if kids_mode:
            star_coords = [(120, 190), (960, 210), (90, 1460), (985, 1420), (540, 1850)]
            for si, (sx, sy) in enumerate(star_coords):
                rad = 6 + ((frame_tick + si) % 3) * 3
                draw.ellipse([(sx - rad, sy - rad), (sx + rad, sy + rad)], fill=(255, 255, 255))

        use_hindi = _has_devanagari(question + " ".join(options) + explanation)
        f_badge = _load_font(34, bold=True, hindi=use_hindi)
        f_hook = _load_font(32, bold=True, hindi=use_hindi)
        f_q = _load_font(48 if kids_mode else 52, bold=True, hindi=use_hindi)
        f_opt = _load_font(40, bold=True, hindi=use_hindi)
        f_timer = _load_font(44, bold=True, hindi=False)
        f_exp = _load_font(34, bold=False, hindi=use_hindi)

        # Top badge
        draw.rounded_rectangle([(80, 90), (355, 160)], radius=32, fill=(244, 63, 94))
        draw.text((217, 125), f"QUIZ {q_idx + 1} / {total_q}", font=f_badge, fill=(255, 255, 255), anchor="mm")

        draw.rounded_rectangle([(385, 90), (1000, 160)], radius=32, fill=(30, 41, 78))
        draw.text((692, 125), hook_text[:28], font=f_hook, fill=(250, 204, 21), anchor="mm")

        # Question Box (with space for word-matched graphic on right when kids_mode is on)
        q_box_bottom = 615 if kids_mode else 650
        draw.rounded_rectangle([(70, 205), (WIDTH - 70, q_box_bottom)], radius=36, fill=(255, 255, 255))
        if kids_mode:
            prop_path = self.vault.find_best_asset(
                f"{prop_keyword} {question} {explanation}",
                categories=["props", "gestures"],
            )
            draw.ellipse([(WIDTH - 255, 325), (WIDTH - 85, 495)], fill=(238, 242, 255), outline=(99, 102, 241), width=4)
            if not self._paste_3d_asset(img, prop_path, WIDTH - 170, 410, target_size=140, bob_tick=frame_tick):
                visual_type = self._detect_topic_visual(question + " " + explanation)
                self._draw_topic_graphic(draw, WIDTH - 170, 410, visual_type, frame_tick=frame_tick)
            wrapped_q = textwrap.wrap(question, width=21)[:5]
            q_y = 410 - (len(wrapped_q) * 58) // 2 + 22
            for line in wrapped_q:
                draw.text((455, q_y), line, font=f_q, fill=(15, 23, 42), anchor="mm")
                q_y += 60
        else:
            wrapped_q = textwrap.wrap(question, width=26)[:5]
            q_y = 428 - (len(wrapped_q) * 64) // 2 + 24
            for line in wrapped_q:
                draw.text((WIDTH // 2, q_y), line, font=f_q, fill=(15, 23, 42), anchor="mm")
                q_y += 66

        # Options A, B, C, D
        letters = ["A", "B", "C", "D"]
        opt_y = 665 if kids_mode else 710
        opt_step = 168 if kids_mode else 185
        opt_h = 142 if kids_mode else 155
        for idx, opt in enumerate(options[:4]):
            is_correct = idx == correct_index
            if phase == "reveal":
                if is_correct:
                    card_fill = (16, 185, 129)
                    border_fill = (167, 243, 208)
                    badge_fill = (6, 95, 70)
                    txt_fill = (255, 255, 255)
                else:
                    card_fill = (30, 35, 62)
                    border_fill = (55, 65, 95)
                    badge_fill = (45, 52, 84)
                    txt_fill = (148, 163, 184)
            else:
                card_fill = (26, 33, 66)
                border_fill = (99, 102, 241)
                badge_fill = (79, 70, 229)
                txt_fill = (255, 255, 255)

            draw.rounded_rectangle(
                [(75, opt_y), (WIDTH - 75, opt_y + opt_h)],
                radius=28,
                fill=card_fill,
                outline=border_fill,
                width=4,
            )
            draw.rounded_rectangle([(102, opt_y + 26), (190, opt_y + opt_h - 26)], radius=20, fill=badge_fill)
            draw.text((146, opt_y + opt_h // 2), letters[idx], font=f_opt, fill=(255, 255, 255), anchor="mm")

            label_txt = opt[:34] + ("  ✓" if (phase == "reveal" and is_correct) else "")
            draw.text((222, opt_y + opt_h // 2), label_txt, font=f_opt, fill=txt_fill, anchor="lm")
            opt_y += opt_step

        # Bottom Area: Countdown / Reveal + Kids AI Buddy Mascot!
        bar_y = 1410 if kids_mode else 1520
        if phase == "countdown":
            draw.text((WIDTH // 2 if not kids_mode else 380, bar_y - 42), f"⏱️ THINK FAST: {countdown_sec}s", font=f_timer, fill=(250, 204, 21), anchor="mm")
            bar_right = WIDTH - 90 if not kids_mode else 710
            draw.rounded_rectangle([(90, bar_y), (bar_right, bar_y + 52)], radius=26, fill=(30, 41, 78))
            fill_w = max(52, int((bar_right - 90) * max(0.0, min(1.0, countdown_ratio))))
            bar_color = (245, 158, 11) if countdown_ratio > 0.35 else (244, 63, 94)
            draw.rounded_rectangle([(90, bar_y), (90 + fill_w, bar_y + 52)], radius=26, fill=bar_color)
        elif phase == "reveal":
            box_right = WIDTH - 75 if not kids_mode else 720
            draw.rounded_rectangle([(75, bar_y - 25), (box_right, bar_y + 165)], radius=28, fill=(6, 78, 59), outline=(16, 185, 129), width=3)
            exp_lines = textwrap.wrap(explanation or f"Correct Answer: {letters[correct_index]}!", width=28 if kids_mode else 38)[:3]
            ey = bar_y + 70 - (len(exp_lines) * 42) // 2 + 14
            for el in exp_lines:
                draw.text(((75 + box_right) // 2, ey), el, font=f_exp, fill=(236, 253, 245), anchor="mm")
                ey += 44
        else:
            draw.text((380 if kids_mode else WIDTH // 2, bar_y + 35), "Listen carefully! 🎧", font=f_exp, fill=(226, 232, 240), anchor="mm")

        if kids_mode:
            expr = "happy" if phase == "reveal" else ("thinking" if phase == "countdown" else "curious")
            char_path = self.vault.find_best_asset(character_role or "boy child", categories=["characters"])
            expr_query = (
                "partying beaming star_struck" if expr == "happy"
                else ("thinking monocle" if expr == "thinking" else "astonished grinning")
            )
            expr_path = self.vault.find_best_asset(expr_query, categories=["expressions"])

            if char_path:
                # Glowing 3D Character Stage (bottom-right)
                ring_color = (16, 185, 129) if expr == "happy" else ((250, 204, 21) if expr == "thinking" else (99, 102, 241))
                draw.ellipse([(765, 1495), (1015, 1745)], fill=(30, 41, 78), outline=ring_color, width=6)
                self._paste_3d_asset(img, char_path, 890, 1620, target_size=210, bob_tick=frame_tick)
                if expr_path:
                    draw.ellipse([(710, 1475), (820, 1585)], fill=(15, 23, 42), outline=(255, 255, 255), width=3)
                    self._paste_3d_asset(img, expr_path, 765, 1530, target_size=90, bob_tick=frame_tick + 1)
            else:
                mouth_open = (phase in ("question", "reveal")) and (frame_tick % 2 == 0)
                blink = (frame_tick % 14 == 13)
                self._draw_kids_mascot(
                    draw,
                    cx=890,
                    cy=1620,
                    expression=expr,
                    mouth_open=mouth_open,
                    blink=blink,
                    frame_tick=frame_tick,
                )

        return img

    def _mix_bgm_into_video(self, video_path: str, mood: str, out_path: str, bgm_volume: float = 0.14) -> str:
        """Mixes a script-matched non-copyright BGM loop gently under the voiceover."""
        bgm_path = self.vault.find_bgm(mood)
        if not bgm_path or not os.path.exists(bgm_path):
            if video_path != out_path:
                shutil.copy2(video_path, out_path)
            return out_path
        self._run_ffmpeg([
            "-i", video_path,
            "-stream_loop", "-1", "-i", bgm_path,
            "-filter_complex",
            f"[0:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=1.0[vo];"
            f"[1:a]aformat=sample_rates=44100:channel_layouts=stereo,volume={bgm_volume}[bgm];"
            f"[vo][bgm]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]",
            "-map", "0:v", "-map", "[a]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
            "-movflags", "+faststart", "-shortest",
            out_path,
        ], "mix bgm")
        return out_path

    def render_quiz_short(
        self,
        script_data: Dict[str, Any],
        voice: str = "hi-IN-MadhurNeural",
        kids_mode: bool = True,
        progress_cb=None,
    ) -> Dict[str, Any]:
        job_tag = f"ai_gen_quiz_{int(time.time())}"
        work_dir = os.path.join(self.temp_dir, job_tag)
        os.makedirs(work_dir, exist_ok=True)

        questions = script_data.get("questions", [])
        if not questions:
            raise ValueError("Quiz script has no questions.")
        hook_text = script_data.get("hook_text", "ONLY 1% CAN PASS!")
        segments: List[str] = []
        thumb_saved = False
        final_out = os.path.join(self.output_dir, f"{job_tag}.mp4")
        thumb_out = os.path.join(self.output_dir, f"{job_tag}_thumb.jpg")

        total_q = len(questions)
        anim_fps = 6
        for idx, q in enumerate(questions):
            if progress_cb:
                progress_cb(f"Rendering Kids Quiz Question {idx + 1}/{total_q}...", int(15 + (idx / total_q) * 70))

            q_text = q.get("question", "")
            opts = q.get("options", ["A", "B", "C", "D"])
            correct_idx = int(q.get("correct_index", 0))
            explanation = q.get("explanation", "")
            prop_kw = q.get("prop_keyword", "")
            char_role = q.get("character_role", "boy")
            letters = ["A", "B", "C", "D"]

            # 1. Question Card + Talking Mascot Animation + Voiceover
            q_mp3_path = os.path.join(work_dir, f"q_{idx}_ask.mp3")
            q_seg_path = os.path.join(work_dir, f"q_{idx}_ask.mp4")
            spoken_ask = f"{q_text}. Option A: {opts[0]}. Option B: {opts[1]}. Option C: {opts[2]}. Option D: {opts[3]}."
            ask_dur, _ = self._run_tts(spoken_ask, voice, q_mp3_path)

            if kids_mode:
                ask_frames_dir = os.path.join(work_dir, f"ask_{idx}")
                os.makedirs(ask_frames_dir, exist_ok=True)
                n_frames = max(6, int(math.ceil(ask_dur * anim_fps)))
                for f_i in range(n_frames):
                    ask_img = self._draw_quiz_card(
                        idx, total_q, q_text, opts, correct_idx, "question",
                        hook_text=hook_text, kids_mode=True, frame_tick=f_i,
                        prop_keyword=prop_kw, character_role=char_role
                    )
                    if not thumb_saved and f_i == 0:
                        ask_img.save(thumb_out, quality=92)
                        thumb_saved = True
                    ask_img.save(os.path.join(ask_frames_dir, f"frame_{f_i:03d}.png"))
                self._run_ffmpeg([
                    "-framerate", str(anim_fps),
                    "-i", os.path.join(ask_frames_dir, "frame_%03d.png"),
                    "-i", q_mp3_path,
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(FPS),
                    "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2", "-shortest",
                    q_seg_path,
                ], f"quiz ask anim {idx}")
            else:
                q_img_path = os.path.join(work_dir, f"q_{idx}_ask.png")
                ask_img = self._draw_quiz_card(idx, total_q, q_text, opts, correct_idx, "question", hook_text=hook_text, kids_mode=False, prop_keyword=prop_kw, character_role=char_role)
                ask_img.save(q_img_path)
                if not thumb_saved:
                    ask_img.save(thumb_out, quality=92)
                    thumb_saved = True
                self._run_ffmpeg([
                    "-loop", "1", "-t", f"{ask_dur:.2f}", "-i", q_img_path,
                    "-i", q_mp3_path,
                    "-c:v", "libx264", "-tune", "stillimage", "-pix_fmt", "yuv420p",
                    "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2", "-shortest",
                    q_seg_path,
                ], f"quiz ask {idx}")
            segments.append(q_seg_path)

            # 2. 5-Second Animated Countdown Bar (10 fps -> 50 frames)
            cd_frames_dir = os.path.join(work_dir, f"cd_{idx}")
            os.makedirs(cd_frames_dir, exist_ok=True)
            cd_fps = 10
            cd_total_frames = 5 * cd_fps
            for f_i in range(cd_total_frames):
                ratio = 1.0 - (f_i / cd_total_frames)
                sec_left = max(1, 5 - (f_i // cd_fps))
                cd_img = self._draw_quiz_card(
                    idx, total_q, q_text, opts, correct_idx, "countdown",
                    countdown_ratio=ratio, countdown_sec=sec_left,
                    hook_text=hook_text, kids_mode=kids_mode, frame_tick=f_i,
                    prop_keyword=prop_kw, character_role=char_role
                )
                cd_img.save(os.path.join(cd_frames_dir, f"frame_{f_i:03d}.png"))

            cd_seg_path = os.path.join(work_dir, f"q_{idx}_cd.mp4")
            self._run_ffmpeg([
                "-framerate", str(cd_fps),
                "-i", os.path.join(cd_frames_dir, "frame_%03d.png"),
                "-f", "lavfi", "-t", "5", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(FPS),
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2", "-shortest",
                cd_seg_path,
            ], f"quiz countdown {idx}")
            segments.append(cd_seg_path)

            # 3. Answer Reveal Card (Green Highlight + Happy Celebrating Mascot + Celebrate SFX) + Voiceover
            rev_mp3_path = os.path.join(work_dir, f"q_{idx}_rev.mp3")
            rev_seg_path = os.path.join(work_dir, f"q_{idx}_rev.mp4")
            correct_opt_text = opts[correct_idx] if 0 <= correct_idx < len(opts) else opts[0]
            spoken_rev = f"Correct answer is {letters[correct_idx]}: {correct_opt_text}. {explanation}"
            rev_dur, _ = self._run_tts(spoken_rev, voice, rev_mp3_path)

            cel_wav = os.path.join(self.vault.sfx_dir, "celebrate.wav")
            if kids_mode:
                rev_frames_dir = os.path.join(work_dir, f"rev_{idx}")
                os.makedirs(rev_frames_dir, exist_ok=True)
                n_rev = max(6, int(math.ceil((rev_dur + 0.4) * anim_fps)))
                for f_i in range(n_rev):
                    rev_img = self._draw_quiz_card(
                        idx, total_q, q_text, opts, correct_idx, "reveal",
                        explanation=explanation, hook_text=hook_text, kids_mode=True, frame_tick=f_i,
                        prop_keyword=prop_kw, character_role=char_role
                    )
                    rev_img.save(os.path.join(rev_frames_dir, f"frame_{f_i:03d}.png"))
                if os.path.exists(cel_wav):
                    self._run_ffmpeg([
                        "-framerate", str(anim_fps),
                        "-i", os.path.join(rev_frames_dir, "frame_%03d.png"),
                        "-i", rev_mp3_path,
                        "-i", cel_wav,
                        "-filter_complex",
                        "[1:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=1.0[vo];"
                        "[2:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=0.35[sfx];"
                        "[vo][sfx]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]",
                        "-map", "0:v", "-map", "[a]",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(FPS),
                        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2", "-shortest",
                        rev_seg_path,
                    ], f"quiz reveal anim {idx}")
                else:
                    self._run_ffmpeg([
                        "-framerate", str(anim_fps),
                        "-i", os.path.join(rev_frames_dir, "frame_%03d.png"),
                        "-i", rev_mp3_path,
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(FPS),
                        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2", "-shortest",
                        rev_seg_path,
                    ], f"quiz reveal anim {idx}")
            else:
                rev_img_path = os.path.join(work_dir, f"q_{idx}_rev.png")
                rev_img = self._draw_quiz_card(
                    idx, total_q, q_text, opts, correct_idx, "reveal",
                    explanation=explanation, hook_text=hook_text, kids_mode=False
                )
                rev_img.save(rev_img_path)
                self._run_ffmpeg([
                    "-loop", "1", "-t", f"{rev_dur + 0.4:.2f}", "-i", rev_img_path,
                    "-i", rev_mp3_path,
                    "-c:v", "libx264", "-tune", "stillimage", "-pix_fmt", "yuv420p",
                    "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2", "-shortest",
                    rev_seg_path,
                ], f"quiz reveal {idx}")
            segments.append(rev_seg_path)

        if progress_cb:
            progress_cb("Merging final 9:16 Quiz Short...", 90)

        concat_txt = os.path.join(work_dir, "concat.txt")
        with open(concat_txt, "w", encoding="utf-8") as cf:
            for seg in segments:
                safe = seg.replace("\\", "/")
                cf.write(f"file '{safe}'\n")

        quiz_nobgm = os.path.join(work_dir, f"{job_tag}_nobgm.mp4")
        self._run_ffmpeg([
            "-f", "concat", "-safe", "0", "-i", concat_txt,
            "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
            quiz_nobgm,
        ], "quiz final concat")

        bgm_mood = script_data.get("bgm_mood") or ("kids" if kids_mode else "happy")
        self._mix_bgm_into_video(quiz_nobgm, bgm_mood, final_out, bgm_volume=0.14)

        total_dur = self._get_media_duration(final_out)
        self._save_gallery_meta(job_tag, script_data, total_dur)
        shutil.rmtree(work_dir, ignore_errors=True)
        return {
            "filename": f"{job_tag}.mp4",
            "video_url": f"/media/shorts/{job_tag}.mp4",
            "thumbnail_url": f"/media/shorts/{job_tag}_thumb.jpg",
            "duration": round(total_dur, 1),
            "title": script_data.get("title", "AI Quiz Short #Shorts"),
            "description": script_data.get("description", ""),
            "tags": script_data.get("tags", ["Quiz", "Shorts"]),
        }

    # ------------------------------------------------------------------
    # MODE 2: STORY / FACTS RENDERER
    # ------------------------------------------------------------------
    def _fetch_pexels_portrait_video(self, query: str, dest_path: str) -> bool:
        pexels_key = os.getenv("PEXELS_API_KEY", "").strip()
        if not pexels_key:
            return False
        try:
            resp = requests.get(
                "https://api.pexels.com/videos/search",
                headers={"Authorization": pexels_key},
                params={"query": query, "orientation": "portrait", "per_page": 5},
                timeout=15,
            )
            if resp.status_code != 200:
                logger.warning(f"Pexels API {resp.status_code}: {resp.text[:160]}")
                return False
            videos = resp.json().get("videos", [])
            if not videos:
                return False
            # Pick best portrait HD video file
            for v in videos:
                vfiles = v.get("video_files", [])
                portrait_files = [
                    vf for vf in vfiles
                    if vf.get("file_type") == "video/mp4" and (vf.get("height", 0) >= vf.get("width", 1))
                ]
                portrait_files.sort(key=lambda x: abs((x.get("height") or 1920) - 1920))
                chosen = portrait_files[0] if portrait_files else (vfiles[0] if vfiles else None)
                if chosen and chosen.get("link"):
                    dl = requests.get(chosen["link"], stream=True, timeout=30)
                    if dl.status_code == 200:
                        with open(dest_path, "wb") as f:
                            for chunk in dl.iter_content(chunk_size=65536):
                                if chunk:
                                    f.write(chunk)
                        return True
        except Exception as e:
            logger.warning(f"Pexels download notice for '{query}': {e}")
        return False

    def _create_fallback_scene_bg(self, scene_idx: int, highlight_word: str, out_png: str):
        img = Image.new("RGB", (WIDTH, HEIGHT), (12, 16, 32))
        draw = ImageDraw.Draw(img)
        palettes = [
            ((15, 23, 42), (49, 46, 129)),
            ((24, 24, 27), (88, 28, 135)),
            ((17, 24, 39), (15, 118, 110)),
            ((30, 27, 75), (136, 19, 55)),
        ]
        top_c, bot_c = palettes[scene_idx % len(palettes)]
        for y in range(0, HEIGHT, 4):
            t = y / HEIGHT
            r = int(top_c[0] + (bot_c[0] - top_c[0]) * t)
            g = int(top_c[1] + (bot_c[1] - top_c[1]) * t)
            b = int(top_c[2] + (bot_c[2] - top_c[2]) * t)
            draw.rectangle([(0, y), (WIDTH, y + 4)], fill=(r, g, b))
        if highlight_word:
            f_badge = _load_font(44, bold=True, hindi=_has_devanagari(highlight_word))
            draw.rounded_rectangle([(240, 220), (WIDTH - 240, 310)], radius=32, fill=(244, 63, 94))
            draw.text((WIDTH // 2, 265), highlight_word[:22], font=f_badge, fill=(255, 255, 255), anchor="mm")
        img.save(out_png)

    def _build_ass_subtitles(self, word_events: List[Dict[str, Any]], ass_path: str, hindi: bool = False):
        font_name = "Nirmala UI" if hindi else "Arial"
        header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {WIDTH}
PlayResY: {HEIGHT}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font_name},68,&H0000FFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,2,2,60,60,360,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
        lines = [header]
        # Group words into punchy 3-word chunks
        chunk_size = 3
        for i in range(0, len(word_events), chunk_size):
            chunk = word_events[i:i + chunk_size]
            if not chunk:
                continue
            start_t = chunk[0]["start"]
            end_t = chunk[-1]["end"]
            if i + chunk_size < len(word_events):
                end_t = max(end_t, min(end_t + 0.15, word_events[i + chunk_size]["start"]))
            txt = " ".join(w["text"].strip() for w in chunk if w.get("text")).upper()
            txt = txt.replace("{", "").replace("}", "")
            if txt:
                lines.append(
                    f"Dialogue: 0,{_format_ass_time(start_t)},{_format_ass_time(end_t)},Default,,0,0,0,,{txt}"
                )
        with open(ass_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))

    def _create_story_kids_overlay(
        self,
        scene_idx: int,
        total_scenes: int,
        narration: str,
        highlight_word: str,
        out_png: str,
        prop_keyword: str = "",
        character_mood: str = "curious",
    ):
        """Creates a transparent 1080x1920 overlay with 3D Asset Vault Prop + 3D Character + Kids Buddy."""
        overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)

        # Center-top glowing glass showcase for the 3D Prop (changes every 4-5s beat!)
        draw.ellipse([(WIDTH // 2 - 175, 195), (WIDTH // 2 + 175, 545)], fill=(15, 23, 42, 165), outline=(250, 204, 21, 220), width=5)
        prop_path = self.vault.find_best_asset(
            f"{prop_keyword} {narration} {highlight_word}",
            categories=["props", "gestures"],
        )
        if not self._paste_3d_asset(overlay, prop_path, WIDTH // 2, 370, target_size=260, bob_tick=scene_idx):
            visual_type = self._detect_topic_visual(narration + " " + highlight_word)
            self._draw_topic_graphic(draw, WIDTH // 2, 370, visual_type, frame_tick=scene_idx)

        if highlight_word:
            f_badge = _load_font(42, bold=True, hindi=_has_devanagari(highlight_word))
            draw.rounded_rectangle([(200, 575), (WIDTH - 200, 660)], radius=34, fill=(244, 63, 94, 240), outline=(255, 255, 255, 230), width=3)
            draw.text((WIDTH // 2, 617), highlight_word[:22], font=f_badge, fill=(255, 255, 255, 255), anchor="mm")

        expr = "happy" if scene_idx == total_scenes - 1 else (character_mood or "curious")
        roles = ["boy", "girl", "astronaut", "artist"]
        char_path = self.vault.find_best_asset(roles[scene_idx % len(roles)], categories=["characters"])
        if char_path:
            draw.ellipse([(765, 1495), (1015, 1745)], fill=(15, 23, 42, 200), outline=(56, 189, 248, 230), width=5)
            self._paste_3d_asset(overlay, char_path, 890, 1620, target_size=210, bob_tick=scene_idx)
        else:
            self._draw_kids_mascot(draw, cx=890, cy=1620, expression=expr, mouth_open=(scene_idx % 2 == 0), frame_tick=scene_idx)

        # Also show matching 3D Expression badge on bottom-left
        expr_path = self.vault.get_character_by_role("boy", expression=expr)
        if expr_path:
            draw.ellipse([(85, 1535), (275, 1725)], fill=(15, 23, 42, 190), outline=(250, 204, 21, 220), width=4)
            self._paste_3d_asset(overlay, expr_path, 180, 1630, target_size=155, bob_tick=scene_idx + 1)

        overlay.save(out_png)

    def render_story_short(
        self,
        script_data: Dict[str, Any],
        voice: str = "hi-IN-MadhurNeural",
        kids_mode: bool = True,
        progress_cb=None,
    ) -> Dict[str, Any]:
        job_tag = f"ai_gen_story_{int(time.time())}"
        work_dir = os.path.join(self.temp_dir, job_tag)
        os.makedirs(work_dir, exist_ok=True)

        scenes = script_data.get("scenes", [])
        if not scenes:
            raise ValueError("Story script has no scenes.")

        scene_clips: List[str] = []
        all_word_events: List[Dict[str, Any]] = []
        running_offset = 0.0
        total_scenes = len(scenes)
        full_narration = ""

        for idx, sc in enumerate(scenes):
            if progress_cb:
                progress_cb(f"Fetching media & voiceover for scene {idx + 1}/{total_scenes}...", int(15 + (idx / total_scenes) * 65))

            narration = sc.get("narration", "").strip()
            full_narration += " " + narration
            query = sc.get("pexels_query", "cinematic abstract")
            highlight = sc.get("highlight_word", "")

            sc_mp3 = os.path.join(work_dir, f"sc_{idx}.mp3")
            dur, boundaries = self._run_tts(narration, voice, sc_mp3)

            if boundaries:
                for b in boundaries:
                    all_word_events.append({
                        "text": b["text"],
                        "start": running_offset + b["start"],
                        "end": running_offset + b["end"],
                    })
            else:
                # Fallback uniform timing if TTS didn't emit WordBoundary
                words = narration.split()
                if words:
                    step = dur / len(words)
                    for wi, w in enumerate(words):
                        all_word_events.append({
                            "text": w,
                            "start": running_offset + wi * step,
                            "end": running_offset + (wi + 1) * step,
                        })
            running_offset += dur

            raw_vid = os.path.join(work_dir, f"sc_{idx}_raw.mp4")
            sc_vid = os.path.join(work_dir, f"sc_{idx}.mp4")
            got_pexels = self._fetch_pexels_portrait_video(query, raw_vid)

            # Fallback to local deep-color animated 9:16 motion backgrounds if Pexels isn't available!
            if not (got_pexels and os.path.exists(raw_vid) and os.path.getsize(raw_vid) > 10000):
                bg_theme = sc.get("bg_theme", "")
                idx_data = self.vault.load_index()
                bgs = idx_data.get("backgrounds", [])
                chosen_bg = next((b["path"] for b in bgs if bg_theme and bg_theme in b["name"]), None)
                if not chosen_bg and bgs:
                    chosen_bg = bgs[idx % len(bgs)]["path"]
                if chosen_bg and os.path.exists(chosen_bg):
                    raw_vid = chosen_bg
                    got_pexels = True

            overlay_png = os.path.join(work_dir, f"sc_{idx}_overlay.png")
            if kids_mode:
                self._create_story_kids_overlay(
                    idx, total_scenes, narration, highlight, overlay_png,
                    prop_keyword=sc.get("prop_keyword", ""),
                    character_mood=sc.get("character_mood", "curious"),
                )

            pop_wav = os.path.join(self.vault.sfx_dir, "pop.wav")
            if got_pexels and os.path.exists(raw_vid) and os.path.getsize(raw_vid) > 10000:
                if kids_mode and os.path.exists(pop_wav):
                    self._run_ffmpeg([
                        "-stream_loop", "-1", "-t", f"{dur:.2f}", "-i", raw_vid,
                        "-i", overlay_png,
                        "-i", sc_mp3,
                        "-i", pop_wav,
                        "-filter_complex",
                        f"[0:v]scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,crop={WIDTH}:{HEIGHT},eq=brightness=-0.04:contrast=1.1[bg];"
                        f"[bg][1:v]overlay=0:0[v];"
                        f"[2:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=1.0[vo];"
                        f"[3:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=0.30[sfx];"
                        f"[vo][sfx]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]",
                        "-map", "[v]", "-map", "[a]",
                        "-c:v", "libx264", "-preset", "fast", "-pix_fmt", "yuv420p",
                        "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2", "-shortest",
                        sc_vid,
                    ], f"story motion kids scene {idx}")
                elif kids_mode:
                    self._run_ffmpeg([
                        "-stream_loop", "-1", "-t", f"{dur:.2f}", "-i", raw_vid,
                        "-i", overlay_png,
                        "-i", sc_mp3,
                        "-filter_complex", f"[0:v]scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,crop={WIDTH}:{HEIGHT},eq=brightness=-0.04:contrast=1.1[bg];[bg][1:v]overlay=0:0[v]",
                        "-map", "[v]", "-map", "2:a",
                        "-c:v", "libx264", "-preset", "fast", "-pix_fmt", "yuv420p",
                        "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2", "-shortest",
                        sc_vid,
                    ], f"story motion kids scene {idx}")
                else:
                    self._run_ffmpeg([
                        "-stream_loop", "-1", "-t", f"{dur:.2f}", "-i", raw_vid,
                        "-i", sc_mp3,
                        "-vf", f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,crop={WIDTH}:{HEIGHT},eq=brightness=-0.06:contrast=1.08",
                        "-c:v", "libx264", "-preset", "fast", "-pix_fmt", "yuv420p",
                        "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2", "-shortest",
                        sc_vid,
                    ], f"story motion scene {idx}")
            else:
                bg_png = os.path.join(work_dir, f"sc_{idx}_bg.png")
                self._create_fallback_scene_bg(idx, "" if kids_mode else highlight, bg_png)
                if kids_mode:
                    self._run_ffmpeg([
                        "-loop", "1", "-t", f"{dur:.2f}", "-i", bg_png,
                        "-i", overlay_png,
                        "-i", sc_mp3,
                        "-filter_complex", "[0:v][1:v]overlay=0:0[v]",
                        "-map", "[v]", "-map", "2:a",
                        "-c:v", "libx264", "-tune", "stillimage", "-pix_fmt", "yuv420p",
                        "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2", "-shortest",
                        sc_vid,
                    ], f"story fallback kids scene {idx}")
                else:
                    self._run_ffmpeg([
                        "-loop", "1", "-t", f"{dur:.2f}", "-i", bg_png,
                        "-i", sc_mp3,
                        "-c:v", "libx264", "-tune", "stillimage", "-pix_fmt", "yuv420p",
                        "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2", "-shortest",
                        sc_vid,
                    ], f"story fallback scene {idx}")

            scene_clips.append(sc_vid)

        if progress_cb:
            progress_cb("Burning bold centered subtitles & exporting 1080x1920 MP4...", 86)

        concat_txt = os.path.join(work_dir, "concat.txt")
        with open(concat_txt, "w", encoding="utf-8") as cf:
            for sc_v in scene_clips:
                safe = sc_v.replace("\\", "/")
                cf.write(f"file '{safe}'\n")

        merged_raw = os.path.join(work_dir, "merged_raw.mp4")
        self._run_ffmpeg([
            "-f", "concat", "-safe", "0", "-i", concat_txt,
            "-c:v", "libx264", "-preset", "fast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k",
            merged_raw,
        ], "story concat")

        ass_path = os.path.join(work_dir, "subs.ass")
        self._build_ass_subtitles(all_word_events, ass_path, hindi=_has_devanagari(full_narration))

        final_out = os.path.join(self.output_dir, f"{job_tag}.mp4")
        thumb_out = os.path.join(self.output_dir, f"{job_tag}_thumb.jpg")

        # Escape Windows drive colon for FFmpeg subtitles filter
        ass_escaped = ass_path.replace("\\", "/").replace(":", "\\:")
        story_nobgm = os.path.join(work_dir, f"{job_tag}_nobgm.mp4")
        self._run_ffmpeg([
            "-i", merged_raw,
            "-vf", f"subtitles='{ass_escaped}'",
            "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "copy", "-movflags", "+faststart",
            story_nobgm,
        ], "story burn subtitles")

        bgm_mood = script_data.get("bgm_mood") or ("kids" if kids_mode else "viral")
        self._mix_bgm_into_video(story_nobgm, bgm_mood, final_out, bgm_volume=0.14)

        # Extract thumbnail frame at 1.0s
        try:
            self._run_ffmpeg([
                "-ss", "1.0", "-i", final_out, "-vframes", "1", "-q:v", "2", thumb_out
            ], "story thumbnail")
        except Exception:
            pass

        total_dur = self._get_media_duration(final_out)
        self._save_gallery_meta(job_tag, script_data, total_dur)
        shutil.rmtree(work_dir, ignore_errors=True)
        return {
            "filename": f"{job_tag}.mp4",
            "video_url": f"/media/shorts/{job_tag}.mp4",
            "thumbnail_url": f"/media/shorts/{job_tag}_thumb.jpg" if os.path.exists(thumb_out) else None,
            "duration": round(total_dur, 1),
            "title": script_data.get("title", "AI Facts Short #Shorts"),
            "description": script_data.get("description", ""),
            "tags": script_data.get("tags", ["Facts", "Shorts"]),
        }

    def _save_gallery_meta(self, job_tag: str, script_data: Dict[str, Any], duration: float):
        meta_file = os.path.join(self.temp_dir, f"{job_tag}_metadata.json")
        payload = [{
            "clip_id": job_tag,
            "title": script_data.get("title", "AI Generated Short #Shorts"),
            "description": script_data.get("description", ""),
            "tags": script_data.get("tags", ["Shorts"]),
            "viral_score": 95,
            "duration": round(duration, 1),
            "hook_reason": f"100% Original AI {script_data.get('mode', 'studio').title()} Short",
        }]
        with open(meta_file, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
