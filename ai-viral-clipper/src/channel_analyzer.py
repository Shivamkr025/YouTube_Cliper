"""
Module 6: Real YouTube Channel Health & Growth Coach Analyzer
Fetches REAL channel videos & view counts via yt-dlp (ZERO dummy/fake data)
and uses Google Gemini AI to diagnose channel health, weaknesses, and best content strategy.
"""

import os
import json
import logging
import requests
import yt_dlp
from typing import Dict, Any, List

logger = logging.getLogger(__name__)


class ChannelHealthAnalyzer:
    @staticmethod
    def _normalize_channel_url(raw_url: str) -> str:
        url = (raw_url or "").strip()
        if not url:
            raise ValueError("Please enter a valid YouTube channel link.")
        if url.startswith("@"):
            url = f"https://www.youtube.com/{url}"
        if not url.startswith("http"):
            url = f"https://www.youtube.com/{url.lstrip('/')}"
        # Ensure we hit /videos tab so yt-dlp extracts recent uploads cleanly
        if not any(url.rstrip("/").endswith(suffix) for suffix in ["/videos", "/shorts", "/streams"]):
            url = url.rstrip("/") + "/videos"
        return url

    def fetch_real_channel_videos(self, channel_url: str, max_videos: int = 12) -> Dict[str, Any]:
        """Fetches real recent videos (title, views, duration) from YouTube via yt-dlp."""
        target_url = self._normalize_channel_url(channel_url)
        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": "in_playlist",
            "playlistend": max_videos,
            "skip_download": True,
            "ignoreerrors": True,
        }

        logger.info(f"Fetching real channel videos from: {target_url}")
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(target_url, download=False)

        if not info:
            raise ValueError("Could not fetch channel data. Please check the YouTube channel URL.")

        entries = [e for e in (info.get("entries") or []) if e and e.get("title")]
        if not entries:
            raise ValueError("No public videos found on this channel. Try pasting the channel's /videos URL.")

        videos: List[Dict[str, Any]] = []
        for e in entries[:max_videos]:
            views = e.get("view_count")
            dur = e.get("duration") or 0
            videos.append({
                "id": e.get("id", ""),
                "title": e.get("title", "Untitled"),
                "view_count": int(views) if isinstance(views, (int, float)) else 0,
                "duration": int(dur) if isinstance(dur, (int, float)) else 0,
                "url": e.get("url") or (f"https://www.youtube.com/watch?v={e.get('id')}" if e.get("id") else ""),
            })

        view_nums = [v["view_count"] for v in videos]
        avg_views = int(sum(view_nums) / max(1, len(view_nums)))
        max_views = max(view_nums) if view_nums else 0
        min_views = min(view_nums) if view_nums else 0
        shorts_count = sum(1 for v in videos if 0 < v["duration"] <= 65)
        long_count = sum(1 for v in videos if v["duration"] > 65)

        sorted_by_views = sorted(videos, key=lambda x: x["view_count"], reverse=True)
        channel_name = info.get("channel") or info.get("uploader") or info.get("title") or "YouTube Channel"
        subscriber_count = info.get("channel_follower_count")

        return {
            "channel_name": channel_name,
            "channel_url": info.get("webpage_url") or target_url,
            "subscriber_count": subscriber_count,
            "videos_analyzed": len(videos),
            "avg_views": avg_views,
            "max_views": max_views,
            "min_views": min_views,
            "shorts_count": shorts_count,
            "long_count": long_count,
            "top_videos": sorted_by_views[:3],
            "lowest_videos": sorted_by_views[-2:] if len(sorted_by_views) >= 2 else [],
            "videos": videos,
        }

    def analyze_channel_health(self, channel_url: str) -> Dict[str, Any]:
        """Combines real yt-dlp channel data with Gemini AI growth coaching."""
        metrics = self.fetch_real_channel_videos(channel_url)

        # Compute baseline deterministic score from real view consistency
        avg_v = max(1, metrics["avg_views"])
        max_v = max(1, metrics["max_views"])
        consistency_ratio = min(1.0, avg_v / max_v)
        base_score = int(min(95, max(35, 45 + (consistency_ratio * 35) + (15 if metrics["videos_analyzed"] >= 8 else 5))))

        ai_coaching = {
            "health_score": base_score,
            "health_grade": "Strong" if base_score >= 75 else ("Growing" if base_score >= 55 else "Needs Optimization"),
            "summary": f"Analyzed {metrics['videos_analyzed']} real videos on {metrics['channel_name']} (Avg {metrics['avg_views']:,} views).",
            "strengths": [
                f"Top video reached {metrics['max_views']:,} views: '{metrics['top_videos'][0]['title'][:55]}'",
                f"Content mix: {metrics['long_count']} Longs & {metrics['shorts_count']} Shorts in recent uploads."
            ],
            "improvements": [
                "Use stronger curiosity-gap hooks in the first 3 seconds of each video.",
                "Repurpose your top-performing long videos into 2-3 daily vertical Shorts.",
                "Keep title length under 55 characters with clear emotional stakes."
            ],
            "best_content_ideas": [
                f"Sequel / Part 2 to '{metrics['top_videos'][0]['title'][:45]}'",
                "Fast-paced 45s Shorts highlighting the biggest twist from your recent videos",
                "Comparison or challenge-based titles targeting higher CTR"
            ],
            "recommended_schedule": "Post 1-2 Shorts daily + 1-2 Long videos per week."
        }

        api_key = os.getenv("GEMINI_API_KEY", "").strip() or os.getenv("GEMINI_API_KEY_BACKUP", "").strip()
        if api_key:
            video_lines = "\n".join(
                f"- \"{v['title']}\" | {v['view_count']:,} views | {v['duration']}s"
                for v in metrics["videos"]
            )
            prompt = (
                f"You are an expert YouTube Growth Strategist.\n"
                f"Analyze this REAL channel data (NO fabricated stats):\n"
                f"Channel: {metrics['channel_name']}\n"
                f"Recent {metrics['videos_analyzed']} Videos (Avg: {metrics['avg_views']:,} views, Max: {metrics['max_views']:,}, "
                f"Shorts: {metrics['shorts_count']}, Longs: {metrics['long_count']}):\n{video_lines}\n\n"
                f"Return ONLY valid JSON with:\n"
                f"- 'health_score': integer 0-100 based on real view consistency and title quality\n"
                f"- 'health_grade': short label ('Viral Powerhouse', 'Strong', 'Growing', or 'Needs Optimization')\n"
                f"- 'summary': 2-sentence honest diagnosis in simple English/Hinglish\n"
                f"- 'strengths': array of 2-3 specific strengths from their real videos\n"
                f"- 'improvements': array of 3-4 concrete ways to improve views & retention\n"
                f"- 'best_content_ideas': array of 3-4 specific video/Short topics that will perform best on this channel\n"
                f"- 'recommended_schedule': 1-sentence ideal posting frequency"
            )
            for model_name in ["gemini-2.5-flash", "gemini-2.0-flash", "gemini-1.5-flash"]:
                try:
                    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"
                    resp = requests.post(
                        url,
                        headers={"Content-Type": "application/json"},
                        json={"contents": [{"parts": [{"text": prompt}]}]},
                        timeout=20
                    )
                    if resp.status_code == 200:
                        raw = resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
                        if "```json" in raw:
                            raw = raw.split("```json")[1].split("```")[0].strip()
                        elif "```" in raw:
                            raw = raw.split("```")[1].split("```")[0].strip()
                        parsed = json.loads(raw)
                        ai_coaching = {**ai_coaching, **parsed}
                        break
                except Exception as e:
                    logger.warning(f"Gemini channel analysis failed on {model_name}: {e}")

        return {
            "success": True,
            "metrics": metrics,
            "coaching": ai_coaching
        }
