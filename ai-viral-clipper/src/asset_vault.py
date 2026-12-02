"""
Asset Vault Manager & Downloader (100% Free, API-Key-Free)
Downloads and indexes 350+ high-res 3D characters, expressions, gestures, and props
from Microsoft Fluent 3D Emojis (MIT License), synthesizes editing SFX, and generates
deep-color 9:16 animated motion backgrounds.
"""

import os
import re
import json
import math
import wave
import struct
import shutil
import logging
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, Any, List, Optional
from urllib.parse import quote

import requests
from PIL import Image, ImageDraw

logger = logging.getLogger(__name__)

RAW_BASE = "https://raw.githubusercontent.com/Tarikul-Islam-Anik/Animated-Fluent-Emojis/master/"
TREE_API = "https://api.github.com/repos/Tarikul-Islam-Anik/Animated-Fluent-Emojis/git/trees/master?recursive=1"

# Curated category limits (distinct assets, skipping skin-tone duplicates)
CATEGORY_TARGETS = {
    "People": ("characters", 45),
    "People with professions": ("characters", 45),
    "People with activities": ("characters", 35),
    "Smilies": ("expressions", 55),
    "Hand gestures": ("gestures", 25),
    "Animals": ("props", 40),
    "Objects": ("props", 65),
    "Travel and places": ("props", 45),
    "Food": ("props", 30),
    "Activities": ("props", 25),
    "Symbols": ("props", 30),
}

SKIN_TONE_SUFFIXES = (
    "Light Skin Tone",
    "Medium-Light Skin Tone",
    "Medium Skin Tone",
    "Medium-Dark Skin Tone",
    "Dark Skin Tone",
)


def _find_ffmpeg() -> str:
    sys_ffmpeg = shutil.which("ffmpeg")
    if sys_ffmpeg:
        return sys_ffmpeg
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


class AssetVault:
    def __init__(self, assets_dir: str):
        self.assets_dir = os.path.abspath(assets_dir)
        self.chars_dir = os.path.join(self.assets_dir, "characters")
        self.expr_dir = os.path.join(self.assets_dir, "expressions")
        self.props_dir = os.path.join(self.assets_dir, "props")
        self.gestures_dir = os.path.join(self.assets_dir, "gestures")
        self.gs_dir = os.path.join(self.assets_dir, "greenscreen")
        self.bg_dir = os.path.join(self.assets_dir, "backgrounds")
        self.sfx_dir = os.path.join(self.assets_dir, "sfx")
        self.bgm_dir = os.path.join(self.assets_dir, "bgm")
        self.index_file = os.path.join(self.assets_dir, "asset_index.json")

        for d in [
            self.chars_dir,
            self.expr_dir,
            self.props_dir,
            self.gestures_dir,
            self.gs_dir,
            self.bg_dir,
            self.sfx_dir,
            self.bgm_dir,
        ]:
            os.makedirs(d, exist_ok=True)

    def _safe_slug(self, name: str) -> str:
        base = os.path.splitext(name)[0].lower()
        return re.sub(r"[^a-z0-9]+", "_", base).strip("_")

    def _download_and_resize_png(self, repo_path: str, dest_path: str) -> bool:
        if os.path.exists(dest_path) and os.path.getsize(dest_path) > 2000:
            return True
        url = RAW_BASE + quote(repo_path)
        try:
            r = requests.get(url, timeout=15)
            if r.status_code != 200 or len(r.content) < 1000:
                return False
            tmp_path = dest_path + ".tmp"
            with open(tmp_path, "wb") as f:
                f.write(r.content)
            with Image.open(tmp_path) as im:
                im = im.convert("RGBA")
                im.thumbnail((512, 512), Image.Resampling.LANCZOS)
                im.save(dest_path, "PNG", optimize=True)
            os.remove(tmp_path)
            return True
        except Exception:
            if os.path.exists(dest_path + ".tmp"):
                os.remove(dest_path + ".tmp")
            return False

    def download_fluent_3d_pack(self) -> int:
        """Downloads 350+ distinct 3D PNG assets into characters, expressions, gestures, and props."""
        resp = requests.get(TREE_API, timeout=20)
        resp.raise_for_status()
        tree = resp.json().get("tree", [])

        selected: List[tuple] = []
        counts: Dict[str, int] = {k: 0 for k in CATEGORY_TARGETS}

        for item in tree:
            path = item.get("path", "")
            if not path.startswith("Emojis/") or not path.endswith(".png"):
                continue
            parts = path.split("/")
            if len(parts) < 3:
                continue
            gh_cat = parts[1]
            if gh_cat not in CATEGORY_TARGETS:
                continue
            filename = parts[-1]
            if any(tone in filename for tone in SKIN_TONE_SUFFIXES):
                continue

            sub_dir, limit = CATEGORY_TARGETS[gh_cat]
            if counts[gh_cat] >= limit:
                continue

            slug = self._safe_slug(filename)
            target_folder = {
                "characters": self.chars_dir,
                "expressions": self.expr_dir,
                "gestures": self.gestures_dir,
                "props": self.props_dir,
            }[sub_dir]
            dest = os.path.join(target_folder, f"{slug}.png")
            selected.append((path, dest))
            counts[gh_cat] += 1

        ok = 0
        with ThreadPoolExecutor(max_workers=12) as pool:
            futs = [pool.submit(self._download_and_resize_png, rp, dp) for rp, dp in selected]
            for fut in as_completed(futs):
                if fut.result():
                    ok += 1
        logger.info(f"AssetVault 3D PNG download complete: {ok}/{len(selected)} ready.")
        return ok

    def generate_sfx_pack(self):
        """Synthesizes clean pop, whoosh, ding, tick, and celebrate WAV files."""
        sr = 44100

        def _write_wav(filename: str, samples: List[float]):
            path = os.path.join(self.sfx_dir, filename)
            if os.path.exists(path) and os.path.getsize(path) > 500:
                return
            with wave.open(path, "w") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sr)
                frames = bytearray()
                for s in samples:
                    v = max(-32767, min(32767, int(s * 32767)))
                    frames.extend(struct.pack("<h", v))
                wf.writeframes(bytes(frames))

        # 1. Pop (short rising bubble)
        pop = [math.sin(2 * math.pi * (320 + 900 * (i / (0.09 * sr))) * (i / sr)) * math.exp(-i / (0.025 * sr)) * 0.6 for i in range(int(0.09 * sr))]
        _write_wav("pop.wav", pop)

        # 2. Ding (bright answer chime)
        ding = [
            (0.6 * math.sin(2 * math.pi * 880 * (i / sr)) + 0.4 * math.sin(2 * math.pi * 1318.5 * (i / sr)))
            * math.exp(-i / (0.18 * sr)) * 0.55
            for i in range(int(0.45 * sr))
        ]
        _write_wav("ding.wav", ding)

        # 3. Tick (countdown woodblock)
        tick = [math.sin(2 * math.pi * 1100 * (i / sr)) * math.exp(-i / (0.015 * sr)) * 0.45 for i in range(int(0.06 * sr))]
        _write_wav("tick.wav", tick)

        # 4. Celebrate (happy 3-note arpeggio C5-E5-G5)
        cel = []
        notes = [(523.25, 0.0), (659.25, 0.09), (783.99, 0.18), (1046.5, 0.27)]
        total_s = int(0.65 * sr)
        for i in range(total_s):
            t = i / sr
            val = 0.0
            for freq, start_t in notes:
                if t >= start_t:
                    dt = t - start_t
                    val += math.sin(2 * math.pi * freq * dt) * math.exp(-dt / 0.15) * 0.25
            cel.append(val)
        _write_wav("celebrate.wav", cel)

    def generate_motion_backgrounds(self):
        """Creates 6 deep-color 9:16 animated 6-second loop MP4 backgrounds (no API key needed)."""
        ffmpeg = _find_ffmpeg()
        themes = [
            ("bg_cosmic_purple.mp4", (18, 12, 48), (76, 20, 120), (168, 85, 247)),
            ("bg_cyber_navy.mp4", (10, 22, 52), (14, 74, 118), (56, 189, 248)),
            ("bg_crimson_energy.mp4", (38, 10, 32), (120, 18, 56), (244, 63, 94)),
            ("bg_emerald_deep.mp4", (8, 34, 34), (16, 94, 72), (52, 211, 153)),
            ("bg_golden_royal.mp4", (28, 18, 42), (96, 48, 22), (250, 204, 21)),
            ("bg_kids_bright.mp4", (26, 36, 96), (62, 42, 138), (251, 191, 36)),
        ]
        w, h = 540, 960  # Render 540x960 and upscale cleanly to 1080x1920 during final compose
        fps = 12
        total_frames = 4 * fps  # 4-second seamless loop
        tmp_dir = os.path.join(self.bg_dir, "_tmp_frames")

        for fname, top_c, bot_c, glow_c in themes:
            out_mp4 = os.path.join(self.bg_dir, fname)
            if os.path.exists(out_mp4) and os.path.getsize(out_mp4) > 20000:
                continue
            os.makedirs(tmp_dir, exist_ok=True)
            for fi in range(total_frames):
                img = Image.new("RGB", (w, h), top_c)
                draw = ImageDraw.Draw(img)
                for y in range(0, h, 4):
                    t = y / h
                    r = int(top_c[0] + (bot_c[0] - top_c[0]) * t)
                    g = int(top_c[1] + (bot_c[1] - top_c[1]) * t)
                    b = int(top_c[2] + (bot_c[2] - top_c[2]) * t)
                    draw.rectangle([(0, y), (w, y + 4)], fill=(r, g, b))

                # Smooth drifting bokeh / glowing orbs
                phase = (fi / total_frames) * 2 * math.pi
                for oi in range(10):
                    ox = int((w * ((oi * 37) % 100) / 100.0) + math.sin(phase + oi) * 28)
                    oy = int((h * ((oi * 53) % 100) / 100.0) + math.cos(phase + oi * 0.7) * 35)
                    rad = 22 + (oi % 4) * 14
                    c = tuple(int(glow_c[k] * 0.45 + bot_c[k] * 0.55) for k in range(3))
                    draw.ellipse([(ox - rad, oy - rad), (ox + rad, oy + rad)], fill=c)

                img.save(os.path.join(tmp_dir, f"f_{fi:03d}.png"))

            cmd = [
                ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                "-framerate", str(fps),
                "-i", os.path.join(tmp_dir, "f_%03d.png"),
                "-vf", "scale=1080:1920:flags=bilinear",
                "-c:v", "libx264", "-preset", "fast", "-pix_fmt", "yuv420p", "-r", "30",
                out_mp4,
            ]
            subprocess.run(cmd, check=True)
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def download_bgm_pack(self) -> int:
        """Downloads 6 non-copyright instrumental BGM tracks (soft, kids, viral, mystery, happy, story) and trims 60s loops."""
        ffmpeg = _find_ffmpeg()
        tracks = [
            ("bgm_viral_upbeat.mp3", "https://www.soundhelix.com/examples/mp3/SoundHelix-Song-1.mp3"),
            ("bgm_soft_calm.mp3", "https://www.soundhelix.com/examples/mp3/SoundHelix-Song-2.mp3"),
            ("bgm_happy_quiz.mp3", "https://www.soundhelix.com/examples/mp3/SoundHelix-Song-3.mp3"),
            ("bgm_kids_playful.mp3", "https://www.soundhelix.com/examples/mp3/SoundHelix-Song-6.mp3"),
            ("bgm_mystery_facts.mp3", "https://www.soundhelix.com/examples/mp3/SoundHelix-Song-8.mp3"),
            ("bgm_story_cinematic.mp3", "https://www.soundhelix.com/examples/mp3/SoundHelix-Song-10.mp3"),
        ]
        ok = 0
        for fname, url in tracks:
            dest = os.path.join(self.bgm_dir, fname)
            if os.path.exists(dest) and os.path.getsize(dest) > 50000:
                ok += 1
                continue
            raw_tmp = dest + ".raw.mp3"
            try:
                r = requests.get(url, stream=True, timeout=30)
                if r.status_code != 200:
                    continue
                with open(raw_tmp, "wb") as f:
                    downloaded = 0
                    for chunk in r.iter_content(chunk_size=65536):
                        if chunk:
                            f.write(chunk)
                            downloaded += len(chunk)
                            if downloaded > 2_800_000:  # ~2.8 MB is plenty for >90s
                                break
                subprocess.run([
                    ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                    "-ss", "12", "-t", "60", "-i", raw_tmp,
                    "-af", "afade=t=in:st=0:d=1.5,afade=t=out:st=58:d=2",
                    "-c:a", "libmp3lame", "-b:a", "128k",
                    dest,
                ], check=True)
                ok += 1
            except Exception as e:
                logger.warning(f"BGM download notice for {fname}: {e}")
            finally:
                if os.path.exists(raw_tmp):
                    os.remove(raw_tmp)
        return ok

    def find_bgm(self, mood: str = "kids") -> Optional[str]:
        """Selects the best matching non-copyright BGM track for the video mood/script."""
        idx = self.load_index()
        bgms = idx.get("bgm", [])
        if not bgms:
            return None
        m = (mood or "").lower()
        mood_map = {
            "soft": ["soft", "calm", "lofi", "emotional"],
            "viral": ["viral", "upbeat", "energetic", "motivation"],
            "kids": ["kids", "playful", "happy", "quiz"],
            "happy": ["happy", "quiz", "kids", "playful"],
            "mystery": ["mystery", "facts", "space", "science"],
            "story": ["story", "cinematic", "mystery", "soft"],
        }
        keywords = mood_map.get(m, [m])
        for kw in keywords:
            for item in bgms:
                if kw in item.get("name", "").lower() and os.path.exists(item.get("path", "")):
                    return item["path"]
        return bgms[0].get("path") if os.path.exists(bgms[0].get("path", "")) else None

    def build_index(self) -> Dict[str, Any]:
        """Scans all asset folders and saves asset_index.json."""
        index: Dict[str, List[Dict[str, Any]]] = {
            "characters": [],
            "expressions": [],
            "gestures": [],
            "props": [],
            "greenscreen": [],
            "backgrounds": [],
            "sfx": [],
            "bgm": [],
        }
        folder_map = [
            ("characters", self.chars_dir, ".png"),
            ("expressions", self.expr_dir, ".png"),
            ("gestures", self.gestures_dir, ".png"),
            ("props", self.props_dir, ".png"),
            ("greenscreen", self.gs_dir, ".mp4"),
            ("backgrounds", self.bg_dir, ".mp4"),
            ("sfx", self.sfx_dir, ".wav"),
            ("bgm", self.bgm_dir, ".mp3"),
        ]
        for cat, folder, ext in folder_map:
            if not os.path.exists(folder):
                continue
            for f in sorted(os.listdir(folder)):
                if f.lower().endswith(ext):
                    slug = os.path.splitext(f)[0]
                    keywords = [k for k in slug.split("_") if k]
                    index[cat].append({
                        "name": slug,
                        "file": f,
                        "path": os.path.join(folder, f),
                        "keywords": keywords,
                    })

        with open(self.index_file, "w", encoding="utf-8") as f:
            json.dump(index, f, indent=2)
        return index

    def load_index(self) -> Dict[str, Any]:
        if os.path.exists(self.index_file):
            try:
                with open(self.index_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return self.build_index()

    def find_best_asset(self, query: str, categories: Optional[List[str]] = None) -> Optional[str]:
        """Finds the closest matching 3D PNG asset path by keyword overlap."""
        idx = self.load_index()
        cats = categories or ["props", "expressions", "characters", "gestures"]
        q_words = set(re.findall(r"[a-z0-9]+", (query or "").lower()))
        best_score = 0
        best_path = None
        for cat in cats:
            for item in idx.get(cat, []):
                kw = set(item.get("keywords", []))
                score = len(q_words & kw)
                # Partial substring bonus
                if score == 0:
                    for qw in q_words:
                        if len(qw) >= 3 and any(qw in k for k in kw):
                            score += 0.5
                if score > best_score and os.path.exists(item.get("path", "")):
                    best_score = score
                    best_path = item["path"]
        return best_path

    def get_character_by_role(self, role: str = "boy", expression: str = "happy") -> Optional[str]:
        """Picks a 3D character (male/female/boy/girl/scientist) or matching 3D expression."""
        role_map = {
            "boy": "boy child kid",
            "girl": "girl child kid",
            "male": "man male teacher scientist",
            "female": "woman female teacher scientist",
            "happy": "grinning smiling star_struck party",
            "thinking": "thinking monocle",
            "curious": "astonished open_mouth thinking",
            "excited": "star_struck smiling_face_with_sunglasses",
        }
        q = role_map.get(expression) or role_map.get(role) or f"{role} {expression}"
        return self.find_best_asset(q, categories=["expressions", "characters"])


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    vault = AssetVault(os.path.join(base, "assets"))
    cnt = vault.download_fluent_3d_pack()
    vault.generate_sfx_pack()
    vault.generate_motion_backgrounds()
    idx = vault.build_index()
    print(
        "VAULT_READY:",
        {k: len(v) for k, v in idx.items()},
        "TOTAL_3D_PNG:",
        cnt,
    )
