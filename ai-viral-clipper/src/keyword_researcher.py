"""
Step 2: Category & Domain Top 20 High-Ranking Keywords + Backlink Researcher
Combines:
- pytrends (Google Trends rising/related queries with safe rate-limit fallback)
- Serper.dev API (if SERPER_API_KEY is set)
- Google Autocomplete Suggestions (free, zero API key)
- Gemini 3.5 Flash prioritization & deduplication against existing_content.json
Saves prioritized Top 20 keywords to top_20_keywords.json + Backlink Targets.
"""

import os
import re
import json
import time
import logging
from typing import Dict, Any, List, Optional

import requests

logger = logging.getLogger(__name__)


def _extract_json(raw: str) -> Any:
    text = (raw or "").strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence:
        text = fence.group(1).strip()
    first_obj = text.find("{")
    first_arr = text.find("[")
    starts = [i for i in (first_obj, first_arr) if i != -1]
    if starts:
        start = min(starts)
        end = max(text.rfind("}"), text.rfind("]"))
        if end > start:
            text = text[start:end + 1]
    text = re.sub(r",\s*([}\]])", r"\1", text)
    return json.loads(text)


class KeywordResearcher:
    def __init__(self, output_dir: str):
        self.output_dir = os.path.abspath(output_dir)
        os.makedirs(self.output_dir, exist_ok=True)
        self.top20_file = os.path.join(self.output_dir, "top_20_keywords.json")

    def _fetch_pytrends(self, seed_term: str) -> List[str]:
        """Safely queries Google Trends via pytrends (never crashes on 429)."""
        rising: List[str] = []
        try:
            from pytrends.request import TrendReq
            pytrends = TrendReq(hl="en-US", tz=330, timeout=(6, 12))
            kw = seed_term[:80].strip()
            if not kw:
                return []
            pytrends.build_payload([kw], cat=0, timeframe="today 3-m", geo="")
            rq = pytrends.related_queries()
            if kw in rq and rq[kw]:
                for key in ("rising", "top"):
                    df = rq[kw].get(key)
                    if df is not None and not df.empty and "query" in df.columns:
                        rising.extend(df["query"].dropna().astype(str).tolist()[:8])
        except Exception as e:
            logger.warning(f"pytrends notice for '{seed_term}': {e}")
        return list(dict.fromkeys(rising))[:12]

    def _fetch_google_suggest(self, seed_terms: List[str]) -> List[str]:
        out: List[str] = []
        for term in seed_terms[:4]:
            try:
                r = requests.get(
                    "https://suggestqueries.google.com/complete/search",
                    params={"client": "firefox", "q": term},
                    timeout=8,
                )
                if r.status_code == 200:
                    arr = r.json()
                    if isinstance(arr, list) and len(arr) > 1 and isinstance(arr[1], list):
                        out.extend(str(x) for x in arr[1][:8])
            except Exception:
                pass
        return list(dict.fromkeys(out))

    def _fetch_serper(self, query: str) -> Dict[str, Any]:
        serper_key = os.getenv("SERPER_API_KEY", "").strip()
        if not serper_key:
            return {}
        try:
            r = requests.post(
                "https://google.serper.dev/search",
                headers={"X-API-KEY": serper_key, "Content-Type": "application/json"},
                json={"q": query, "num": 10},
                timeout=12,
            )
            if r.status_code == 200:
                d = r.json()
                return {
                    "related_searches": [x.get("query") for x in d.get("relatedSearches", []) if x.get("query")],
                    "paa": [x.get("question") for x in d.get("peopleAlsoAsk", []) if x.get("question")],
                    "top_urls": [x.get("link") for x in d.get("organic", [])[:6]],
                }
        except Exception as e:
            logger.warning(f"Serper keyword notice: {e}")
        return {}

    def find_top_20_keywords(
        self,
        domain: str,
        category: str,
        crawled_pages: List[Dict[str, Any]],
        existing_content: List[Dict[str, Any]],
        call_gemini_fn,
    ) -> Dict[str, Any]:
        """Discovers Top 20 non-duplicate ranking keywords + Backlink opportunities."""
        seed = (category or domain).split(",")[0].strip()
        trends = self._fetch_pytrends(seed)
        suggests = self._fetch_google_suggest([
            seed,
            f"best {seed}",
            f"free {seed} online",
            f"how to {seed}",
        ])
        serper_data = self._fetch_serper(seed)

        covered_titles = [
            f"{x.get('title', '')} | {x.get('target_keyword', '')}"
            for x in (existing_content or [])
        ][:40]
        internal_urls = [p.get("url") for p in (crawled_pages or []) if p.get("url")][:15]

        prompt = f"""
You are an elite SEO Keyword & Backlink Strategist.
Find the **Top 20 high-potential, low-to-medium competition, trending keywords** for this domain and category.
Strictly prioritize keywords with **Website Relevance Match > 80%** and **Low-to-Medium Keyword Difficulty (KD < 45)**.

Domain: {domain}
Category: {category}
Google Trends (pytrends) signals: {trends}
Google Live Autocomplete signals: {suggests}
Serper Data: {json.dumps(serper_data, ensure_ascii=False)[:1000]}
Available Internal Pages to Link Back To: {internal_urls}

STRICT RULE — NEVER duplicate or cannibalize these ALREADY COVERED pages/keywords:
{json.dumps(covered_titles, ensure_ascii=False)[:1500]}

Also provide **5 High-DA Backlink & Off-Page Growth Opportunities** specific to `{domain}` and `{category}` (e.g., directories, communities, listicles, guest posts, resource pages) with a ready outreach pitch.

Return ONLY valid JSON:
{{
  "domain": "{domain}",
  "category": "{category}",
  "top_20_keywords": [
    {{
      "rank": 1,
      "keyword": "exact long-tail keyword",
      "intent": "Informational/Commercial/Transactional",
      "search_volume": "High (5K+/mo) or Medium (1K-5K/mo) or Low (300-1K/mo)",
      "trend_growth": "+120% or +35%",
      "kd_score": 22,
      "difficulty": "Low/Medium",
      "relevance_match": 94,
      "trend_signal": "Rising/Evergreen",
      "target_internal_page": "best matching URL from Available Internal Pages",
      "suggested_blog_title": "High-CTR SEO Title",
      "lsi_keywords": ["lsi 1", "lsi 2", "lsi 3"]
    }}
  ],
  "backlink_opportunities": [
    {{
      "platform_or_site": "e.g. Product Hunt / CrazyGames / Niche Directory",
      "type": "Directory / Guest Post / Community / Resource Page",
      "why_valuable": "Short reason",
      "outreach_pitch": "Ready 2-sentence pitch or submission note"
    }}
  ]
}}
"""
        raw = call_gemini_fn(prompt)
        result = _extract_json(raw)

        # Ensure strict filtering against existing_content & prioritize relevance > 80% + low KD
        existing_blob = " ".join(covered_titles).lower()
        candidates = []
        for item in result.get("top_20_keywords", [])[:30]:
            kw_low = (item.get("keyword") or "").strip().lower()
            if not kw_low or kw_low in existing_blob:
                continue
            rel = int(item.get("relevance_match") or 85)
            kd = int(item.get("kd_score") or 28)
            item["relevance_match"] = rel
            item["kd_score"] = kd
            candidates.append(item)

        # Prefer >80% relevance match first, then lowest KD
        high_rel = [c for c in candidates if c["relevance_match"] >= 80]
        others = [c for c in candidates if c["relevance_match"] < 80]
        high_rel.sort(key=lambda x: (-x["relevance_match"], x["kd_score"]))
        others.sort(key=lambda x: (-x["relevance_match"], x["kd_score"]))
        filtered_20 = (high_rel + others)[:20]
        for idx, item in enumerate(filtered_20):
            item["rank"] = idx + 1

        payload = {
            "domain": domain,
            "category": category,
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "pytrends_signals": trends,
            "autocomplete_signals": suggests[:12],
            "top_20_keywords": filtered_20,
            "backlink_opportunities": result.get("backlink_opportunities", [])[:6],
        }
        with open(self.top20_file, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
        return payload
