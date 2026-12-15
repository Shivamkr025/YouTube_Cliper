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
import datetime
import logging
from typing import Dict, Any, List, Optional
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from src.keyword_researcher import KeywordResearcher

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
}


def _extract_json(raw: str) -> Any:
    text = (raw or "").strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence:
        text = fence.group(1).strip()
    # Extract outermost JSON object/array if extra prose exists
    first_obj = text.find("{")
    first_arr = text.find("[")
    starts = [i for i in (first_obj, first_arr) if i != -1]
    if starts:
        start = min(starts)
        end = max(text.rfind("}"), text.rfind("]"))
        if end > start:
            text = text[start:end + 1]
    # Remove trailing commas before } or ]
    text = re.sub(r",\s*([}\]])", r"\1", text)
    return json.loads(text)


def _slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return s[:70] or f"seo-post-{int(time.time())}"


def call_gemini_seo(prompt: str, json_mode: bool = True) -> str:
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
    cfg = {"response_mime_type": "application/json"} if json_mode else None
    for idx, key in enumerate(keys):
        client = genai.Client(api_key=key)
        for model_name in candidate_models:
            for attempt in range(2):
                try:
                    kwargs = {"model": model_name, "contents": prompt}
                    if cfg:
                        kwargs["config"] = cfg
                    resp = client.models.generate_content(**kwargs)
                    if resp.text:
                        return resp.text
                except Exception as e:
                    last_err = e
                    err_str = str(e)
                    logger.warning(f"SEO Gemini key #{idx + 1} model '{model_name}' (try {attempt + 1}) failed: {e}")
                    if ("503" in err_str or "429" in err_str) and attempt == 0:
                        time.sleep(1.5)
                        continue
                    break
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
    """Full-site + /sitemap.xml + /blog crawler, Weak Blog Detector & Top 20 Keyword Researcher."""

    def _parse_sitemap_urls(self, base_origin: str, domain: str) -> List[str]:
        urls: List[str] = []
        try:
            r = requests.get(f"{base_origin}/sitemap.xml", headers=HEADERS, timeout=8)
            if r.status_code == 200 and "<url" in r.text.lower():
                xsoup = BeautifulSoup(r.text, "xml")
                for loc in xsoup.find_all("loc"):
                    u = (loc.get_text() or "").strip()
                    if u and urlparse(u).netloc == domain:
                        urls.append(u)
        except Exception as e:
            logger.warning(f"Sitemap parse notice: {e}")
        return list(dict.fromkeys(urls))

    def crawl_site(self, website_url: str, max_pages: int = 15, output_dir: Optional[str] = None) -> Dict[str, Any]:
        url = website_url.strip()
        if not url.startswith("http"):
            url = "https://" + url

        parsed_root = urlparse(url)
        domain = parsed_root.netloc
        base_origin = f"{parsed_root.scheme}://{domain}"

        sitemap_urls = self._parse_sitemap_urls(base_origin, domain)
        # Prioritize homepage + /blog URLs from sitemap
        blog_urls = [u for u in sitemap_urls if "/blog" in u.lower() or "/post" in u.lower() or "/article" in u.lower()]
        other_urls = [u for u in sitemap_urls if u not in blog_urls]
        seed_queue = list(dict.fromkeys([url] + blog_urls[:10] + other_urls[:6]))

        visited = set()
        to_visit = list(seed_queue)
        pages_info: List[Dict[str, Any]] = []
        internal_links: List[str] = list(sitemap_urls[:30])

        while to_visit and len(visited) < max_pages:
            curr = to_visit.pop(0)
            if curr in visited:
                continue
            visited.add(curr)
            try:
                resp = requests.get(curr, headers=HEADERS, timeout=10, allow_redirects=True)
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
                has_faq_schema = "FAQPage" in resp.text
                body_text = soup.get_text(" ", strip=True)
                word_count = len(body_text.split())
                is_blog = any(seg in curr.lower() for seg in ["/blog", "/post", "/article", "/news", "/guide"])

                weakness_reasons = []
                if word_count < 500:
                    weakness_reasons.append(f"Thin content ({word_count} words < 500)")
                if not h1s:
                    weakness_reasons.append("Missing H1 heading")
                if not meta_desc:
                    weakness_reasons.append("Missing Meta Description")
                if is_blog and not has_faq_schema:
                    weakness_reasons.append("Blog missing FAQ JSON-LD Schema")

                pages_info.append({
                    "url": curr,
                    "title": title,
                    "target_keyword": (h1s[0] if h1s else title).lower()[:80],
                    "meta_description": meta_desc,
                    "h1": h1s,
                    "h2": h2s,
                    "word_count": word_count,
                    "total_images": len(imgs),
                    "missing_alt_images": missing_alt,
                    "has_canonical": bool(canonical and canonical.get("href")),
                    "has_faq_schema": has_faq_schema,
                    "is_blog_post": is_blog,
                    "weakness_reasons": weakness_reasons,
                    "is_weak": len(weakness_reasons) > 0,
                    "snippet": body_text[:600],
                })

                for a in soup.find_all("a", href=True):
                    full_href = urljoin(curr, a["href"]).split("#")[0]
                    p = urlparse(full_href)
                    if p.netloc == domain and p.scheme in ("http", "https"):
                        if full_href not in internal_links:
                            internal_links.append(full_href)
                        if full_href not in visited and full_href not in to_visit and len(to_visit) < 20:
                            to_visit.append(full_href)
            except Exception as e:
                logger.warning(f"Crawl notice for {curr}: {e}")

        has_robots = False
        has_sitemap = len(sitemap_urls) > 0
        try:
            has_robots = requests.get(f"{base_origin}/robots.txt", headers=HEADERS, timeout=6).status_code == 200
        except Exception:
            pass
        if not has_sitemap:
            try:
                has_sitemap = requests.get(f"{base_origin}/sitemap.xml", headers=HEADERS, timeout=6).status_code == 200
            except Exception:
                pass

        weak_pages = [p for p in pages_info if p.get("is_weak")]
        existing_blogs = [p for p in pages_info if p.get("is_blog_post")]

        if output_dir:
            os.makedirs(output_dir, exist_ok=True)
            with open(os.path.join(output_dir, "existing_content.json"), "w", encoding="utf-8") as f:
                json.dump({
                    "domain": domain,
                    "website_url": url,
                    "crawled_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "total_pages_crawled": len(pages_info),
                    "existing_blogs_count": len(existing_blogs),
                    "weak_pages_count": len(weak_pages),
                    "pages": pages_info,
                }, f, indent=2, ensure_ascii=False)

        return {
            "website_url": url,
            "domain": domain,
            "pages_crawled": len(pages_info),
            "existing_blogs_count": len(existing_blogs),
            "weak_pages": weak_pages,
            "pages": pages_info,
            "internal_links": internal_links[:30],
            "sitemap_urls_count": len(sitemap_urls),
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

    def _fetch_traffic_and_top_pages(
        self, website_url: str, domain: str, crawl: Dict[str, Any], niche: str
    ) -> Dict[str, Any]:
        """Fetches real GSC traffic if credentials exist, else falls back to Serper site: + Gemini estimator."""
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        gsc_creds = os.getenv("GSC_CREDENTIALS_FILE", "").strip() or os.path.join(base_dir, "gsc_service_account.json")
        if os.path.exists(gsc_creds):
            try:
                from google.oauth2 import service_account
                from googleapiclient.discovery import build
                creds = service_account.Credentials.from_service_account_file(
                    gsc_creds, scopes=["https://www.googleapis.com/auth/webmasters.readonly"]
                )
                service = build("searchconsole", "v1", credentials=creds, cache_discovery=False)
                end_d = datetime.date.today()
                start_d = end_d - datetime.timedelta(days=28)
                resp = service.searchanalytics().query(
                    siteUrl=website_url,
                    body={"startDate": str(start_d), "endDate": str(end_d), "dimensions": ["page"], "rowLimit": 10},
                ).execute()
                rows = resp.get("rows", [])
                if rows:
                    total_clicks = sum(int(r.get("clicks", 0)) for r in rows)
                    total_imp = sum(int(r.get("impressions", 0)) for r in rows)
                    avg_ctr = round((total_clicks / max(1, total_imp)) * 100, 2)
                    top_pages = [
                        {
                            "url": r["keys"][0],
                            "clicks": int(r.get("clicks", 0)),
                            "impressions": int(r.get("impressions", 0)),
                            "ctr": f"{round(r.get('ctr', 0) * 100, 2)}%",
                            "position": round(r.get("position", 0), 1),
                        }
                        for r in rows[:5]
                    ]
                    return {
                        "data_source": "Google Search Console (Live 28d)",
                        "total_clicks": str(total_clicks),
                        "impressions": str(total_imp),
                        "avg_ctr": f"{avg_ctr}%",
                        "top_traffic_pages": top_pages,
                        "top_ranking_blueprint": "Extracted from live top-performing GSC pages; use clear H2s, fast hooks, and deep internal links.",
                    }
            except Exception as e:
                logger.warning(f"GSC fallback notice: {e}")

        # Fallback: Serper site: search (if configured) + crawl estimator
        serper_site_hits: List[Dict[str, Any]] = []
        serper_key = os.getenv("SERPER_API_KEY", "").strip()
        if serper_key:
            try:
                r = requests.post(
                    "https://google.serper.dev/search",
                    headers={"X-API-KEY": serper_key, "Content-Type": "application/json"},
                    json={"q": f"site:{domain}", "num": 10},
                    timeout=10,
                )
                if r.status_code == 200:
                    serper_site_hits = [
                        {"url": x.get("link"), "title": x.get("title"), "snippet": x.get("snippet")}
                        for x in r.json().get("organic", [])[:6]
                    ]
            except Exception:
                pass

        pages_summary = serper_site_hits or [
            {"url": p["url"], "title": p["title"], "word_count": p["word_count"]}
            for p in crawl.get("pages", [])[:6]
        ]
        prompt = f"""
Estimate realistic SEO traffic metrics & extract the winning structure blueprint for `{domain}` ({niche}) based on these indexed/crawled pages:
{json.dumps(pages_summary, ensure_ascii=False)[:2000]}

Return ONLY valid JSON:
{{
  "total_clicks": "e.g. ~1.2K - 3.5K/mo (Est.)",
  "impressions": "e.g. ~28K - 60K/mo (Est.)",
  "avg_ctr": "e.g. 3.8%",
  "top_traffic_pages": [
    {{"url": "...", "title": "...", "est_role": "Main Traffic Driver / Tool Page"}}
  ],
  "top_ranking_blueprint": "2-sentence blueprint of winning tone, structure, and internal linking style to replicate in new blogs."
}}
"""
        try:
            est = _extract_json(call_gemini_seo(prompt))
            est["data_source"] = "Serper site: + AI Estimator" if serper_site_hits else "Public Crawl + AI Estimator (Add gsc_service_account.json for live GSC)"
            return est
        except Exception:
            return {
                "data_source": "Public Crawl Estimator",
                "total_clicks": "Est. (Connect GSC)",
                "impressions": "Est. (Connect GSC)",
                "avg_ctr": "3.5% (Est.)",
                "top_traffic_pages": pages_summary[:4],
                "top_ranking_blueprint": "Use crisp actionable headings, 3-4 deep internal links, and FAQ schema.",
            }

    def run_full_audit(self, website_url: str, niche: str = "", output_dir: Optional[str] = None) -> Dict[str, Any]:
        crawl = self.crawl_site(website_url, max_pages=15, output_dir=output_dir)
        main_page = crawl["pages"][0] if crawl["pages"] else {}
        inferred_niche = niche.strip() or main_page.get("title") or crawl["domain"]
        search_data = self._fetch_serper_or_suggest(inferred_niche)
        traffic_report = self._fetch_traffic_and_top_pages(crawl["website_url"], crawl["domain"], crawl, inferred_niche)

        prompt = f"""
You are a Senior Technical SEO & Growth Strategist.
Analyze this live crawled website data and return an actionable SEO Audit + Growth Plan.

Website URL: {crawl['website_url']}
User Category/Niche Hint: {niche or 'Auto-detect from crawl'}
Crawled Pages Summary: {json.dumps(crawl['pages'][:6], ensure_ascii=False)[:3500]}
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
  "people_also_ask": ["Question 1?", "Question 2?", "Question 3?", "Question 4?", "Question 5?"],
  "top_competitors": ["competitor1.com - why they rank", "competitor2.com - why they rank"],
  "growth_roadmap_7_days": ["Day 1-2: ...", "Day 3-4: ...", "Day 5-7: ..."]
}}
"""
        raw = call_gemini_seo(prompt)
        analysis = _extract_json(raw)

        # Step 2: Run Category & Domain Top 20 Keywords + Backlinks Researcher
        kw_dir = output_dir or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "workspace", "seo_output")
        researcher = KeywordResearcher(kw_dir)
        kw_payload = researcher.find_top_20_keywords(
            domain=crawl["domain"],
            category=inferred_niche,
            crawled_pages=crawl["pages"],
            existing_content=crawl["pages"],
            call_gemini_fn=call_gemini_seo,
        )
        analysis["long_tail_keywords"] = kw_payload.get("top_20_keywords", [])
        analysis["backlink_opportunities"] = kw_payload.get("backlink_opportunities", [])

        return {
            "crawl": crawl,
            "search_source": search_data.get("source"),
            "live_suggestions": search_data.get("suggestions", []),
            "traffic_report": traffic_report,
            "top_20_keywords": kw_payload.get("top_20_keywords", []),
            "backlink_opportunities": kw_payload.get("backlink_opportunities", []),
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
        current_year = datetime.datetime.now().year
        hist = self._load_history()
        past_titles = [h.get("title", "") for h in hist if h.get("website_url") == website_url][:15]
        # Prefer 3-4 deep internal links (sub-pages) over bare homepage
        all_links = list(dict.fromkeys(internal_links or [website_url]))
        deep_links = [u for u in all_links if urlparse(u).path not in ("", "/")]
        chosen_links = (deep_links[:4] if len(deep_links) >= 2 else all_links[:4])
        links_str = ", ".join(chosen_links)

        prompt = f"""
You are an elite human SEO Content Writer. Write a comprehensive, 1,500+ word, human-like SEO article for:
- Target Website: {website_url}
- Current Year: {current_year} (CRITICAL: Whenever mentioning a year, ALWAYS use {current_year} — NEVER write outdated years like 2024 or 2025!)
- Niche: {niche}
- Primary Keyword: {target_keyword}
- Tone: {tone}
- Deep Internal Links to naturally weave into the article (include 3-4 direct links): {links_str}
- Avoid repeating these previously covered titles: {past_titles}

STRICT QUALITY RULES:
1. Write at least 1,500 words in clean Markdown (`#`, `##`, `###`, bullet points, comparison table, pro tips, and natural CTAs linking to `{website_url}` and its deep pages).
2. ANTI-AI CLICHÉ FILTER: NEVER use robotic AI cliché words or phrases such as "landscape", "delve", "trip down memory lane", "unadulterated", or "tapestry". Write in crisp, direct, human-like prose.
3. MANDATORY FAQs: End with 4-5 real Google "People Also Ask" FAQs in `===FAQS_JSON===` so we can build valid `FAQPage` JSON-LD Schema.
4. Provide SEO `meta_title` (<60 chars), `meta_description` (<155 chars), `slug`, and 3 `image_alt_suggestions`.

Format your response using these EXACT section markers (no extra text before or after):

===META_JSON===
{{
  "title": "...",
  "slug": "...",
  "meta_title": "...",
  "meta_description": "...",
  "image_alt_suggestions": ["alt 1", "alt 2", "alt 3"]
}}
===ARTICLE_MARKDOWN===
(Write the full 1500+ word Markdown article here)
===FAQS_JSON===
[
  {{"question": "...", "answer": "..."}}
]
"""
        raw = call_gemini_seo(prompt, json_mode=False)
        data: Dict[str, Any] = {}
        if "===ARTICLE_MARKDOWN===" in raw:
            meta_part = raw.split("===META_JSON===")[-1].split("===ARTICLE_MARKDOWN===")[0].strip()
            rest = raw.split("===ARTICLE_MARKDOWN===")[1]
            if "===FAQS_JSON===" in rest:
                article_part, faqs_part = rest.split("===FAQS_JSON===", 1)
            else:
                article_part, faqs_part = rest, "[]"
            try:
                data = _extract_json(meta_part)
            except Exception:
                data = {"title": target_keyword, "meta_title": target_keyword[:60], "meta_description": ""}
            data["article_markdown"] = article_part.strip()
            try:
                data["faqs"] = _extract_json(faqs_part)
            except Exception:
                data["faqs"] = []
        else:
            try:
                data = _extract_json(raw)
            except Exception:
                # Fallback if Gemini returned plain Markdown directly
                first_h1 = next((ln.lstrip("# ").strip() for ln in raw.splitlines() if ln.strip().startswith("#")), target_keyword)
                data = {
                    "title": first_h1,
                    "slug": _slugify(first_h1),
                    "meta_title": first_h1[:60],
                    "meta_description": f"Complete guide on {target_keyword} at {website_url}."[:155],
                    "image_alt_suggestions": [target_keyword],
                    "article_markdown": raw.strip(),
                    "faqs": [],
                }

        slug = _slugify(data.get("slug") or data.get("title") or target_keyword)
        data["slug"] = slug

        # Anti-AI Cliche Filter scrub + Dynamic Year enforcement
        art_md = data.get("article_markdown") or ""
        cliche_replacements = [
            (r"\btrip down memory lane\b", "nostalgic look back"),
            (r"\bunadulterated\b", "pure"),
            (r"\btapestry\b", "mix"),
            (r"\bdelve\b", "explore"),
            (r"\blandscape\b", "space"),
        ]
        for pat, rep in cliche_replacements:
            art_md = re.sub(pat, rep, art_md, flags=re.IGNORECASE)
        data["article_markdown"] = art_md

        faqs = data.get("faqs") or []
        if not isinstance(faqs, list) or len(faqs) < 4:
            # Guarantee 4-5 real FAQs for valid FAQPage JSON-LD Schema
            faqs = [
                {"question": f"What is the best way to get started with {target_keyword} in {current_year}?", "answer": f"You can start immediately by visiting {website_url} where everything works directly in your browser with zero downloads."},
                {"question": f"Is {target_keyword} free and safe to use online?", "answer": f"Yes, {website_url} offers instant, browser-based access with no sign-up or risky file downloads required."},
                {"question": f"Can I access {target_keyword} on both mobile and desktop?", "answer": "Yes, modern browser experiences are responsive and run smoothly on phones, tablets, Chromebooks, and desktop PCs."},
                {"question": f"Why is {target_keyword} trending in {current_year}?", "answer": "Users prefer fast, zero-install experiences that deliver instant fun and value without heavy apps."},
            ]
            data["faqs"] = faqs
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

    def rewrite_weak_blog(
        self,
        weak_page: Dict[str, Any],
        website_url: str,
        niche: str,
        internal_links: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Rewrites and expands a thin/weak existing page into a 1,500+ word SEO article with FAQ Schema."""
        kw = weak_page.get("target_keyword") or weak_page.get("title") or niche
        return self.generate_blog_and_faq(
            website_url=website_url,
            niche=f"{niche} (Upgrading existing URL: {weak_page.get('url', website_url)} | Fixes needed: {', '.join(weak_page.get('weakness_reasons', []))})",
            target_keyword=kw,
            internal_links=internal_links,
        )

    def batch_write_top_20(
        self,
        website_url: str,
        niche: str,
        top_20_keywords: List[Dict[str, Any]],
        internal_links: Optional[List[str]] = None,
        limit: int = 3,
    ) -> List[Dict[str, Any]]:
        """Batch-writes 1,500+ word SEO articles for prioritized Top 20 keywords with rate-limit delays."""
        generated: List[Dict[str, Any]] = []
        for idx, kw_obj in enumerate((top_20_keywords or [])[:max(1, limit)]):
            kw = kw_obj.get("keyword") or ""
            if not kw:
                continue
            target_page = kw_obj.get("target_internal_page")
            links = ([target_page] if target_page else []) + (internal_links or [website_url])
            art = self.generate_blog_and_faq(
                website_url=website_url,
                niche=niche,
                target_keyword=kw,
                internal_links=links,
            )
            generated.append(art)
            if idx + 1 < limit:
                time.sleep(1.5)
        return generated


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


if __name__ == "__main__":
    import argparse
    from dotenv import load_dotenv

    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    load_dotenv(os.path.join(base_dir, ".env"))
    out_dir = os.path.join(base_dir, "workspace", "seo_output")

    parser = argparse.ArgumentParser(description="Universal AI SEO & Growth Engine CLI")
    parser.add_argument("--url", default="https://spendjoy.fun", help="Target website URL")
    parser.add_argument("--category", default="Mini Browser Gaming", help="Website category/niche")
    parser.add_argument("--audit-only", action="store_true", help="Run Step 1 + Step 2 (Audit + Top 20 Keywords)")
    parser.add_argument("--rewrite-weak", action="store_true", help="Rewrite weak existing pages")
    parser.add_argument("--batch-new", type=int, default=0, help="Write N new blogs from top_20_keywords.json")
    parser.add_argument("--full-run", action="store_true", help="Run full audit + weak rewrite + batch new")
    args = parser.parse_args()

    auditor = SiteAuditor()
    audit_res = auditor.run_full_audit(args.url, args.category, output_dir=out_dir)
    crawl = audit_res["crawl"]
    top20 = audit_res.get("top_20_keywords", [])
    print(f"AUDIT_OK: domain={crawl['domain']} pages={crawl['pages_crawled']} blogs={crawl['existing_blogs_count']} weak={len(crawl['weak_pages'])} top20={len(top20)} backlinks={len(audit_res.get('backlink_opportunities', []))}")
    for k in top20[:5]:
        print(f"  #{k.get('rank')} {k.get('keyword')} ({k.get('difficulty')})")

    if args.audit_only:
        raise SystemExit(0)

    engine = ContentEngine(out_dir)
    if args.rewrite_weak or args.full_run:
        for wp in crawl.get("weak_pages", [])[:2]:
            rewritten = engine.rewrite_weak_blog(wp, args.url, args.category, crawl.get("internal_links"))
            print("REWRITTEN:", rewritten["slug"], rewritten["word_count"])
    if args.batch_new > 0 or args.full_run:
        cnt = args.batch_new if args.batch_new > 0 else 2
        batch = engine.batch_write_top_20(args.url, args.category, top20, crawl.get("internal_links"), limit=cnt)
        for b in batch:
            print("BATCH_WRITTEN:", b["slug"], b["word_count"])
