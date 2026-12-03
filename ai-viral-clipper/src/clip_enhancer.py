"""
Post-Cut Pro Clip Enhancer for YouTube Clipper:
1. Subtle voice pitch/timbre tweak (+3.5% natural pitch shift, preserves speaker feel)
2. 4-5 situational SFX triggers (pop, ding, tick, celebrate)
3. Smooth non-copyright BGM from AssetVault matched to clip mood
4. 3-5 timed 3D Asset overlays (icons, emojis, props) matched to clip script/words
5. 5-second branded Follow & Subscribe outro end-card
"""

import os
import re
import time
import shutil
import logging
import subprocess
from typing import Dict, Any, List, Optional
from PIL import Image, ImageDraw, ImageFont

from src.asset_vault import AssetVault

logger = logging.getLogger(__name__)

WIDTH = 1080
HEIGHT = 1920


def _load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    candidates = [
        r"C:\Windows\Fonts\segoeuib.ttf" if bold else r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return ImageFont.load_default()


class ClipEnhancer:
    def __init__(self, ffmpeg_path: str, base_dir: str, temp_dir: str):
        self.ffmpeg_path = ffmpeg_path
        self.base_dir = os.path.abspath(base_dir)
        self.temp_dir = os.path.abspath(temp_dir)
        os.makedirs(self.temp_dir, exist_ok=True)
        self.vault = AssetVault(os.path.join(self.base_dir, "assets"))

    def _get_duration(self, path: str) -> float:
        proc = subprocess.run([self.ffmpeg_path, "-i", path], capture_output=True, text=True)
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr or "")
        if m:
            return max(1.0, int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)))
        return 20.0

    def _pick_script_assets(
        self, clip_data: Dict[str, Any], words_data: List[Dict[str, Any]], duration: float
    ) -> List[Dict[str, Any]]:
        """Picks 4 timed 3D assets (props/expressions/gestures) spaced across the clip."""
        start_t = float(clip_data.get("start_time", 0.0))
        text_blob = " ".join([
            str(clip_data.get("title", "")),
            str(clip_data.get("hook_reason", "")),
            str(clip_data.get("captions", "")),
        ])

        # Collect 4 word windows across the clip
        clip_words = [
            w for w in (words_data or [])
            if start_t <= float(w.get("start", 0)) <= start_t + duration
        ]

        slots = [0.10, 0.32, 0.55, 0.78]
        chosen_overlays: List[Dict[str, Any]] = []
        used_paths = set()
        fallback_queries = ["fire rocket", "astonished star_struck", "money trophy", "thumbs_up clapping"]

        for idx, ratio in enumerate(slots):
            t_at = round(duration * ratio, 2)
            t_end = round(min(duration - 0.3, t_at + 3.2), 2)
            if t_end <= t_at + 0.5:
                continue

            # Grab nearby spoken words at this timestamp
            nearby = " ".join(
                w.get("word", "") for w in clip_words
                if abs((float(w.get("start", 0)) - start_t) - t_at) <= 2.5
            )
            query = f"{nearby} {text_blob} {fallback_queries[idx % len(fallback_queries)]}"
            asset_path = self.vault.find_best_asset(query, categories=["props", "expressions", "gestures"])
            if not asset_path or asset_path in used_paths:
                asset_path = self.vault.find_best_asset(fallback_queries[idx % len(fallback_queries)], categories=["props", "expressions", "gestures"])
            if asset_path and os.path.exists(asset_path):
                used_paths.add(asset_path)
                chosen_overlays.append({
                    "path": asset_path,
                    "start": t_at,
                    "end": t_end,
                    "x": 815 if idx % 2 == 0 else 65,
                    "y": 195,
                })
        return chosen_overlays

    def _build_5s_outro(self, out_mp4: str, bgm_path: Optional[str] = None) -> bool:
        """Creates a 5-second 1080x1920 Follow & Subscribe animated outro card."""
        out_png = out_mp4.replace(".mp4", ".png")
        img = Image.new("RGB", (WIDTH, HEIGHT), (14, 18, 44))
        draw = ImageDraw.Draw(img)

        # Deep rich gradient background
        for y in range(0, HEIGHT, 4):
            t = y / HEIGHT
            r = int(16 + (72 - 16) * t)
            g = int(20 + (24 - 20) * t)
            b = int(56 + (108 - 56) * t)
            draw.rectangle([(0, y), (WIDTH, y + 4)], fill=(r, g, b))

        # Center glass card
        draw.rounded_rectangle([(80, 470), (WIDTH - 80, 1430)], radius=48, fill=(22, 28, 64), outline=(99, 102, 241), width=5)

        # Paste 3D Celebrate / Thumbs Up / Bell asset if available
        badge_asset = self.vault.find_best_asset("partying bell star_struck", categories=["expressions", "props", "gestures"])
        if badge_asset and os.path.exists(badge_asset):
            try:
                with Image.open(badge_asset) as ic:
                    rgba = ic.convert("RGBA")
                    rgba.thumbnail((240, 240), Image.Resampling.LANCZOS)
                    tmp = img.convert("RGBA")
                    tmp.alpha_composite(rgba, (WIDTH // 2 - rgba.width // 2, 540))
                    img = tmp.convert("RGB")
                    draw = ImageDraw.Draw(img)
            except Exception:
                pass

        f_title = _load_font(62, bold=True)
        f_sub = _load_font(42, bold=True)
        f_cta = _load_font(48, bold=True)

        draw.text((WIDTH // 2, 855), "THANKS FOR WATCHING!", font=f_title, fill=(255, 255, 255), anchor="mm")
        draw.text((WIDTH // 2, 935), "Enjoyed this clip? Support us!", font=f_sub, fill=(203, 213, 225), anchor="mm")

        # Subscribe & Follow Pill
        draw.rounded_rectangle([(150, 1045), (WIDTH - 150, 1185)], radius=42, fill=(225, 29, 72), outline=(255, 255, 255), width=4)
        draw.text((WIDTH // 2, 1115), "FOLLOW & SUBSCRIBE 🔔", font=f_cta, fill=(255, 255, 255), anchor="mm")

        draw.text((WIDTH // 2, 1275), "New Viral Shorts Every Day!", font=f_sub, fill=(250, 204, 21), anchor="mm")
        img.save(out_png)

        cel_wav = os.path.join(self.vault.sfx_dir, "celebrate.wav")
        cmd = [
            self.ffmpeg_path, "-y", "-hide_banner", "-loglevel", "error",
            "-loop", "1", "-t", "5", "-i", out_png,
        ]
        if bgm_path and os.path.exists(bgm_path):
            cmd.extend(["-stream_loop", "-1", "-t", "5", "-i", bgm_path])
            if os.path.exists(cel_wav):
                cmd.extend(["-i", cel_wav])
                cmd.extend([
                    "-filter_complex",
                    "[1:a]aformat=sample_rates=48000:channel_layouts=stereo,volume=0.22,afade=t=out:st=3.5:d=1.5[b];"
                    "[2:a]aformat=sample_rates=48000:channel_layouts=stereo,volume=0.45[c];"
                    "[b][c]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]",
                    "-map", "0:v", "-map", "[a]",
                ])
            else:
                cmd.extend([
                    "-filter_complex",
                    "[1:a]aformat=sample_rates=48000:channel_layouts=stereo,volume=0.25,afade=t=out:st=3.5:d=1.5[a]",
                    "-map", "0:v", "-map", "[a]",
                ])
        elif os.path.exists(cel_wav):
            cmd.extend(["-i", cel_wav, "-filter_complex", "[1:a]aformat=sample_rates=48000:channel_layouts=stereo,apad=whole_dur=5[a]", "-map", "0:v", "-map", "[a]"])
        else:
            cmd.extend(["-f", "lavfi", "-t", "5", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000", "-map", "0:v", "-map", "1:a"])

        cmd.extend([
            "-c:v", "libx264", "-tune", "stillimage", "-preset", "superfast", "-pix_fmt", "yuv420p",
            "-r", "30", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-shortest",
            out_mp4,
        ])
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if os.path.exists(out_png):
            os.remove(out_png)
        return proc.returncode == 0

    def enhance_clip(
        self,
        clip_path: str,
        clip_data: Dict[str, Any],
        words_data: List[Dict[str, Any]],
        bgm_path: Optional[str] = None,
        bgm_volume: float = 0.11,
        voice_pitch_shift: float = 1.035,
        add_outro: bool = True,
    ) -> str:
        """Applies voice tweak, 4-5 SFX, smooth BGM, 3D overlays, and 5s outro to clip_path."""
        if not os.path.exists(clip_path):
            return clip_path

        work_tag = f"enh_{int(time.time() * 1000)}"
        dur = self._get_duration(clip_path)

        # Pick mood-matched BGM from AssetVault if not provided
        if not bgm_path or not os.path.exists(bgm_path):
            title_low = (str(clip_data.get("title", "")) + " " + str(clip_data.get("hook_reason", ""))).lower()
            mood = "mystery" if any(k in title_low for k in ["secret", "fact", "space", "science"]) else (
                "soft" if any(k in title_low for k in ["story", "emotion", "life"]) else "viral"
            )
            bgm_path = self.vault.find_bgm(mood)

        # 1. Pick 4 timed 3D assets
        overlays = self._pick_script_assets(clip_data, words_data, dur)

        # 2. Pick 4-5 situational SFX files
        sfx_names = ["pop.wav", "ding.wav", "tick.wav", "pop.wav", "celebrate.wav"]
        sfx_ratios = [0.12, 0.34, 0.56, 0.78, 0.92]
        sfx_items = []
        for s_name, s_ratio in zip(sfx_names, sfx_ratios):
            sp = os.path.join(self.vault.sfx_dir, s_name)
            if os.path.exists(sp) and dur > 4.0:
                sfx_items.append((sp, int(dur * s_ratio * 1000)))

        enhanced_body = os.path.join(self.temp_dir, f"{work_tag}_body.mp4")
        cmd = [self.ffmpeg_path, "-y", "-hide_banner", "-loglevel", "error", "-i", clip_path]
        in_idx = 1
        fc_parts: List[str] = []

        # Video: overlay 3D assets at timed intervals
        v_label = "[0:v]"
        for oi, ov in enumerate(overlays):
            badge_png = os.path.join(self.temp_dir, f"{work_tag}_ov_{oi}.png")
            # Draw soft dark glowing pill behind 3D asset so it pops cleanly
            card = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
            cdraw = ImageDraw.Draw(card)
            cdraw.ellipse([(8, 8), (192, 192)], fill=(15, 23, 42, 185), outline=(250, 204, 21, 235), width=5)
            with Image.open(ov["path"]) as ic:
                rgba = ic.convert("RGBA")
                rgba.thumbnail((145, 145), Image.Resampling.LANCZOS)
                card.alpha_composite(rgba, (100 - rgba.width // 2, 100 - rgba.height // 2))
            card.save(badge_png)

            cmd.extend(["-i", badge_png])
            next_v = f"[v{oi}]"
            fc_parts.append(
                f"{v_label}[{in_idx}:v]overlay={ov['x']}:{ov['y']}:enable='between(t,{ov['start']},{ov['end']})'{next_v}"
            )
            v_label = next_v
            in_idx += 1

        # Audio: subtle pitch tweak (+3.5% keeps natural speaker feel!) + BGM + 4-5 SFX
        pitch = max(0.95, min(1.06, float(voice_pitch_shift)))
        atempo_fix = round(1.0 / pitch, 5)
        fc_parts.append(
            f"[0:a]aformat=sample_rates=48000:channel_layouts=stereo,"
            f"asetrate=48000*{pitch},aresample=48000,atempo={atempo_fix},"
            f"treble=g=1.5,acompressor=threshold=-18dB:ratio=2:attack=15:release=120[v_aud]"
        )
        audio_mix_labels = ["[v_aud]"]

        if bgm_path and os.path.exists(bgm_path):
            cmd.extend(["-stream_loop", "-1", "-i", bgm_path])
            fc_parts.append(
                f"[{in_idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,volume={bgm_volume}[bgm_a]"
            )
            audio_mix_labels.append("[bgm_a]")
            in_idx += 1

        for si, (sp, delay_ms) in enumerate(sfx_items):
            cmd.extend(["-i", sp])
            fc_parts.append(
                f"[{in_idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,adelay={delay_ms}|{delay_ms},volume=0.28[sfx_{si}]"
            )
            audio_mix_labels.append(f"[sfx_{si}]")
            in_idx += 1

        fc_parts.append(
            "".join(audio_mix_labels)
            + f"amix=inputs={len(audio_mix_labels)}:duration=first:dropout_transition=0:normalize=0[aout]"
        )

        cmd.extend([
            "-filter_complex", ";".join(fc_parts),
            "-map", v_label, "-map", "[aout]",
            "-c:v", "libx264", "-preset", "superfast", "-crf", "19", "-pix_fmt", "yuv420p",
            "-r", "30", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-movflags", "+faststart", "-shortest",
            enhanced_body,
        ])
        proc = subprocess.run(cmd, capture_output=True, text=True)

        # Clean up temp overlay PNGs
        for oi in range(len(overlays)):
            p = os.path.join(self.temp_dir, f"{work_tag}_ov_{oi}.png")
            if os.path.exists(p):
                os.remove(p)

        if proc.returncode != 0:
            logger.warning(f"ClipEnhancer body pass warning: {proc.stderr[-300:]}")
            return clip_path

        # 3. Append 5-second Follow & Subscribe Outro
        if add_outro:
            outro_mp4 = os.path.join(self.temp_dir, f"{work_tag}_outro.mp4")
            if self._build_5s_outro(outro_mp4, bgm_path=bgm_path):
                concat_txt = os.path.join(self.temp_dir, f"{work_tag}_concat.txt")
                merged_out = os.path.join(self.temp_dir, f"{work_tag}_merged.mp4")
                with open(concat_txt, "w", encoding="utf-8") as cf:
                    cf.write("file '" + enhanced_body.replace("\\", "/") + "'\n")
                    cf.write("file '" + outro_mp4.replace("\\", "/") + "'\n")
                cproc = subprocess.run([
                    self.ffmpeg_path, "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "concat", "-safe", "0", "-i", concat_txt,
                    "-c:v", "libx264", "-preset", "superfast", "-crf", "19", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                    "-movflags", "+faststart",
                    merged_out,
                ], capture_output=True, text=True)
                for tmp_f in (outro_mp4, concat_txt):
                    if os.path.exists(tmp_f):
                        os.remove(tmp_f)
                if cproc.returncode == 0 and os.path.exists(merged_out):
                    shutil.move(merged_out, clip_path)
                    if os.path.exists(enhanced_body):
                        os.remove(enhanced_body)
                    return clip_path

        if os.path.exists(enhanced_body):
            shutil.move(enhanced_body, clip_path)
        return clip_path
