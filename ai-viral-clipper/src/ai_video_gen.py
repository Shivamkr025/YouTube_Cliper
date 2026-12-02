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
            "gemini-2.5-flash",
        ]
        last_err = None
        for idx, key in enumerate(keys):
            client = genai.Client(api_key=key)
            for model_name in candidate_models:
                try:
                    resp = client.models.generate_content(
                        model=model_name,
                        contents=prompt,
                    )
                    if resp.text:
                        return resp.text
                except Exception as e:
                    last_err = e
                    logger.warning(f"Gemini key #{idx + 1} model '{model_name}' failed: {e}")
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
- Include `correct_index` (0, 1, 2, or 3) and a punchy 1-line `explanation` (under 80 characters).
- Also generate SEO-optimized YouTube `title` (with #Shorts), `description`, and `tags` (list of 8-12 strings).

Return ONLY valid JSON:
{{
  "mode": "quiz",
  "title": "...",
  "description": "...",
  "tags": ["Quiz", "GK", "Shorts"],
  "hook_text": "Short 4-6 word hook",
  "questions": [
    {{
      "question": "...",
      "options": ["...", "...", "...", "..."],
      "correct_index": 0,
      "explanation": "..."
    }}
  ]
}}
"""
        else:
            prompt = f"""
Create a 45-second viral YouTube Shorts Story/Facts script on the topic: "{topic}"
Language: {lang_instruction}

Rules:
- Break the 45-second script into 5 to 7 fast-paced scenes.
- Scene 1 MUST be a scroll-stopping 3-second hook.
- Total spoken words across all scenes should be around 95-115 words (~40-48 seconds).
- For each scene, provide:
  - `narration`: spoken voiceover line for that scene
  - `pexels_query`: 2-4 simple ENGLISH keywords for Pexels portrait stock video search (always English even if narration is Hindi/Hinglish!)
  - `highlight_word`: 1-2 word badge shown at top of screen
- Also generate SEO-optimized YouTube `title` (with #Shorts), `description`, and `tags` (list of 8-12 strings).

Return ONLY valid JSON:
{{
  "mode": "story",
  "title": "...",
  "description": "...",
  "tags": ["Facts", "Story", "Shorts"],
  "scenes": [
    {{
      "narration": "...",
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

    async def _tts_with_boundaries(
        self, text: str, voice: str, out_mp3: str
    ) -> Tuple[float, List[Dict[str, Any]]]:
        """Generates Edge-TTS MP3 and captures WordBoundary timestamps (in seconds)."""
        communicate = edge_tts.Communicate(text, voice)
        boundaries: List[Dict[str, Any]] = []
        with open(out_mp3, "wb") as f:
            async for chunk in communicate.stream():
                ctype = chunk.get("type")
                if ctype == "audio":
                    f.write(chunk["data"])
                elif ctype == "WordBoundary":
                    start_s = chunk.get("offset", 0) / 10_000_000.0
                    dur_s = chunk.get("duration", 0) / 10_000_000.0
                    boundaries.append({
                        "text": chunk.get("text", ""),
                        "start": start_s,
                        "end": start_s + max(dur_s, 0.15),
                    })
        dur = self._get_media_duration(out_mp3)
        return dur, boundaries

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
    ) -> Image.Image:
        # Vibrant gradient background (deep indigo -> electric purple -> dark navy)
        img = Image.new("RGB", (WIDTH, HEIGHT), (15, 18, 40))
        draw = ImageDraw.Draw(img)
        palettes = [
            ((18, 22, 58), (62, 24, 96)),
            ((14, 34, 62), (24, 72, 92)),
            ((36, 16, 56), (86, 22, 68)),
            ((16, 28, 52), (44, 38, 104)),
        ]
        top_c, bot_c = palettes[q_idx % len(palettes)]
        for y in range(0, HEIGHT, 4):
            t = y / HEIGHT
            r = int(top_c[0] + (bot_c[0] - top_c[0]) * t)
            g = int(top_c[1] + (bot_c[1] - top_c[1]) * t)
            b = int(top_c[2] + (bot_c[2] - top_c[2]) * t)
            draw.rectangle([(0, y), (WIDTH, y + 4)], fill=(r, g, b))

        use_hindi = _has_devanagari(question + " ".join(options) + explanation)
        f_badge = _load_font(34, bold=True, hindi=use_hindi)
        f_hook = _load_font(32, bold=True, hindi=use_hindi)
        f_q = _load_font(52, bold=True, hindi=use_hindi)
        f_opt = _load_font(40, bold=True, hindi=use_hindi)
        f_timer = _load_font(44, bold=True, hindi=False)
        f_exp = _load_font(34, bold=False, hindi=use_hindi)

        # Top badge
        draw.rounded_rectangle([(80, 95), (360, 165)], radius=32, fill=(244, 63, 94))
        draw.text((220, 130), f"QUIZ {q_idx + 1} / {total_q}", font=f_badge, fill=(255, 255, 255), anchor="mm")

        draw.rounded_rectangle([(390, 95), (1000, 165)], radius=32, fill=(30, 41, 78))
        draw.text((695, 130), hook_text[:28], font=f_hook, fill=(250, 204, 21), anchor="mm")

        # Question Box
        draw.rounded_rectangle([(70, 215), (WIDTH - 70, 650)], radius=36, fill=(255, 255, 255))
        wrapped_q = textwrap.wrap(question, width=26)[:5]
        q_y = 432 - (len(wrapped_q) * 64) // 2 + 24
        for line in wrapped_q:
            draw.text((WIDTH // 2, q_y), line, font=f_q, fill=(15, 23, 42), anchor="mm")
            q_y += 66

        # Options A, B, C, D
        letters = ["A", "B", "C", "D"]
        opt_y = 710
        for idx, opt in enumerate(options[:4]):
            is_correct = idx == correct_index
            if phase == "reveal":
                if is_correct:
                    card_fill = (16, 185, 129)  # Emerald Green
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
                [(75, opt_y), (WIDTH - 75, opt_y + 155)],
                radius=28,
                fill=card_fill,
                outline=border_fill,
                width=4,
            )
            draw.rounded_rectangle([(102, opt_y + 32), (192, opt_y + 122)], radius=20, fill=badge_fill)
            draw.text((147, opt_y + 77), letters[idx], font=f_opt, fill=(255, 255, 255), anchor="mm")

            label_txt = opt[:34] + ("  ✓" if (phase == "reveal" and is_correct) else "")
            draw.text((225, opt_y + 77), label_txt, font=f_opt, fill=txt_fill, anchor="lm")
            opt_y += 185

        # Bottom Area: Countdown Bar OR Explanation Reveal
        bar_y = 1520
        if phase == "countdown":
            draw.text((WIDTH // 2, bar_y - 45), f"⏱️ THINK FAST: {countdown_sec}s", font=f_timer, fill=(250, 204, 21), anchor="mm")
            draw.rounded_rectangle([(90, bar_y), (WIDTH - 90, bar_y + 52)], radius=26, fill=(30, 41, 78))
            fill_w = max(52, int((WIDTH - 180) * max(0.0, min(1.0, countdown_ratio))))
            bar_color = (245, 158, 11) if countdown_ratio > 0.35 else (244, 63, 94)
            draw.rounded_rectangle([(90, bar_y), (90 + fill_w, bar_y + 52)], radius=26, fill=bar_color)
        elif phase == "reveal":
            draw.rounded_rectangle([(75, bar_y - 25), (WIDTH - 75, bar_y + 150)], radius=28, fill=(6, 78, 59), outline=(16, 185, 129), width=3)
            exp_lines = textwrap.wrap(explanation or f"Correct Answer: {letters[correct_index]}!", width=38)[:3]
            ey = bar_y + 62 - (len(exp_lines) * 42) // 2 + 16
            for el in exp_lines:
                draw.text((WIDTH // 2, ey), el, font=f_exp, fill=(236, 253, 245), anchor="mm")
                ey += 44
        else:
            draw.text((WIDTH // 2, bar_y + 25), "Comment your answer below! 👇", font=f_exp, fill=(203, 213, 225), anchor="mm")

        return img

    def render_quiz_short(
        self,
        script_data: Dict[str, Any],
        voice: str = "hi-IN-MadhurNeural",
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
        for idx, q in enumerate(questions):
            if progress_cb:
                progress_cb(f"Rendering Quiz Question {idx + 1}/{total_q}...", int(15 + (idx / total_q) * 70))

            q_text = q.get("question", "")
            opts = q.get("options", ["A", "B", "C", "D"])
            correct_idx = int(q.get("correct_index", 0))
            explanation = q.get("explanation", "")
            letters = ["A", "B", "C", "D"]

            # 1. Question Card + Voiceover
            q_img_path = os.path.join(work_dir, f"q_{idx}_ask.png")
            q_mp3_path = os.path.join(work_dir, f"q_{idx}_ask.mp3")
            q_seg_path = os.path.join(work_dir, f"q_{idx}_ask.mp4")

            ask_img = self._draw_quiz_card(idx, total_q, q_text, opts, correct_idx, "question", hook_text=hook_text)
            ask_img.save(q_img_path)
            if not thumb_saved:
                ask_img.save(thumb_out, quality=92)
                thumb_saved = True

            spoken_ask = f"{q_text}. Option A: {opts[0]}. Option B: {opts[1]}. Option C: {opts[2]}. Option D: {opts[3]}."
            ask_dur, _ = self._run_tts(spoken_ask, voice, q_mp3_path)
            self._run_ffmpeg([
                "-loop", "1", "-t", f"{ask_dur:.2f}", "-i", q_img_path,
                "-i", q_mp3_path,
                "-c:v", "libx264", "-tune", "stillimage", "-pix_fmt", "yuv420p",
                "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-shortest",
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
                    countdown_ratio=ratio, countdown_sec=sec_left, hook_text=hook_text
                )
                cd_img.save(os.path.join(cd_frames_dir, f"frame_{f_i:03d}.png"))

            cd_seg_path = os.path.join(work_dir, f"q_{idx}_cd.mp4")
            self._run_ffmpeg([
                "-framerate", str(cd_fps),
                "-i", os.path.join(cd_frames_dir, "frame_%03d.png"),
                "-f", "lavfi", "-t", "5", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(FPS),
                "-c:a", "aac", "-b:a", "192k", "-shortest",
                cd_seg_path,
            ], f"quiz countdown {idx}")
            segments.append(cd_seg_path)

            # 3. Answer Reveal Card (Green Highlight) + Voiceover
            rev_img_path = os.path.join(work_dir, f"q_{idx}_rev.png")
            rev_mp3_path = os.path.join(work_dir, f"q_{idx}_rev.mp3")
            rev_seg_path = os.path.join(work_dir, f"q_{idx}_rev.mp4")

            rev_img = self._draw_quiz_card(
                idx, total_q, q_text, opts, correct_idx, "reveal",
                explanation=explanation, hook_text=hook_text
            )
            rev_img.save(rev_img_path)

            correct_opt_text = opts[correct_idx] if 0 <= correct_idx < len(opts) else opts[0]
            spoken_rev = f"Correct answer is {letters[correct_idx]}: {correct_opt_text}. {explanation}"
            rev_dur, _ = self._run_tts(spoken_rev, voice, rev_mp3_path)
            self._run_ffmpeg([
                "-loop", "1", "-t", f"{rev_dur + 0.4:.2f}", "-i", rev_img_path,
                "-i", rev_mp3_path,
                "-c:v", "libx264", "-tune", "stillimage", "-pix_fmt", "yuv420p",
                "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-shortest",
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

        self._run_ffmpeg([
            "-f", "concat", "-safe", "0", "-i", concat_txt,
            "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
            final_out,
        ], "quiz final concat")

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
Style: Default,{font_name},74,&H0000FFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,2,5,60,60,180,1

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

    def render_story_short(
        self,
        script_data: Dict[str, Any],
        voice: str = "hi-IN-MadhurNeural",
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

            if got_pexels and os.path.exists(raw_vid) and os.path.getsize(raw_vid) > 10000:
                self._run_ffmpeg([
                    "-stream_loop", "-1", "-t", f"{dur:.2f}", "-i", raw_vid,
                    "-i", sc_mp3,
                    "-vf", f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,crop={WIDTH}:{HEIGHT},eq=brightness=-0.08:contrast=1.08",
                    "-c:v", "libx264", "-preset", "fast", "-pix_fmt", "yuv420p",
                    "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-shortest",
                    sc_vid,
                ], f"story pexels scene {idx}")
            else:
                bg_png = os.path.join(work_dir, f"sc_{idx}_bg.png")
                self._create_fallback_scene_bg(idx, highlight, bg_png)
                self._run_ffmpeg([
                    "-loop", "1", "-t", f"{dur:.2f}", "-i", bg_png,
                    "-i", sc_mp3,
                    "-c:v", "libx264", "-tune", "stillimage", "-pix_fmt", "yuv420p",
                    "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-shortest",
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
        self._run_ffmpeg([
            "-i", merged_raw,
            "-vf", f"subtitles='{ass_escaped}'",
            "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "copy", "-movflags", "+faststart",
            final_out,
        ], "story burn subtitles")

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
