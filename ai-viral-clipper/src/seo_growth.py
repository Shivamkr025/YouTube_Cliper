"""
Universal Multi-Site Autonomous AI Growth & SEO System
Modules:
1. SiteAuditor: Crawls any website URL + Serper/Google Suggest + Gemini 3.5 SEO audit, keywords & PAA.
2. ContentEngine: Generates 1,500+ word SEO articles + valid FAQPage JSON-LD schema + history dedup.
3. MultiCMSPublisher: Webhook / Next.js API, WordPress REST API, Local Markdown/HTML export + IndexNow ping.
4. DistributionAgent: X Thread, LinkedIn Post, AI Shorts Script + Reddit Community Scout (public JSON).
5. SitesManager: Multi-website configuration stored in sites_config.json.
"""

import os
import re
import json
import time
import logging
from typing import Dict, Any, List, Optional
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
}


def _extract_json(raw: str) -> Any:
    text = (raw or "").strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence:
        text = fence.group(1).strip()
    return json.loads(text)


def _slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return s[:70] or f"seo-post-{int(time.time())}"


def call_gemini_seo(prompt: str) -> str:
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
                resp = client.models.generate_content(model=model_name, contents=prompt)
                if resp.text:
                    return resp.text
            except Exception as e:
                last_err = e
                logger.warning(f"SEO Gemini key #{idx + 1} model '{model_name}' failed: {e}")
    raise RuntimeError(f"Gemini API error: {last_err}")


class SitesManager:
    def __init__(self, config_path: str):
        self.config_path = os.path.abspath(config_path)
        self._ensure_default()

    def _ensure_default(self):
        if not os.path.exists(self.config_path):
            default_data = {
                "sites": [
                    {
                        "id": "spendjoy",
                        "name": "SpendJoy",
                        "url": "https://spendjoy.fun",
                        "niche": "Gaming, Interactive Fun & Mini-Games",
                        "target_audience": "Casual gamers, Gen-Z & puzzle lovers",
                        "tone": "Fun, energetic, helpful",
                        "publish_method": "local",
                        "webhook_url": "",
                    }
                ]
            }
            os.makedirs(os.path.dirname(self.config_path), exist_ok=True)
            with open(self.config_path, "w", encoding="utf-8") as f:
                json.dump(default_data, f, indent=2)

    def list_sites(self) -> List[Dict[str, Any]]:
        try:
            with open(self.config_path, "r", encoding="utf-8") as f:
                return json.load(f).get("sites", [])
        except Exception:
            return []

    def save_site(self, site: Dict[str, Any]) -> Dict[str, Any]:
        sites = self.list_sites()
        site_id = site.get("id") or _slugify(site.get("name") or site.get("url") or "site")
        site["id"] = site_id
        sites = [s for s in sites if s.get("id") != site_id]
        sites.insert(0, site)
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump({"sites": sites}, f, indent=2)
        return site

    def delete_site(self, site_id: str) -> bool:
        sites = self.list_sites()
        new_sites = [s for s in sites if s.get("id") != site_id]
        if len(new_sites) == len(sites):
            return False
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump({"sites": new_sites}, f, indent=2)
        return True


class SiteAuditor:
    """Crawls any website URL + fetches live autocomplete/Serper data + Gemini SEO analysis."""

    def crawl_site(self, website_url: str, max_pages: int = 5) -> Dict[str, Any]:
        url = website_url.strip()
        if not url.startswith("http"):
            url = "https://" + url

        parsed_root = urlparse(url)
        domain = parsed_root.netloc
        visited = set()
        to_visit = [url]
        pages_info: List[Dict[str, Any]] = []
        internal_links: List[str] = []

        while to_visit and len(visited) < max_pages:
            curr = to_visit.pop(0)
            if curr in visited:
                continue
            visited.add(curr)
            try:
                resp = requests.get(curr, headers=HEADERS, timeout=12, allow_redirects=True)
                if resp.status_code >= 400 or "text/html" not in resp.headers.get("Content-Type", ""):
                    continue
                soup = BeautifulSoup(resp.text, "html.parser")
                title = soup.title.string.strip() if soup.title and soup.title.string else ""
                meta_desc_tag = soup.find("meta", attrs={"name": re.compile("^description$", re.I)})
                meta_desc = (meta_desc_tag.get("content") or "").strip() if meta_desc_tag else ""
                h1s = [h.get_text(" ", strip=True) for h in soup.find_all("h1")]
                h2s = [h.get_text(" ", strip=True) for h in soup.find_all("h2")][:8]
                imgs = soup.find_all("img")
                missing_alt = sum(1 for im in imgs if not (im.get("alt") or "").strip())
                canonical = soup.find("link", attrs={"rel": "canonical"})
                body_text = soup.get_text(" ", strip=True)
                word_count = len(body_text.split())

                pages_info.append({
                    "url": curr,
                    "title": title,
                    "meta_description": meta_desc,
                    "h1": h1s,
                    "h2": h2s,
                    "word_count": word_count,
                    "total_images": len(imgs),
                    "missing_alt_images": missing_alt,
                    "has_canonical": bool(canonical and canonical.get("href")),
                    "snippet": body_text[:600],
                })

                for a in soup.find_all("a", href=True):
                    full_href = urljoin(curr, a["href"]).split("#")[0]
                    p = urlparse(full_href)
                    if p.netloc == domain and p.scheme in ("http", "https"):
                        if full_href not in internal_links:
                            internal_links.append(full_href)
                        if full_href not in visited and full_href not in to_visit and len(to_visit) < 10:
                            to_visit.append(full_href)
            except Exception as e:
                logger.warning(f"Crawl notice for {curr}: {e}")

        # Check robots.txt & sitemap.xml
        base_origin = f"{parsed_root.scheme}://{domain}"
        has_robots = False
        has_sitemap = False
        try:
            has_robots = requests.get(f"{base_origin}/robots.txt", headers=HEADERS, timeout=6).status_code == 200
        except Exception:
            pass
        try:
            has_sitemap = requests.get(f"{base_origin}/sitemap.xml", headers=HEADERS, timeout=6).status_code == 200
        except Exception:
            pass

        return {
            "website_url": url,
            "domain": domain,
            "pages_crawled": len(pages_info),
            "pages": pages_info,
            "internal_links": internal_links[:25],
            "has_robots_txt": has_robots,
            "has_sitemap_xml": has_sitemap,
        }

    def _fetch_serper_or_suggest(self, niche_query: str) -> Dict[str, Any]:
        serper_key = os.getenv("SERPER_API_KEY", "").strip()
        if serper_key:
            try:
                r = requests.post(
                    "https://google.serper.dev/search",
                    headers={"X-API-KEY": serper_key, "Content-Type": "application/json"},
                    json={"q": niche_query, "num": 8},
                    timeout=12,
                )
                if r.status_code == 200:
                    d = r.json()
                    return {
                        "source": "serper",
                        "competitors": [
                            {"title": x.get("title"), "link": x.get("link"), "snippet": x.get("snippet")}
                            for x in d.get("organic", [])[:5]
                        ],
                        "paa": [x.get("question") for x in d.get("peopleAlsoAsk", []) if x.get("question")],
                    }
            except Exception as e:
                logger.warning(f"Serper notice: {e}")

        # Free Google Autocomplete fallback (zero API key required)
        suggestions: List[str] = []
        try:
            r = requests.get(
                "https://suggestqueries.google.com/complete/search",
                params={"client": "firefox", "q": niche_query},
                timeout=8,
            )
            if r.status_code == 200:
                arr = r.json()
                if isinstance(arr, list) and len(arr) > 1 and isinstance(arr[1], list):
                    suggestions = [str(s) for s in arr[1][:8]]
        except Exception:
            pass
        return {"source": "google_suggest_gemini", "competitors": [], "paa": [], "suggestions": suggestions}

    def run_full_audit(self, website_url: str, niche: str = "") -> Dict[str, Any]:
        crawl = self.crawl_site(website_url, max_pages=5)
        main_page = crawl["pages"][0] if crawl["pages"] else {}
        inferred_niche = niche.strip() or main_page.get("title") or crawl["domain"]
        search_data = self._fetch_serper_or_suggest(inferred_niche)

        prompt = f"""
You are a Senior Technical SEO & Growth Strategist.
Analyze this live crawled website data and return an actionable SEO Audit + Keyword & Growth Plan.

Website URL: {crawl['website_url']}
User Niche Hint: {niche or 'Auto-detect from crawl'}
Crawled Pages Summary: {json.dumps(crawl['pages'], ensure_ascii=False)[:3500]}
Robots.txt exists: {crawl['has_robots_txt']} | Sitemap.xml exists: {crawl['has_sitemap_xml']}
Live Search / Suggest Data: {json.dumps(search_data, ensure_ascii=False)[:1200]}

Return ONLY valid JSON with these exact keys:
{{
  "seo_score": 72,
  "detected_niche": "Concise niche description",
  "site_summary": "2-sentence summary of what the site offers",
  "critical_issues": [
    {{"issue": "...", "impact": "High/Medium", "fix": "Exact actionable fix"}}
  ],
  "long_tail_keywords": [
    {{"keyword": "...", "intent": "Informational/Commercial", "difficulty": "Low/Medium", "blog_idea": "..."}}
  ],
  "people_also_ask": ["Question 1?", "Question 2?", "Question 3?", "Question 4?", "Question 5?"],
  "top_competitors": ["competitor1.com - why they rank", "competitor2.com - why they rank"],
  "growth_roadmap_7_days": ["Day 1-2: ...", "Day 3-4: ...", "Day 5-7: ..."]
}}
"""
        raw = call_gemini_seo(prompt)
        analysis = _extract_json(raw)
        return {
            "crawl": crawl,
            "search_source": search_data.get("source"),
            "live_suggestions": search_data.get("suggestions", []),
            "analysis": analysis,
        }


class ContentEngine:
    """Generates 1,500+ word SEO articles + valid FAQPage JSON-LD schema with history deduplication."""

    def __init__(self, output_dir: str):
        self.output_dir = os.path.abspath(output_dir)
        os.makedirs(self.output_dir, exist_ok=True)
        self.history_file = os.path.join(self.output_dir, "history.json")

    def _load_history(self) -> List[Dict[str, Any]]:
        if os.path.exists(self.history_file):
            try:
                with open(self.history_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return []

    def _append_history(self, item: Dict[str, Any]):
        hist = self._load_history()
        hist.insert(0, item)
        with open(self.history_file, "w", encoding="utf-8") as f:
            json.dump(hist[:200], f, indent=2, ensure_ascii=False)

    def generate_blog_and_faq(
        self,
        website_url: str,
        niche: str,
        target_keyword: str,
        tone: str = "Fun, helpful, authoritative",
        internal_links: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        hist = self._load_history()
        past_titles = [h.get("title", "") for h in hist if h.get("website_url") == website_url][:15]
        links_str = ", ".join((internal_links or [website_url])[:6])

        prompt = f"""
You are an elite SEO Content Writer. Write a comprehensive, 1,500+ word, human-like SEO article for:
- Target Website: {website_url}
- Niche: {niche}
- Primary Keyword: {target_keyword}
- Tone: {tone}
- Internal Links to naturally weave into the article: {links_str}
- Avoid repeating these previously covered titles: {past_titles}

Requirements:
1. Write at least 1,500 words in clean Markdown (`#`, `##`, `###`, bullet points, comparison table, pro tips, and natural CTA linking to `{website_url}`).
2. Include 5 high-value FAQs at the end AND output them separately so we can build valid `FAQPage` JSON-LD Schema.
3. Provide SEO `meta_title` (<= 60 chars), `meta_description` (<= 155 chars), `slug`, and 3 `image_alt_suggestions`.

Return ONLY valid JSON:
{{
  "title": "...",
  "slug": "...",
  "meta_title": "...",
  "meta_description": "...",
  "image_alt_suggestions": ["alt 1", "alt 2", "alt 3"],
  "article_markdown": "... full 1500+ word markdown article ...",
  "faqs": [
    {{"question": "...", "answer": "..."}}
  ]
}}
"""
        raw = call_gemini_seo(prompt)
        data = _extract_json(raw)
        slug = _slugify(data.get("slug") or data.get("title") or target_keyword)
        data["slug"] = slug

        faqs = data.get("faqs", [])
        faq_schema = {
            "@context": "https://schema.org",
            "@type": "FAQPage",
            "mainEntity": [
                {
                    "@type": "Question",
                    "name": fq.get("question", ""),
                    "acceptedAnswer": {"@type": "Answer", "text": fq.get("answer", "")},
                }
                for fq in faqs
                if fq.get("question") and fq.get("answer")
            ],
        }
        faq_script_tag = (
            '<script type="application/ld+json">\n'
            + json.dumps(faq_schema, indent=2, ensure_ascii=False)
            + "\n</script>"
        )
        data["faq_schema"] = faq_schema
        data["faq_script_tag"] = faq_script_tag
        data["word_count"] = len((data.get("article_markdown") or "").split())

        # Save to output_dir
        md_path = os.path.join(self.output_dir, f"{slug}.md")
        json_path = os.path.join(self.output_dir, f"{slug}.json")
        with open(md_path, "w", encoding="utf-8") as f:
            f.write(f"<!-- Meta Title: {data.get('meta_title', '')} -->\n")
            f.write(f"<!-- Meta Description: {data.get('meta_description', '')} -->\n\n")
            f.write(data.get("article_markdown", ""))
            f.write("\n\n" + faq_script_tag + "\n")
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

        data["saved_md_path"] = md_path
        data["saved_json_path"] = json_path

        self._append_history({
            "website_url": website_url,
            "slug": slug,
            "title": data.get("title", target_keyword),
            "keyword": target_keyword,
            "word_count": data["word_count"],
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        })
        return data


class MultiCMSPublisher:
    """Publishes articles to Webhook/Next.js, WordPress REST API, or Local Export + IndexNow."""

    def publish(
        self,
        article_data: Dict[str, Any],
        website_url: str,
        method: str = "local",
        webhook_url: str = "",
    ) -> Dict[str, Any]:
        slug = article_data.get("slug", "post")
        target_page_url = urljoin(website_url.rstrip("/") + "/", f"blog/{slug}")
        result: Dict[str, Any] = {"method": method, "published_url": target_page_url}

        if method == "webhook" and webhook_url:
            r = requests.post(
                webhook_url,
                json={
                    "title": article_data.get("title"),
                    "slug": slug,
                    "meta_title": article_data.get("meta_title"),
                    "meta_description": article_data.get("meta_description"),
                    "content_markdown": article_data.get("article_markdown"),
                    "faq_schema": article_data.get("faq_schema"),
                },
                timeout=20,
            )
            r.raise_for_status()
            result["webhook_status"] = r.status_code
        elif method == "wordpress":
            wp_url = os.getenv("WP_URL", "").strip().rstrip("/")
            wp_user = os.getenv("WP_USER", "").strip()
            wp_pass = os.getenv("WP_APP_PASSWORD", "").strip()
            if not (wp_url and wp_user and wp_pass):
                raise RuntimeError("WordPress credentials (WP_URL, WP_USER, WP_APP_PASSWORD) missing in .env")
            r = requests.post(
                f"{wp_url}/wp-json/wp/v2/posts",
                auth=(wp_user, wp_pass),
                json={
                    "title": article_data.get("title"),
                    "slug": slug,
                    "content": article_data.get("article_markdown", "") + "\n\n" + article_data.get("faq_script_tag", ""),
                    "status": "draft",
                },
                timeout=20,
            )
            r.raise_for_status()
            wp_resp = r.json()
            result["published_url"] = wp_resp.get("link", target_page_url)
            result["wp_post_id"] = wp_resp.get("id")

        # Ping IndexNow (best-effort)
        indexnow_key = os.getenv("INDEXNOW_KEY", "").strip()
        if indexnow_key:
            try:
                host = urlparse(website_url).netloc
                in_resp = requests.post(
                    "https://api.indexnow.org/indexnow",
                    json={
                        "host": host,
                        "key": indexnow_key,
                        "urlList": [result["published_url"]],
                    },
                    timeout=10,
                )
                result["indexnow_status"] = in_resp.status_code
            except Exception as e:
                result["indexnow_notice"] = str(e)
        else:
            result["indexnow_notice"] = "Saved locally. Add INDEXNOW_KEY in .env to auto-ping Bing/Yandex."

        return result


class DistributionAgent:
    """Repurposes content into X Thread, LinkedIn Post, AI Shorts Script, and scouts Reddit threads."""

    def generate_social_kit(
        self, website_url: str, niche: str, title: str, summary: str = ""
    ) -> Dict[str, Any]:
        prompt = f"""
Repurpose this website/article into a high-engagement omnichannel growth kit:
- Website: {website_url}
- Niche: {niche}
- Topic/Title: {title}
- Summary: {summary[:800]}

Return ONLY valid JSON:
{{
  "x_thread": [
    "1/ Hook tweet...",
    "2/ Value point...",
    "3/ Value point...",
    "4/ Value point...",
    "5/ CTA with {website_url}"
  ],
  "linkedin_post": "Full engaging LinkedIn post with line breaks and hashtags...",
  "short_video_script": {{
    "mode": "story",
    "title": "Catchy Short Title #Shorts",
    "description": "Short description with {website_url} #Shorts",
    "tags": ["Shorts", "Tips"],
    "bgm_mood": "viral",
    "scenes": [
      {{
        "narration": "3-second scroll stopping hook...",
        "prop_keyword": "rocket",
        "character_mood": "excited",
        "bg_theme": "cosmic_purple",
        "highlight_word": "STOP SCROLLING"
      }},
      {{
        "narration": "Key insight 1...",
        "prop_keyword": "lightbulb",
        "character_mood": "curious",
        "bg_theme": "cyber_navy",
        "highlight_word": "PRO TIP"
      }},
      {{
        "narration": "Try it now on {website_url}!",
        "prop_keyword": "trophy",
        "character_mood": "happy",
        "bg_theme": "emerald_deep",
        "highlight_word": "LINK IN BIO"
      }}
    ]
  }}
}}
"""
        raw = call_gemini_seo(prompt)
        return _extract_json(raw)

    def scout_reddit_threads(self, website_url: str, niche: str, query: str) -> List[Dict[str, Any]]:
        """Finds live Reddit discussions via public JSON search & drafts helpful non-spammy replies."""
        q = (query or niche).strip()
        threads: List[Dict[str, Any]] = []
        try:
            r = requests.get(
                "https://www.reddit.com/search.json",
                params={"q": q, "sort": "relevance", "t": "month", "limit": 6},
                headers={"User-Agent": "ViralClipSEOBot/1.0 (community-research)"},
                timeout=12,
            )
            if r.status_code == 200:
                children = r.json().get("data", {}).get("children", [])
                for ch in children[:5]:
                    d = ch.get("data", {})
                    threads.append({
                        "title": d.get("title", ""),
                        "subreddit": d.get("subreddit_name_prefixed", ""),
                        "url": "https://www.reddit.com" + d.get("permalink", ""),
                        "score": d.get("score", 0),
                        "num_comments": d.get("num_comments", 0),
                        "selftext": (d.get("selftext") or "")[:300],
                    })
        except Exception as e:
            logger.warning(f"Reddit public search notice: {e}")

        if not threads:
            return []

        prompt = f"""
You are a helpful community member. Draft genuine, non-spammy, value-first Reddit replies for these real threads.
Only mention {website_url} naturally at the end as an optional helpful resource if it fits!

Threads: {json.dumps(threads, ensure_ascii=False)}

Return ONLY a JSON array of objects matching each thread in order:
[
  {{
    "title": "...",
    "draft_reply": "Helpful 2-4 sentence reply..."
  }}
]
"""
        try:
            raw = call_gemini_seo(prompt)
            drafts = _extract_json(raw)
            for idx, th in enumerate(threads):
                if idx < len(drafts):
                    th["draft_reply"] = drafts[idx].get("draft_reply", "")
        except Exception as e:
            logger.warning(f"Reddit draft generation notice: {e}")
        return threads
