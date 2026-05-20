import os
from datetime import datetime, timezone
from typing import Any, Dict, List
import logging
from urllib.parse import urlparse
import re
import json
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
import google.generativeai as genai
import requests

try:
    from dotenv import load_dotenv

    ENV_PATH = Path(__file__).with_name(".env")
    load_dotenv(dotenv_path=ENV_PATH, override=True)
except Exception:
    # dotenv is optional; fallback to process environment variables.
    pass

app = FastAPI(title="Trend-to-Script Automation Generator")
logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class LLMQuotaExceededError(Exception):
    pass


class LLMModelUnavailableError(Exception):
    pass


class LLMAuthError(Exception):
    pass

# Allow local web apps and Chrome extensions to call this API.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://localhost:5173",
        "http://localhost:8000",
    ],
    allow_origin_regex=r"chrome-extension://.*",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def get_apify_token() -> str:
    token = os.getenv("APIFY_TOKEN")
    if not token:
        raise HTTPException(status_code=500, detail="APIFY_TOKEN is missing.")
    return token


def configure_gemini() -> None:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise HTTPException(status_code=500, detail="GEMINI_API_KEY is missing.")
    genai.configure(api_key=api_key)


def list_generate_models() -> List[str]:
    available = []
    for model in genai.list_models():
        methods = getattr(model, "supported_generation_methods", []) or []
        if "generateContent" in methods:
            name = getattr(model, "name", "")
            cleaned = name.replace("models/", "")
            if cleaned:
                available.append(cleaned)
    return available


def get_gemini_model_candidates() -> List[str]:
    env_model = os.getenv("GEMINI_MODEL")

    preferred = [
        "gemini-2.5-flash",
        "gemini-2.5-flash-lite",
        "gemini-2.0-flash",
        "gemini-2.0-flash-lite",
        "gemini-1.5-flash",
        "gemini-1.5-pro",
    ]

    candidates = []
    if env_model:
        candidates.append(env_model)
    candidates.extend(preferred)

    try:
        for model_name in list_generate_models():
            candidates.append(model_name)
    except Exception:
        logger.exception("Unable to list Gemini models; using candidate fallback list.")

    deduped = []
    for name in candidates:
        n = str(name).strip()
        if n and n not in deduped:
            deduped.append(n)
    return deduped


def resolve_gemini_model_name() -> str:
    candidates = get_gemini_model_candidates()
    return candidates[0] if candidates else "gemini-2.0-flash"


class TrendRequest(BaseModel):
    niches: List[str] = Field(..., min_length=1, max_length=20)
    top_k: int = Field(default=3, ge=1, le=10)
    platform: str = Field(default="instagram")
    scrape_limit_per_niche: int = Field(default=25, ge=5, le=100)


def clean_niche(raw: str) -> str:
    return raw.strip().lstrip("#")


def to_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def first_present_int(item: Dict[str, Any], keys: List[str]) -> int:
    for key in keys:
        if item.get(key) is not None:
            return to_int(item.get(key))
    return 0


def virality_score(item: Dict[str, Any]) -> int:
    views = first_present_int(item, ["viewCount", "videoViewCount", "playCount", "view_count", "play_count"])
    likes = first_present_int(item, ["likesCount", "likeCount", "likes_count", "like_count"])
    comments = first_present_int(item, ["commentsCount", "commentCount", "comments_count", "comment_count"])
    shares = first_present_int(item, ["sharesCount", "shareCount", "shares_count", "share_count"])
    return views + (likes * 3) + (comments * 8) + (shares * 10)


def is_valid_instagram_url(url: str) -> bool:
    if not url:
        return False
    try:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"}:
            return False
        host = parsed.netloc.lower()
        if "instagram.com" not in host:
            return False
        return "/reel/" in parsed.path or "/p/" in parsed.path
    except Exception:
        return False


def is_reel_like_item(item: Dict[str, Any], url: str) -> bool:
    if not url:
        return False
    is_video = bool(item.get("is_video")) or bool(item.get("isVideo"))
    product_type = str(item.get("product_type") or item.get("productType") or "").lower()
    url_reel = "/reel/" in url
    return is_video or product_type == "clips" or url_reel


def extract_audio_name(item: Dict[str, Any]) -> str:
    music_info = item.get("musicInfo") or item.get("clips_music_attribution_info") or {}
    return (
        music_info.get("musicName")
        or music_info.get("song_name")
        or music_info.get("artist_name")
        or ""
    )


def build_hashtag_candidates(niche: str) -> List[str]:
    base = niche.strip().lower().lstrip("#")
    tokens = re.findall(r"[a-z0-9]+", base)
    candidates = []

    if base:
        candidates.append(re.sub(r"\s+", "", base))
    if tokens:
        candidates.append("".join(tokens))
        if len(tokens) > 1:
            candidates.append("_".join(tokens))
            candidates.extend(tokens[:2])

    # de-duplicate while preserving order
    out = []
    for candidate in candidates:
        c = candidate.strip("# ").strip()
        if c and c not in out:
            out.append(c)
    return out[:5]


def apify_error_message(resp: requests.Response) -> str:
    try:
        data = resp.json()
        err = data.get("error") or {}
        msg = err.get("message") or data.get("message") or str(data)
    except Exception:
        msg = resp.text[:400]
    return f"HTTP {resp.status_code}: {msg}"


def start_apify_run(
    run_url: str, apify_token: str, run_input: Dict[str, Any], timeout_sec: int = 180
) -> Dict[str, Any]:
    resp = requests.post(
        run_url,
        params={"token": apify_token, "waitForFinish": 180},
        json=run_input,
        timeout=timeout_sec,
    )
    if not resp.ok:
        raise RuntimeError(apify_error_message(resp))
    return resp.json().get("data", {})


def scrape_trends_for_niche(apify_token: str, niche: str, limit: int) -> List[Dict[str, Any]]:
    actor_id = os.getenv("APIFY_ACTOR_ID", "apify/instagram-hashtag-scraper")
    hashtag_candidates = build_hashtag_candidates(niche)
    if not hashtag_candidates:
        return []

    actor_path = actor_id.replace("/", "~")
    run_url = f"https://api.apify.com/v2/acts/{actor_path}/runs"

    # Some actor versions reject certain keys; try robust fallbacks.
    input_variants = [
        {"hashtags": [hashtag_candidates[0]], "resultsType": "reels", "resultsLimit": limit},
        {"hashtags": [hashtag_candidates[0]], "resultsLimit": limit},
        {"hashtags": [hashtag_candidates[0]], "maxItems": limit},
        {"hashtags": [hashtag_candidates[0]]},
    ]

    if len(hashtag_candidates) > 1:
        input_variants.extend(
            [
                {"hashtags": hashtag_candidates[:2], "resultsLimit": limit},
                {"hashtags": hashtag_candidates[:2]},
            ]
        )

    run_data = {}
    run_errors: List[str] = []
    try:
        for run_input in input_variants:
            try:
                run_data = start_apify_run(run_url=run_url, apify_token=apify_token, run_input=run_input)
                break
            except Exception as run_exc:
                run_errors.append(str(run_exc))
                continue
        if not run_data:
            detail = run_errors[-1] if run_errors else "Unknown actor input error."
            raise RuntimeError(detail)
    except Exception as exc:
        logger.exception("Apify run failed for niche '%s'", niche)
        raise HTTPException(
            status_code=502,
            detail=f"Apify actor failed for niche '{niche}'. Tried multiple input formats. Last error: {exc}",
        )

    dataset_id = run_data.get("defaultDatasetId")
    if not dataset_id:
        return []

    collected = []
    try:
        dataset_url = f"https://api.apify.com/v2/datasets/{dataset_id}/items"
        items_resp = requests.get(
            dataset_url,
            params={"token": apify_token, "clean": "true", "format": "json", "limit": limit},
            timeout=120,
        )
        items_resp.raise_for_status()
        items = items_resp.json()
        if not isinstance(items, list):
            items = []

        for item in items:
            # Skip fallback/error dataset records that are not real posts.
            if item.get("status") and item.get("message"):
                continue

            url = item.get("url") or item.get("postUrl") or ""
            if not is_valid_instagram_url(url):
                continue
            if not is_reel_like_item(item, url):
                continue

            views = first_present_int(item, ["viewCount", "videoViewCount", "playCount", "view_count", "play_count"])
            likes = first_present_int(item, ["likesCount", "likeCount", "likes_count", "like_count"])
            comments = first_present_int(item, ["commentsCount", "commentCount", "comments_count", "comment_count"])
            shares = first_present_int(item, ["sharesCount", "shareCount", "shares_count", "share_count"])

            collected.append(
                {
                    "url": url,
                    "caption": item.get("caption"),
                    "audio": extract_audio_name(item) or None,
                    "views": views,
                    "likes": likes,
                    "comments": comments,
                    "shares": shares,
                    "virality_score": virality_score(item),
                }
            )
    except Exception as exc:
        logger.exception("Failed reading dataset for niche '%s'", niche)
        raise HTTPException(status_code=502, detail=f"Failed reading Apify dataset for niche '{niche}': {exc}")
    return collected


def generate_scripts(niche: str, top_trends: List[Dict[str, Any]], top_k: int) -> str:
    prompt = f"""
You are a short-form content strategist.

Niche: {niche}
Top {top_k} ranked trends: {top_trends}

Return STRICT JSON with this shape:
{{
  "niche": "{niche}",
  "trend_scripts": [
    {{
      "rank": 1,
      "source_url": "...",
      "why_it_worked": "...",
      "hook": "...",
      "script": "...",
      "visual_broll_instructions": ["...", "..."],
      "caption_prompt": "..."
    }}
  ]
}}
"""
    configure_gemini()
    last_error = ""
    tried = []

    for model_name in get_gemini_model_candidates():
        tried.append(model_name)
        try:
            model = genai.GenerativeModel(model_name)
            response = model.generate_content(prompt)
            return response.text or ""
        except Exception as exc:
            msg = str(exc)
            lowered = msg.lower()
            if "api_key_invalid" in lowered or "api key expired" in lowered or "invalid api key" in lowered:
                raise LLMAuthError(msg)
            if "quota" in lowered or "429" in lowered or "rate limit" in lowered or "resource_exhausted" in lowered:
                raise LLMQuotaExceededError(msg)
            if "not found" in lowered or "404" in lowered or "not supported for generatecontent" in lowered:
                last_error = msg
                continue
            last_error = msg
            break

    if last_error:
        short_msg = last_error.split("\n")[0][:240]
        raise LLMModelUnavailableError(f"Tried models {tried[:6]}. Last error: {short_msg}")
    raise LLMModelUnavailableError("No Gemini model candidates available for generateContent.")


@app.get("/health")
async def health() -> Dict[str, Any]:
    missing = []
    if not os.getenv("APIFY_TOKEN"):
        missing.append("APIFY_TOKEN")
    if not os.getenv("GEMINI_API_KEY"):
        missing.append("GEMINI_API_KEY")

    return {
        "ok": len(missing) == 0,
        "missing_env": missing,
        "apify_actor_id": os.getenv("APIFY_ACTOR_ID", "apify/instagram-hashtag-scraper"),
        "gemini_model": resolve_gemini_model_name(),
        "gemini_candidates": get_gemini_model_candidates()[:8],
        "message": "API is running. Configure missing env vars to enable generation."
        if missing
        else "API is running.",
    }


@app.post("/generate-trends")
async def generate_trends(payload: TrendRequest) -> Dict[str, Any]:
    if payload.platform.lower() != "instagram":
        raise HTTPException(status_code=400, detail="Only 'instagram' is supported right now.")

    cleaned_niches = [clean_niche(n) for n in payload.niches if clean_niche(n)]
    if not cleaned_niches:
        raise HTTPException(status_code=400, detail="Please provide at least one valid niche.")

    apify_token = get_apify_token()

    results = []
    for niche in cleaned_niches:
        trends = scrape_trends_for_niche(
            apify_token=apify_token,
            niche=niche,
            limit=payload.scrape_limit_per_niche,
        )
        ranked = sorted(trends, key=lambda x: (x["views"], x["virality_score"]), reverse=True)
        top_ranked = ranked[: payload.top_k]
        if not top_ranked:
            scripts = (
                '{"niche":"'
                + niche
                + '","trend_scripts":[],"note":"No valid reel trends were found for this niche right now. Try another niche."}'
            )
        else:
            try:
                scripts = generate_scripts(niche=niche, top_trends=top_ranked, top_k=payload.top_k)
            except LLMQuotaExceededError:
                scripts = json.dumps(
                    {
                        "niche": niche,
                        "trend_scripts": [],
                        "note": (
                            "Trends were found, but script generation is temporarily unavailable due to "
                            "Gemini quota limits. Please retry after quota reset or upgrade billing."
                        ),
                    }
                )
            except LLMModelUnavailableError as model_exc:
                scripts = json.dumps(
                    {
                        "niche": niche,
                        "trend_scripts": [],
                        "note": (
                            "Trends were found, but script generation is unavailable with current Gemini model access. "
                            f"{model_exc}"
                        ),
                    }
                )
            except LLMAuthError:
                scripts = json.dumps(
                    {
                        "niche": niche,
                        "trend_scripts": [],
                        "note": (
                            "Trends were found, but Gemini authentication failed (API_KEY_INVALID). "
                            "Please replace GEMINI_API_KEY in your .env and restart the backend."
                        ),
                    }
                )

        results.append(
            {
                "niche": niche,
                "matched_trends_count": len(ranked),
                "top_trends": top_ranked,
                "scripts": scripts,
            }
        )

    return {
        "requested_niches": cleaned_niches,
        "top_k": payload.top_k,
        "platform": payload.platform,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "results": results,
    }
