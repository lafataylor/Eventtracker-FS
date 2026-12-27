from collections import defaultdict
import subprocess
import requests
import time
from datetime import datetime, timedelta, timezone as datetime_timezone
import json
import re
import os
import math
import shutil
import base64
import threading
from django.conf import settings
from django.utils import timezone

from .constants import *
from .exceptions import *

from apify_client import ApifyClient
from PIL import Image
from io import BytesIO
import imageio

from openai import OpenAI

from celery import shared_task
from tenacity import retry, stop_after_attempt, wait_fixed
from concurrent.futures import ThreadPoolExecutor, as_completed

from .models import *
from event.models import Event, BlacklistedLink

from fuzzywuzzy import fuzz

import traceback

import logging
logger = logging.getLogger('django')

# High-visibility log tag for the Instagram stories code path (separate Apify run).
STORY_SCRAPER_LOG_TAG = "[INSTAGRAM_STORIES]"

# Apify input for the stories/reels actor call in fetch_story_image_objects.
# onlyPostsNewerThan is applied by apify/instagram-scraper before it fetches,
# so old reels are never downloaded. The official input schema accepts
# YYYY-MM-DD, ISO timestamps, or a relative duration matching
# r"(\d+)\s*(minute|hour|day|week|month|year)s?" (UTC). "stories" is
# deprecated and now returns reels; the value is left unchanged so this
# change is only the recency window and a results cap.
APIFY_REELS_NEWER_THAN = "7 days"
APIFY_REELS_RESULTS_LIMIT = 30


def scrape_flags_for_accounts(account_names):
    """Return {username: (track_feed, track_stories)} from Account rows.

    Replaces STORIES_SUBSET_ACCOUNTS / STORIES_SCRAPE_MODE. Unknown handles
    default to feed on / stories off. Duplicate city rows OR their flags.
    """
    from .track_flags import effective_track_feed, effective_track_stories

    names = list(account_names)
    flags = {name: (True, False) for name in names}
    if not names:
        return flags

    rows = Account.objects.filter(user__in=names)
    by_user = defaultdict(list)
    for row in rows:
        by_user[row.user].append(row)

    for name in names:
        live = by_user.get(name) or []
        if not live:
            continue
        flags[name] = (
            any(effective_track_feed(a.track_feed) for a in live),
            any(effective_track_stories(a.track_stories) for a in live),
        )
    return flags


def _story_log_banner(account, title, extra_lines=None):
    """Multi-line INFO banner so story scraping is easy to spot in logs."""
    bar = "=" * 78
    lines = extra_lines or []
    logger.info(bar)
    logger.info("%s %s | account=%r", STORY_SCRAPER_LOG_TAG, title, account)
    for line in lines:
        logger.info("%s   %s", STORY_SCRAPER_LOG_TAG, line)
    logger.info(bar)


from django.conf import settings
from dotenv import load_dotenv

# Load environment variables from .env.local
load_dotenv(dotenv_path=os.path.join(settings.BASE_DIR, '.env.local'))

client = OpenAI()

# Ticket 2: parse the post identity out of the per-image key so the batch
# path can upsert. post_ingest deliberately imports nothing from scraper.
from .post_ingest import accept_hosted_url, split_child_shortcode

def check_for_prerequisites():
    prerequisites = ["instatouch"]
    try:
        for prerequisite in prerequisites:
            subprocess.call([prerequisite],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.STDOUT)
    except FileNotFoundError:
        return False
    return True


def get_number_of_posts_downloaded(file_path):
    try:
        with open(file_path, "r") as downloaded_posts_file:
            download_posts_data = json.loads(downloaded_posts_file.read())
            return len(download_posts_data)
    except:
        return 0


def get_display_url_for_images(file_path, min_time):
    try:
        posts_data = []
        with open(file_path, "r") as posts_file:
            posts_data = json.loads(posts_file.read())

        images = {}
        for post in posts_data:
            if post['taken_at_timestamp'] > min_time:
                shortcode = post.get('shortcode')
                if not shortcode:
                    continue
                images[shortcode] = {
                    "image_url": post.get('display_url') or post.get('baseImageUrl'),
                    # Prefer the stored post link (important for carousel items where shortcode may be suffixed)
                    "link": post.get("link") or f"https://www.instagram.com/p/{post.get('parent_shortcode') or shortcode}/"
                }

        return images
    except Exception as e:
        print("An error: ",str(e))
        return {}


def get_path_for_images(account, file_path, min_time):
    try:
        posts_data = []
        with open(file_path, "r") as posts_file:
            posts_data = json.loads(posts_file.read())

        images = {}
        for post in posts_data:
            if post['taken_at_timestamp'] > min_time:
                shortcode = post.get('shortcode')
                if not shortcode:
                    continue
                images[shortcode] = {
                    "path": f"./posters/{account}/{shortcode}.jpeg",
                    # Prefer the stored post link (important for carousel items where shortcode may be suffixed)
                    "link": post.get("link") or f"https://www.instagram.com/p/{post.get('parent_shortcode') or shortcode}/"
                }

        return images
    except:
        return {}

def convert_timestamp_to_float(timestamp_str):
    try:
        timestamp_dt = datetime.strptime(timestamp_str, '%Y-%m-%dT%H:%M:%S.%fZ')

        timestamp_float = timestamp_dt.timestamp()

        return timestamp_float
    except ValueError as e:
        print(f"Error: {e}")
        return None


def parse_item_timestamp_to_float(timestamp):
    """Coerce Instagram / Apify timestamps (ISO string or unix seconds/ms) to epoch seconds."""
    if timestamp is None:
        return None
    if isinstance(timestamp, (int, float)):
        ts = float(timestamp)
        if ts > 1e12:
            ts /= 1000.0
        return ts
    if isinstance(timestamp, str):
        try:
            return float(timestamp)
        except ValueError:
            pass
        try:
            parsed = convert_timestamp_to_float(timestamp)
            if parsed is not None:
                return parsed
        except Exception:
            pass
        try:
            normalized = timestamp.replace("Z", "+00:00") if timestamp.endswith("Z") else timestamp
            return datetime.fromisoformat(normalized).timestamp()
        except (ValueError, TypeError):
            return None
    return None


def _unix_ts_to_iso_z(ts):
    if ts is None:
        ts = time.time()
    return datetime.utcfromtimestamp(float(ts)).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def instagram_username_clean(account):
    if not account:
        return ""
    return account.strip().lstrip("@")


def _story_primary_id(item):
    """Instagram story media identifier (used in /stories/{user}/{id}/)."""
    for key in ("pk", "id", "mediaPk", "media_pk", "code", "shortCode"):
        val = item.get(key)
        if val is not None and str(val).strip():
            return str(val).strip()
    return None


def _first_video_version_url(item):
    vv = item.get("videoVersions") or item.get("video_versions")
    if not vv or not isinstance(vv, list):
        return None
    for v in reversed(vv):
        if isinstance(v, dict) and v.get("url"):
            return v["url"]
        if isinstance(v, str):
            return v
    return None


def _first_display_url_from_item(item):
    u = item.get("displayUrl") or item.get("display_url") or item.get("thumbnailUrl") or item.get("thumbnail_src")
    if u:
        return u
    imgs = item.get("images")
    if isinstance(imgs, list) and imgs:
        return imgs[0] if isinstance(imgs[0], str) else (imgs[0] or {}).get("url")
    return None


def _story_caption_from_item(item):
    return (
        item.get("caption")
        or item.get("accessibilityCaption")
        or item.get("accessibility_caption")
        or ""
    )


def _infer_story_media_kind(item):
    """Return 'Image', 'Video', or 'Sidecar' for Apify instagram-scraper story rows."""
    raw = (item.get("type") or item.get("mediaType") or item.get("productType") or "").strip()
    t = raw.lower()
    if t == "sidecar" or (item.get("images") and len(item.get("images") or []) > 1):
        return "Sidecar"
    if t == "video" or item.get("videoUrl") or _first_video_version_url(item):
        return "Video"
    if t in ("image", "photo", "") and (_first_display_url_from_item(item) or item.get("images")):
        if item.get("images") and len(item["images"]) > 1:
            return "Sidecar"
        return "Image"
    if item.get("videoUrl") or _first_video_version_url(item):
        return "Video"
    if _first_display_url_from_item(item):
        return "Image"
    return None


def normalize_apify_story_item_to_post_shape(item, ig_username):
    """
    Map a dataset row from apify/instagram-scraper (resultsType=stories) into the
    shape expected by process_post, plus a canonical story viewer URL.
    Never raises: returns None on any failure.
    """
    try:
        if not isinstance(item, dict):
            logger.debug(
                "%s normalize skip | ig_username=%r reason=non_dict_row type=%r",
                STORY_SCRAPER_LOG_TAG,
                ig_username,
                type(item).__name__,
            )
            return None
        kind = _infer_story_media_kind(item)
        if not kind:
            logger.debug(
                "%s normalize skip | ig_username=%r reason=no_media_kind keys=%r",
                STORY_SCRAPER_LOG_TAG,
                ig_username,
                list(item.keys())[:30],
            )
            return None
        media_id = _story_primary_id(item)
        if not media_id:
            logger.debug(
                "%s normalize skip | ig_username=%r reason=no_media_id keys=%r",
                STORY_SCRAPER_LOG_TAG,
                ig_username,
                list(item.keys())[:30],
            )
            return None
        safe_id = re.sub(r"[^\w\-.]", "_", media_id)[:120]
        shortcode = f"story_{safe_id}"
        ts = parse_item_timestamp_to_float(
            item.get("timestamp")
            or item.get("takenAtTimestamp")
            or item.get("taken_at")
            or item.get("takenAt")
        )
        timestamp_iso = _unix_ts_to_iso_z(ts if ts is not None else time.time())
        caption = _story_caption_from_item(item) or ""
        story_link = f"https://www.instagram.com/stories/{ig_username}/{media_id}/"
        base = {"shortCode": shortcode, "timestamp": timestamp_iso, "caption": caption}
        if kind == "Sidecar":
            images = item.get("images") or []
            if not images:
                logger.debug(
                    "%s normalize skip | ig_username=%r reason=sidecar_no_images media_id=%r",
                    STORY_SCRAPER_LOG_TAG,
                    ig_username,
                    media_id,
                )
                return None
            base["type"] = "Sidecar"
            base["images"] = images
        elif kind == "Video":
            video_url = item.get("videoUrl") or _first_video_version_url(item)
            du = _first_display_url_from_item(item)
            if not video_url:
                if not du:
                    logger.debug(
                        "%s normalize skip | ig_username=%r reason=video_no_urls media_id=%r",
                        STORY_SCRAPER_LOG_TAG,
                        ig_username,
                        media_id,
                    )
                    return None
                base["type"] = "Image"
                base["displayUrl"] = du
            else:
                base["type"] = "Video"
                base["videoUrl"] = video_url
                # Keep the poster URL so process_post can prefer it over
                # decoding a streaky Reel frame 0 (2026-12-07).
                if du:
                    base["displayUrl"] = du
        else:
            du = _first_display_url_from_item(item)
            if not du:
                logger.debug(
                    "%s normalize skip | ig_username=%r reason=image_no_display_url media_id=%r",
                    STORY_SCRAPER_LOG_TAG,
                    ig_username,
                    media_id,
                )
                return None
            base["type"] = "Image"
            base["displayUrl"] = du
        base["_story_link"] = story_link
        return base
    except Exception as e:
        keys_sample = list(item.keys())[:30] if isinstance(item, dict) else None
        logger.warning(
            "%s normalize exception (skipping one row) | ig_username=%r err=%s keys_sample=%r",
            STORY_SCRAPER_LOG_TAG,
            ig_username,
            e,
            keys_sample,
            exc_info=True,
        )
        return None


def fetch_story_image_objects(client, account, biography, externalUrl, last_fetched):
    """
    Scrape active Instagram stories for a public profile via apify/instagram-scraper
    (same actor as create_event_from_instagram_link), then build the same imageObjects
    used for posts (GPT labeling, save flow).

    The actor call itself is limited to APIFY_REELS_NEWER_THAN / APIFY_REELS_RESULTS_LIMIT
    so Apify does not fetch a deep reel history. process_post still drops anything
    older than last_fetched after the results come back.

    Never raises: on any failure returns [] so the legacy post scrape path is unaffected.
    """
    username = instagram_username_clean(account)
    if not username:
        logger.info(
            "%s SKIP entire story phase | account=%r reason=empty_username_after_clean",
            STORY_SCRAPER_LOG_TAG,
            account,
        )
        return []
    image_objects = []
    dataset_rows = 0
    story_rows = 0
    normalized_ok = 0
    process_ok = 0
    process_fail = 0
    skipped_normalize = 0

    _story_log_banner(
        account,
        "STORY_PHASE_START",
        [
            f"ig_username={username!r}",
            f"actor=apify/instagram-scraper resultsType=stories",
            f"directUrl=https://www.instagram.com/{username}/",
            f"onlyPostsNewerThan={APIFY_REELS_NEWER_THAN!r} resultsLimit={APIFY_REELS_RESULTS_LIMIT}",
            f"last_fetched={last_fetched!r} (stories older than this are still skipped inside process_post)",
        ],
    )

    try:
        if client is None:
            logger.warning(
                "%s STORY_PHASE_ABORT | account=%r reason=apify_client_is_none",
                STORY_SCRAPER_LOG_TAG,
                account,
            )
            return []

        # Stories/reels always send a 7-day floor and resultsLimit so Apify
        # never fetches a deep reel history when there is no LastRun.
        # with_only_posts_newer_than tightens onlyPostsNewerThan to the
        # LastRun marker (and sets skipPinnedPosts) when one exists; the
        # pasted-URL call still does not use this path.
        run_input = with_only_posts_newer_than({
            "resultsType": "stories",
            "directUrls": [f"https://www.instagram.com/{username}/"],
            "onlyPostsNewerThan": APIFY_REELS_NEWER_THAN,
            "resultsLimit": APIFY_REELS_RESULTS_LIMIT,
        }, account)
        try:
            from .scrape_speed import call_actor
            run = call_actor(client, "apify/instagram-scraper", run_input, [account])
        except Exception as e:
            logger.warning(
                "%s Apify actor call FAILED (story phase skipped; posts unaffected) | account=%r err=%s",
                STORY_SCRAPER_LOG_TAG,
                account,
                e,
                exc_info=True,
            )
            _story_log_banner(
                account,
                "STORY_PHASE_END",
                ["outcome=ABORTED_AT_ACTOR_CALL", "image_objects=0"],
            )
            return []

        run_id = run.get("id") if isinstance(run, dict) else None
        dataset_id = run.get("defaultDatasetId") if isinstance(run, dict) else None
        logger.info(
            "%s Apify run finished | account=%r run_id=%r defaultDatasetId=%r",
            STORY_SCRAPER_LOG_TAG,
            account,
            run_id,
            dataset_id,
        )

        try:
            iterator = client.dataset(run["defaultDatasetId"]).iterate_items()
        except Exception as e:
            logger.warning(
                "%s dataset iterator FAILED (story phase skipped) | account=%r err=%s",
                STORY_SCRAPER_LOG_TAG,
                account,
                e,
                exc_info=True,
            )
            _story_log_banner(
                account,
                "STORY_PHASE_END",
                ["outcome=ABORTED_AT_DATASET_ITERATOR", "image_objects=0"],
            )
            return []

        for raw in iterator:
            dataset_rows += 1
            try:
                if not isinstance(raw, dict):
                    logger.info(
                        "%s dataset row %d | account=%r skip=non_dict type=%r repr=%r",
                        STORY_SCRAPER_LOG_TAG,
                        dataset_rows,
                        account,
                        type(raw).__name__,
                        raw if isinstance(raw, (str, int, float)) else type(raw).__name__,
                    )
                    continue
                nested = raw.get("stories") if isinstance(raw.get("stories"), list) else None
                rows = nested if nested else [raw]
                if not rows:
                    logger.info(
                        "%s dataset row %d | account=%r skip=empty_rows_list",
                        STORY_SCRAPER_LOG_TAG,
                        dataset_rows,
                        account,
                    )
                    continue
                if nested:
                    logger.info(
                        "%s dataset row %d | account=%r nested_stories=%d",
                        STORY_SCRAPER_LOG_TAG,
                        dataset_rows,
                        account,
                        len(rows),
                    )
                else:
                    logger.info(
                        "%s dataset row %d | account=%r shape=flat_story_item keys=%r",
                        STORY_SCRAPER_LOG_TAG,
                        dataset_rows,
                        account,
                        list(raw.keys())[:25] if isinstance(raw, dict) else type(raw).__name__,
                    )
            except Exception as e:
                logger.warning(
                    "%s dataset row %d unpack FAILED (skipping row) | account=%r err=%s",
                    STORY_SCRAPER_LOG_TAG,
                    dataset_rows,
                    account,
                    e,
                    exc_info=True,
                )
                continue

            for row in rows:
                story_rows += 1
                try:
                    shaped = normalize_apify_story_item_to_post_shape(row, username)
                except Exception as e:
                    process_fail += 1
                    logger.warning(
                        "%s normalize raised unexpectedly (skipping) | account=%r err=%s",
                        STORY_SCRAPER_LOG_TAG,
                        account,
                        e,
                        exc_info=True,
                    )
                    continue
                if not shaped:
                    skipped_normalize += 1
                    continue
                normalized_ok += 1
                story_link = shaped.pop("_story_link", None)
                kind = shaped.get("type")
                sc = shaped.get("shortCode")
                logger.info(
                    "%s process_post ← story | account=%r shortCode=%r type=%r link=%r",
                    STORY_SCRAPER_LOG_TAG,
                    account,
                    sc,
                    kind,
                    story_link,
                )
                try:
                    added = process_post(
                        shaped, account, biography, externalUrl, last_fetched, link_override=story_link
                    )
                except Exception as e:
                    process_fail += 1
                    logger.warning(
                        "%s process_post FAILED for one story (skipping) | account=%r shortCode=%r err=%s",
                        STORY_SCRAPER_LOG_TAG,
                        account,
                        sc,
                        e,
                        exc_info=True,
                    )
                    continue
                n_added = len(added) if added else 0
                if n_added:
                    process_ok += 1
                    image_objects.extend(added)
                    logger.info(
                        "%s process_post OK | account=%r shortCode=%r objects_appended=%d",
                        STORY_SCRAPER_LOG_TAG,
                        account,
                        sc,
                        n_added,
                    )
                else:
                    logger.info(
                        "%s process_post returned empty (skipped/older/blacklist/dup) | account=%r shortCode=%r",
                        STORY_SCRAPER_LOG_TAG,
                        account,
                        sc,
                    )

    except Exception as e:
        logger.warning(
            "%s STORY_PHASE_FATAL (swallowed; posts unaffected) | account=%r err=%s",
            STORY_SCRAPER_LOG_TAG,
            account,
            e,
            exc_info=True,
        )
        image_objects = []

    _story_log_banner(
        account,
        "STORY_PHASE_END",
        [
            f"outcome={'OK' if image_objects else 'NO_OBJECTS'}",
            f"dataset_top_level_rows={dataset_rows}",
            f"story_row_iterations={story_rows}",
            f"normalized_to_post_shape={normalized_ok}",
            f"skipped_normalize_or_empty_shape={skipped_normalize}",
            f"process_post_success_batches={process_ok}",
            f"process_post_or_row_failures={process_fail}",
            f"image_objects_total={len(image_objects)}",
        ],
    )
    return image_objects


def _safe_extend_story_objects(image_objects, account, biography, externalUrl, last_fetched, client):
    """
    Merge story scrape results into image_objects. Never raises: failures leave image_objects unchanged.
    """
    try:
        extra = fetch_story_image_objects(client, account, biography, externalUrl, last_fetched)
    except Exception as e:
        logger.warning(
            "%s merge guard: fetch_story_image_objects raised (ignored) | account=%r err=%s",
            STORY_SCRAPER_LOG_TAG,
            account,
            e,
            exc_info=True,
        )
        return
    try:
        if extra:
            image_objects.extend(extra)
    except Exception as e:
        logger.warning(
            "%s merge guard: extend() failed (ignored) | account=%r err=%s",
            STORY_SCRAPER_LOG_TAG,
            account,
            e,
            exc_info=True,
        )


def scrape_using_instatouch(account: str, session_id: str, output_file_name: str, output_file_path: str, count: int):
    executable_command = [
        "instatouch", "user", account,
        "--session", session_id,
        "-c", str(count),
        "-m", "image",
        "-f", output_file_name,
        "--filepath", "./posters/",
        "-t", "json",
        "-d"
    ]

    try:
        download_account_posts = subprocess.Popen(
            executable_command,
            stdout=subprocess.PIPE
        )

        output, err = download_account_posts.communicate()
    except Exception as e:
        return False

    if not os.path.exists(output_file_path):
        return False
    return True



"""
def is_similar(event1, event2, threshold=60):

    #Determines if two events are likely the same by calculating a weighted similarity score.
    
    #Args:
    #    event1: Tuple of (name, address, date, artist)
    #    event2: Tuple of (name, address, date, artist)
    #    threshold: Minimum overall similarity score to consider events as similar
        
    #Returns:
    #    bool: True if events are similar, False otherwise

    # Define weights for each field (total = 100)
    weights = {
        'name': 25,
        'address': 30,
        'date': 35,
        'artist': 10
    }
    
    # Calculate individual similarities
    name_similarity = fuzz.ratio(event1[0], event2[0])
    address_similarity = fuzz.ratio(event1[1], event2[1])
    date_similarity = fuzz.ratio(event1[2], event2[2])
    artist_similarity = fuzz.ratio(event1[3], event2[3])
    
    # Calculate weighted score
    total_score = (
        (name_similarity * weights['name'] / 100) +
        (address_similarity * weights['address'] / 100) +
        (date_similarity * weights['date'] / 100) +
        (artist_similarity * weights['artist'] / 100)
    )
    

    # Hard rules: If date similarity is too low, events can't be the same
    if date_similarity < 60:
        return False
    
        
    # Return True if the combined weighted score exceeds the threshold
    return total_score >= threshold
"""

def has_more_data(newEvent, seen_event):
    newEvent_none_count = sum(1 for value in newEvent.values() if value is None)
    seen_event_none_count = sum(1 for value in seen_event.values() if value is None)
    return newEvent_none_count < seen_event_none_count

def download_and_save_image(url, save_path):
    # 2026-12-13 run 575: 5 attempts x 15s added ~14 min across 10 accounts.
    # Default is 2 attempts, 2s then 5s. MEDIA_RETRY_ATTEMPTS / MEDIA_RETRY_WAITS.
    from .scrape_speed import retry_media
    retry_media(lambda: _download_and_save_image_once(url, save_path))


def _download_and_save_image_once(url, save_path):
    try:
        from .media_fetch import media_get
        # 2026-12-27: default requests.get follows AF_UNSPEC and dies with
        # Network is unreachable on IPv6-only fna.fbcdn.net answers. The
        # production host has no IPv6 route.
        response = media_get(url, timeout=10)
        response.raise_for_status()
        
        os.makedirs(os.path.dirname(save_path), exist_ok=True)
        img = Image.open(BytesIO(response.content))
        img.save(save_path)

        logger.info(f"Image downloaded and saved at: {save_path}")
        log_step_completed("- An image downloaded!: "+str(url))
    except Exception as e:
        log_step_failed("- An image failed to download!: "+str(url))
        logger.error(f"Failed to download image from {url}. Error: {e}")
        raise

def looks_like_vertical_smear(img, agree_ratio=0.90, pixel_tol=8):
    """True when most rows are near-copies of one scanline (Reel decoder streak).

    2026-12-07: Instagram Reels often decode frame 0 as a single horizontal
    scanline stretched vertically. Real posters have vertical variation;
    blank/near-blank frames are a different failure and return False here.
    """
    if img is None:
        return False
    gray = img.convert('L')
    width, height = gray.size
    if height < 16 or width < 16:
        return False

    # Downsample so the check stays cheap on full-res Reel frames.
    sample = gray.resize((min(width, 64), min(height, 128)))
    sw, sh = sample.size
    data = list(sample.getdata())
    rows = [data[y * sw:(y + 1) * sw] for y in range(sh)]
    mid = rows[sh // 2]
    mid_spread = max(mid) - min(mid)
    if mid_spread < 12:
        return False

    matching_rows = 0
    for row in rows:
        close = sum(1 for a, b in zip(row, mid) if abs(a - b) <= pixel_tol)
        if (close / sw) >= agree_ratio:
            matching_rows += 1
    return (matching_rows / sh) >= agree_ratio


def _video_poster_display_url(item):
    """Apify's JPEG poster / thumbnail for a Video or Reel item, if present."""
    if not isinstance(item, dict):
        return None
    return (
        item.get("displayUrl")
        or item.get("display_url")
        or item.get("thumbnailUrl")
        or item.get("thumbnail_src")
        or None
    )


def _frame_indices_to_try(reader):
    """Prefer frame 0, then a few frames in (~0.1–0.3s) — skip smear artifacts.

    2026-12-10: Owner feedback on LIVE #190 — mid-clip stills are the wrong
    look for a flyer poster; if frame 0 is a streak, step only a little later
    (a few frames / tenths of a second), not halfway through the Reel.
    """
    indices = [0]
    meta = {}
    try:
        meta = reader.get_meta_data() or {}
    except Exception:
        meta = {}
    fps = meta.get("fps") or 30
    try:
        fps = float(fps) or 30.0
    except (TypeError, ValueError):
        fps = 30.0

    n_frames = None
    try:
        n_frames = int(reader.count_frames())
    except Exception:
        duration = meta.get("duration")
        try:
            if duration is not None:
                n_frames = max(1, int(float(duration) * fps))
        except (TypeError, ValueError):
            n_frames = None

    for seconds in (0.1, 0.2, 0.3):
        idx = int(seconds * fps)
        if n_frames is not None:
            idx = min(idx, max(0, n_frames - 1))
        if idx not in indices:
            indices.append(idx)
    return indices


def download_and_save_first_frame(video_url, save_path, display_url=None):
    from .scrape_speed import retry_media
    retry_media(
        lambda: _download_and_save_first_frame_once(video_url, save_path, display_url)
    )


def _download_and_save_first_frame_once(video_url, save_path, display_url=None):
    """Grab a usable still from a Reel/video URL.

    Tries several frame indices and rejects vertical-smear decoder artifacts.
    If every candidate is a smear and display_url is set, fall back to that
    poster JPEG instead of shipping the streaky frame.
    """
    video_path = "/tmp/temp_video.mp4"
    reader = None
    try:
        from .media_fetch import media_get
        # Same IPv4 path as image downloads: Reel mp4 URLs are on the same
        # fna.fbcdn.net edges that failed with Network is unreachable.
        response = media_get(video_url, stream=True, timeout=30)
        response.raise_for_status()

        with open(video_path, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                f.write(chunk)

        reader = imageio.get_reader(video_path, format='ffmpeg')
        os.makedirs(os.path.dirname(save_path) or ".", exist_ok=True)

        last_img = None
        for idx in _frame_indices_to_try(reader):
            try:
                frame = reader.get_data(idx)
            except Exception as frame_err:
                logger.debug(
                    "Reel frame %s unreadable for %s: %s", idx, video_url, frame_err
                )
                continue
            img = Image.fromarray(frame)
            last_img = img
            if looks_like_vertical_smear(img):
                logger.info(
                    "Skipping vertical-smear Reel frame idx=%s url=%s",
                    idx, video_url,
                )
                continue
            img.save(save_path)
            print(f"Video frame {idx} downloaded and saved at: {save_path}")
            log_step_completed(
                f"A video frame (idx={idx}) downloaded!: " + str(video_url)
            )
            return

        if display_url:
            logger.info(
                "All candidate Reel frames looked like smears; falling back to displayUrl=%s",
                display_url,
            )
            download_and_save_image(display_url, save_path)
            log_step_completed(
                "Fell back to displayUrl after smear frames!: " + str(display_url)
            )
            return

        # No poster fallback — keep the last decoded frame so ingest can continue.
        if last_img is not None:
            last_img.save(save_path)
            log_step_completed(
                "Saved last Reel frame despite smear (no displayUrl): " + str(video_url)
            )
            return

        raise RuntimeError(f"No decodable frames for video {video_url}")

    except Exception as e:
        print(f"Failed to download first frame from {video_url}. Error: {e}")
        log_step_failed("A video's first frame failed to download!: "+str(video_url))
        raise

    finally:
        if reader is not None:
            try:
                reader.close()
            except Exception:
                pass
        if os.path.exists(video_path):
            os.remove(video_path)
            log_step_completed("A video deleted from temporary storage!: "+str(video_url))
            print(f"Temporary video file deleted: {video_path}")

def is_image_url_existing(imageUrl):
    return Event.objects.filter(orig_link=imageUrl).exists()

def process_post(item, account, biography, externalUrl, last_fetched, *, link_override=None):
    imageObjects = []
    try:
        if "shortCode" not in item:
            log_step_failed(f"No shortcode found for post: {item}")
            return []

        shortcode = item["shortCode"]
        timestamp = item["timestamp"]
        caption = item.get("caption") or ""
        post_link = link_override or f"https://www.instagram.com/p/{shortcode}/"

        # A media-download failure holds LastRun so this post is fetched
        # again. Successful posts from the same account are blacklisted
        # after labelling; skip them here so the retry night does not
        # re-download and re-bill them. 2026-12-27.
        if is_link_blacklisted(post_link):
            log_step_completed(f"Skipping blacklisted post: {post_link}")
            return []

        image_timestamp = convert_timestamp_to_float(timestamp)
        if image_timestamp is None:
            image_timestamp = parse_item_timestamp_to_float(timestamp)
        if image_timestamp is None:
            image_timestamp = float(time.time())
        if image_timestamp < float(last_fetched):
            logger.debug(f"Skipping an older post for the account: {account}")
            log_step_completed(f"Skipping an older post for the account {account} : {shortcode}")
            return []

        if item["type"] == "Sidecar":
            total_slides = len(item.get("images") or [])
            slides_added = 0
            logger.info(
                "[CAROUSEL_SLIDE] START | account=%r shortcode=%r total_slides=%d post_link=%r",
                account, shortcode, total_slides, post_link,
            )
            for idx, image in enumerate(item.get("images") or []):
                if isinstance(image, dict):
                    image = image.get("url") or image.get("displayUrl")
                if not image:
                    continue
                # Check if image URL is blacklisted
                if is_link_blacklisted(image):
                    log_step_completed(f"Skipping blacklisted image: {image}")
                    continue
                    
                if is_image_url_existing(image):
                    log_step_completed(f"Skipping an existing image: {image}")
                    continue

                log_step_progressed(f"Initiating download for : {image}")
                # Give each carousel item a stable unique id so downstream dicts don't overwrite.
                # Keep the actual Instagram post link intact via `link` + `parent_shortcode`.
                child_shortcode = f"{shortcode}__{idx}"
                save_path = f"posters/{account}/{child_shortcode}.jpeg"
                obj = create_image_object(image, caption, biography, externalUrl, child_shortcode,
                                          published_at=image_timestamp)
                obj["parent_shortcode"] = shortcode
                obj["link"] = post_link
                try:
                    download_and_save_image(image, save_path)
                except Exception as download_err:
                    from .media_failures import note_media_failure
                    note_media_failure(
                        account, shortcode, post_link, image, download_err,
                    )
                    raise
                imageObjects.append(obj)
                slides_added += 1
                logger.info(
                    "[CAROUSEL_SLIDE] ADDED | account=%r shortcode=%r slide_index=%d child_shortcode=%r",
                    account, shortcode, idx, child_shortcode,
                )
            logger.info(
                "[CAROUSEL_SLIDE] DONE | account=%r shortcode=%r slides_added=%d / total_slides=%d",
                account, shortcode, slides_added, total_slides,
            )
        elif item["type"] == "Image":
            imageUrl = item["displayUrl"]
            save_path = f'posters/{account}/{shortcode}.jpeg'
            
            # Check if image URL is blacklisted
            if is_link_blacklisted(imageUrl):
                log_step_completed(f"Skipping blacklisted image: {imageUrl}")
                return []

            if is_image_url_existing(imageUrl):
                log_step_completed(f"Skipping an existing image: {imageUrl}")
                return []

            log_step_progressed(f"Initiating download for : {imageUrl}")
            obj = create_image_object(imageUrl, caption, biography, externalUrl, shortcode,
                                      published_at=image_timestamp)
            obj["link"] = post_link
            try:
                download_and_save_image(imageUrl, save_path)
            except Exception as download_err:
                from .media_failures import note_media_failure
                note_media_failure(
                    account, shortcode, post_link, imageUrl, download_err,
                )
                raise
            imageObjects.append(obj)
        elif item["type"] == "Video":
            # Prefer Apify's poster JPEG (displayUrl) over decoding frame 0 of
            # the Reel — frame 0 is often a vertical-smear artifact
            # (2026-12-07, Duplicates review).
            videoUrl = item.get("videoUrl")
            displayUrl = _video_poster_display_url(item)
            source_url = displayUrl or videoUrl
            if not source_url:
                log_step_failed(f"Video post missing displayUrl and videoUrl: {shortcode}")
                return []

            save_path = f'posters/{account}/{shortcode}.jpeg'

            if is_link_blacklisted(source_url):
                log_step_completed(f"Skipping blacklisted video: {source_url}")
                return []

            if is_image_url_existing(source_url):
                log_step_completed(f"Skipping an existing video: {source_url}")
                return []

            log_step_progressed(f"Initiating download for : {source_url}")
            obj = create_image_object(source_url, caption, biography, externalUrl, shortcode,
                                      published_at=image_timestamp)
            obj["link"] = post_link
            if displayUrl:
                try:
                    download_and_save_image(displayUrl, save_path)
                except Exception as poster_err:
                    logger.warning(
                        "Reel displayUrl failed (%s); trying video frames for %s",
                        poster_err, shortcode,
                    )
                    if not videoUrl:
                        from .media_failures import note_media_failure
                        note_media_failure(
                            account, shortcode, post_link, displayUrl, poster_err,
                        )
                        raise
                    try:
                        download_and_save_first_frame(
                            videoUrl, save_path, display_url=displayUrl
                        )
                    except Exception as frame_err:
                        from .media_failures import note_media_failure
                        note_media_failure(
                            account, shortcode, post_link, videoUrl, frame_err,
                        )
                        raise
            else:
                try:
                    download_and_save_first_frame(videoUrl, save_path)
                except Exception as frame_err:
                    from .media_failures import note_media_failure
                    note_media_failure(
                        account, shortcode, post_link, videoUrl, frame_err,
                    )
                    raise
            imageObjects.append(obj)
            
    except Exception as e:
        error_message = f"Failed to process post for account {account}. Error: {e}"
        traceback_info = traceback.format_exc()
        log_step_failed(f"{error_message}\nTraceback:\n{traceback_info}")
        logger.error(f"Failed to process post for account {account}. Error: {e}")
    
    return imageObjects

def create_image_object(image_url, caption, biography, externalUrl, shortcode,
                        published_at=None):
    # taken_at_timestamp is the SCRAPE moment and is what the last-run
    # freshness filter compares against; it must stay as it is. published_at
    # (additive, optional) is the post's real publish time, used only by the
    # structured extraction prompt to anchor "this week"-style dates.
    return {
        "baseImageUrl": image_url,
        "display_url": image_url,
        "caption": caption,
        "biography": biography,
        "externalUrl": externalUrl,
        "shortcode": shortcode,
        "taken_at_timestamp": float(time.time()),
        "published_at": published_at,
    }

def _apify_raw_setting(name, default):
    """Env wins over Django settings so a restart, not a code deploy, flips it.

    A blank value counts as unset. 2026-11-28.
    """
    if name in os.environ:
        raw = os.environ[name]
        if raw is not None and str(raw).strip() != '':
            return raw
    raw = getattr(settings, name, default)
    if raw is None or (isinstance(raw, str) and raw.strip() == ''):
        return default
    return raw


def apify_use_newer_than():
    """Kill switch APIFY_USE_NEWER_THAN. Default on. false/0/no/off disables it."""
    raw = _apify_raw_setting('APIFY_USE_NEWER_THAN', True)
    if isinstance(raw, bool):
        return raw
    text = str(raw).strip().lower()
    if text in ('1', 'true', 'yes', 'on'):
        return True
    if text in ('0', 'false', 'no', 'off'):
        return False
    logger.warning(
        "APIFY_USE_NEWER_THAN=%r is not a recognized on/off value; leaving the date filter on",
        raw,
    )
    return True


def apify_newer_than_margin():
    """How far before LastRun Apify's cutoff sits. Default 1 hour.

    APIFY_NEWER_THAN_MARGIN_HOURS. A post published in that window is still
    returned; process_post and the source_key upsert drop the ones we already
    have. Negative or unreadable values fall back to 1 hour. Zero is allowed.
    """
    raw = _apify_raw_setting('APIFY_NEWER_THAN_MARGIN_HOURS', 1)
    try:
        hours = float(raw)
    except (TypeError, ValueError):
        logger.warning(
            "APIFY_NEWER_THAN_MARGIN_HOURS=%r is not a number; using 1 hour",
            raw,
        )
        hours = 1
    if hours < 0:
        logger.warning(
            "APIFY_NEWER_THAN_MARGIN_HOURS=%r is negative; using 1 hour",
            raw,
        )
        hours = 1
    return timedelta(hours=hours)


def last_run_marker_timestamp(account):
    """Unix seconds from LastRun.last_run, or None when there is no marker.

    This is the same value process_post compares when the row exists
    (fetch_last_run returns it directly). The 4-week floor fetch_last_run
    invents for a new account is not a LastRun, and must not be sent to Apify
    or a first scrape would no longer return that account's newest posts.
    """
    if not account:
        return None
    try:
        entry = LastRun.objects.get(account=account)
    except LastRun.DoesNotExist:
        return None
    except Exception as exc:
        # A lookup failure must not abort the scrape. Omitting the filter
        # keeps the previous request; process_post still drops old posts.
        logger.error("LastRun lookup failed for %s: %s", account, exc)
        return None
    raw = entry.last_run
    if raw is None or str(raw).strip() == '':
        return None
    try:
        ts = float(raw)
    except (TypeError, ValueError):
        logger.warning("LastRun.last_run for %s is not a timestamp: %r", account, raw)
        return None
    if ts <= 0:
        return None
    return ts


def only_posts_newer_than_iso(account):
    """ISO-8601 UTC cutoff for Apify, or None when the field should be omitted."""
    if not apify_use_newer_than():
        return None
    ts = last_run_marker_timestamp(account)
    if ts is None:
        return None
    cutoff = datetime.fromtimestamp(ts, tz=datetime_timezone.utc) - apify_newer_than_margin()
    # Actor schema: YYYY-MM-DDTHH:MM:SSZ. An offset other than Z is rejected.
    return cutoff.strftime('%Y-%m-%dT%H:%M:%SZ')


def with_only_posts_newer_than(run_input, account):
    """Copy run_input and set onlyPostsNewerThan when a cutoff applies.

    2026-11-28: instagram-post-scraper was called with username + resultsLimit
    only, so a quiet night still paid about $0.0015 per already-seen post
    (resultsLimit 5 on the nightly path, about 0.75¢; 8 on the legacy path,
    about 1.2¢) and process_post dropped them afterwards. The cutoff is
    LastRun.last_run minus APIFY_NEWER_THAN_MARGIN_HOURS (default 1).
    resultsLimit stays the cap. APIFY_USE_NEWER_THAN=false omits the field.

    skipPinnedPosts defaults to false, so a live run on 2026-11-28 still got
    (and paid for) old pins that were older than the cutoff. The actor keeps
    a pin that is actually newer than onlyPostsNewerThan and skips the rest
    when skipPinnedPosts is true. The flag is sent only together with the
    cutoff; with no LastRun or with the switch off it is left unset, which
    is the actor's default of false.
    """
    payload = dict(run_input)
    cutoff = only_posts_newer_than_iso(account)
    if cutoff:
        payload['onlyPostsNewerThan'] = cutoff
        payload['skipPinnedPosts'] = True
        logger.info(
            "[APIFY_NEWER_THAN] account=%r onlyPostsNewerThan=%s skipPinnedPosts=true",
            account, cutoff,
        )
    return payload


def fetch_last_run(account):
    lower_bound = timezone.now() - timedelta(weeks=4)
    lower_bound_timestamp = lower_bound.timestamp()
    try:
        last_run_entry = LastRun.objects.get(account=account)
        return last_run_entry.last_run
    except LastRun.DoesNotExist:
        logger.debug(f"No last run entry found for account: {account}")
        return lower_bound_timestamp
    except Exception as e:
        logger.error(f"Failed to fetch last run for account {account}. Error: {e}")
        return lower_bound_timestamp

def clean_scrape_using_apify(account: str, output_file_path: str, enable_stories: bool = True, enable_feed: bool = True):
    # enable_feed / enable_stories come from Account.track_* (Manage Accounts).
    # Story-only skips the post scraper; feed-only skips stories. Both off is
    # filtered earlier in accounts_to_scrape so we should not be called then.
    try:
        apify_api_key = os.getenv("APIFY_API_KEY")
        client = ApifyClient(apify_api_key)
        logger.debug(f"Initiating fetch for: {account} feed={enable_feed} stories={enable_stories}")

        run_input = {"username": [account], "resultsLimit": 5}
        run_input_Dos = {"usernames": [account]}

        from .scrape_speed import call_actor
        run = call_actor(
            client, 'apify/instagram-profile-scraper', run_input_Dos, [account],
        )

        biography, externalUrl = None, None
        for item in client.dataset(run["defaultDatasetId"]).iterate_items():
            biography = item.get("biography")
            externalUrl = item.get("externalUrl")

        last_fetched = fetch_last_run(account)
        imageObjects = []
        from .media_failures import reset_account
        reset_account(account)

        if enable_feed:
            runDos = call_actor(
                client,
                "apify/instagram-post-scraper",
                with_only_posts_newer_than(run_input, account),
                [account],
            )
            with ThreadPoolExecutor(max_workers=5) as executor:
                future_to_item = {executor.submit(process_post, item, account, biography, externalUrl, last_fetched): item for item in client.dataset(runDos["defaultDatasetId"]).iterate_items()}
                for future in as_completed(future_to_item):
                    imageObjects.extend(future.result())
        else:
            logger.info(
                "[TRACK_FLAGS] account=%r track_feed=off; skipping post scrape",
                account,
            )

        if enable_stories:
            _safe_extend_story_objects(
                imageObjects, account, biography, externalUrl, last_fetched, client
            )
        else:
            logger.info(
                "[TRACK_FLAGS] account=%r track_stories=off; skipping stories scrape",
                account,
            )

        ###
        #TODO #2: COMPARE ORIGINAL LIST OF IMAGE OBJECTS W GRABBED IMAGE OBJECTS
        with open(output_file_path, 'w') as json_file:
            json.dump(imageObjects, json_file, indent=2)

    except Exception as e:
        logger.error(f"An error occurred: {e}")
        return False

    if not os.path.exists(output_file_path):
        return False

    logger.debug("Successfully completed scraping")
    return True


def scrape_using_apify(account: str, output_file_name: str, output_file_path: str, count: int = 0, last_fetched: str = 0, enable_stories: bool = True, enable_feed: bool = True):
    def download_and_save_image(url, save_path, last_fetched):
        try:
            from .media_fetch import media_get
            response = media_get(url)

            # Check if the request was successful (status code 200)
            if response.status_code == 200:
                os.makedirs(os.path.dirname(save_path), exist_ok=True)
                # Open the image using PIL
                img = Image.open(BytesIO(response.content))

                # Save the image to the specified path
                img.save(save_path)

                print(f"Image downloaded and saved at: {save_path}")

            else:
                print(f"Failed to download image. Status code: {response.status_code}")

        except Exception as e:
            print(f"Error: {e}")

    try:
        apify_api_key = os.getenv("APIFY_API_KEY")
        client = ApifyClient(apify_api_key)

        logger.debug("\n\n\n Initiating fetch for : " +str(account) + f" feed={enable_feed} stories={enable_stories}")

        # Prepare the Actor input
        run_input = {
            "username": [account],
            "resultsLimit": 8,
        }

        run_input_Dos = {
            "usernames": [account]
        }

        # Run the Actor and wait for it to finish
        from .scrape_speed import call_actor
        run = call_actor(
            client, 'apify/instagram-profile-scraper', run_input_Dos, [account],
        )

        biography = None

        externalUrl = None

        # Fetch and print Actor results from the run's dataset (if there are any)
        for item in client.dataset(run["defaultDatasetId"]).iterate_items():
            try:
                biography = item["biography"]
            except Exception as e:
                print("Biography could not be fetched. Error details: "+str(e))


            try:
                externalUrl = item["externalUrl"]
            except Exception as e:
                print("Ext url could not be fetched. Error details: "+str(e))
            
        try:
            last_fetched = LastRun.objects.get(account=account).last_run
        except Exception as e:
            logger.debug("\n last fetched couldn't be grabbed for " + str(account) + " : " +str(e))
            last_fetched = 0

        imageObjects = []

        if not enable_feed:
            logger.info(
                "[TRACK_FLAGS] account=%r track_feed=off; skipping post scrape",
                account,
            )
        else:
            runDos = call_actor(
                client,
                "apify/instagram-post-scraper",
                with_only_posts_newer_than(run_input, account),
                [account],
            )
            for item in client.dataset(runDos["defaultDatasetId"]).iterate_items():
                _scrape_using_apify_process_feed_item(
                    item, account, biography, externalUrl, last_fetched, imageObjects,
                    download_and_save_image,
                )

        if enable_stories:
            _safe_extend_story_objects(
                imageObjects, account, biography, externalUrl, last_fetched, client
            )

        with open(output_file_path, 'w') as json_file:
            json.dump(imageObjects, json_file, indent=2)

    except Exception as e:
        print("An error occurred: ",str(e))
        logger.debug("\n Error fetching images: " + str(e))
        return False

    logger.debug("\n Successfully about to exit apify scraping")

    if not os.path.exists(output_file_path):
        return False

    return True


def _scrape_using_apify_process_feed_item(
    item, account, biography, externalUrl, last_fetched, imageObjects, download_and_save_image,
):
    """Process one feed post item inside scrape_using_apify (legacy path)."""
    shortcode = item["shortCode"]
    timestamp = item["timestamp"]
    post_link = f"https://www.instagram.com/p/{shortcode}/"

    try:
        caption = item.get("caption") or ""

        logger.debug("\n " + str(account) +" last fetched: "+str(last_fetched))

        image_timestamp = convert_timestamp_to_float(timestamp)
        if image_timestamp is None:
            image_timestamp = parse_item_timestamp_to_float(timestamp)
        if image_timestamp is None:
            image_timestamp = float(time.time())

        if image_timestamp < float(last_fetched):
            print("Skipping an older post for the account: ",account)
            logger.debug("\n Skipped timestamp: " +str(image_timestamp))
            return

        logger.debug("\n Timestamp not skipped: " + str(image_timestamp))

        if item["type"] == "Sidecar":
            total_slides = len(item.get("images") or [])
            slides_added = 0
            logger.info(
                "[CAROUSEL_SLIDE] START | account=%r shortcode=%r total_slides=%d post_link=%r",
                account, shortcode, total_slides, post_link,
            )
            for idx, image in enumerate(item.get("images") or []):
                if isinstance(image, dict):
                    image = image.get("url") or image.get("displayUrl")
                if not image:
                    continue
                obj = {}
                child_shortcode = f"{shortcode}__{idx}"
                save_path = f"posters/{account}/{child_shortcode}.jpeg"

                obj["baseImageUrl"] = image
                obj["display_url"] = image
                obj["caption"] = caption
                obj["biography"] = biography
                obj["externalUrl"] = externalUrl
                obj["shortcode"] = child_shortcode
                obj["parent_shortcode"] = shortcode
                obj["link"] = post_link
                obj["taken_at_timestamp"] = float(time.time())

                download_and_save_image(image, save_path, last_fetched)

                imageObjects.append(obj)
                slides_added += 1
                logger.info(
                    "[CAROUSEL_SLIDE] ADDED | account=%r shortcode=%r slide_index=%d child_shortcode=%r",
                    account, shortcode, idx, child_shortcode,
                )
            logger.info(
                "[CAROUSEL_SLIDE] DONE | account=%r shortcode=%r slides_added=%d / total_slides=%d",
                account, shortcode, slides_added, total_slides,
            )

        elif item["type"] == "Image":
            obj = {}
            save_path = f'posters/{account}/{shortcode}.jpeg'

            obj["baseImageUrl"] = item["displayUrl"]
            obj["display_url"] = item["displayUrl"]
            obj["caption"] = caption
            obj["biography"] = biography
            obj["externalUrl"] = externalUrl
            obj["shortcode"] = shortcode
            obj["link"] = post_link
            obj["taken_at_timestamp"] = float(time.time())

            download_and_save_image(item["displayUrl"], save_path, last_fetched)

            imageObjects.append(obj)

        elif item["type"] == "Video":
            # Legacy scrape_using_apify path — same poster preference as process_post.
            obj = {}
            save_path = f'posters/{account}/{shortcode}.jpeg'
            video_url = item.get("videoUrl")
            display_url = _video_poster_display_url(item)
            source_url = display_url or video_url
            if not source_url:
                return

            obj["baseImageUrl"] = source_url
            obj["display_url"] = source_url
            obj["caption"] = caption
            obj["biography"] = biography
            obj["externalUrl"] = externalUrl
            obj["shortcode"] = shortcode
            obj["link"] = post_link
            obj["taken_at_timestamp"] = float(time.time())

            if display_url:
                try:
                    download_and_save_image(display_url, save_path, last_fetched)
                except Exception:
                    if video_url:
                        download_and_save_first_frame(
                            video_url, save_path, display_url=display_url
                        )
                    else:
                        raise
            else:
                download_and_save_first_frame(video_url, save_path)

            imageObjects.append(obj)

    except Exception as e:
        print("Image details could not be fetched. Error details: "+str(e))


@retry(stop=stop_after_attempt(3), wait=wait_fixed(60*8))
def label_using_gpt4(image_path: str, caption: str, biography: str, externalUrl: str):
    response = client.chat.completions.create(
      model="gpt-4.1-mini",
      messages=[
        {
          "role": "user",
          "content": [
            { "type": "text", 
              "text": f"I want you look at the Instagram image and the caption and Insta biography data below and return a json object (as a string) containing the following info (please make sure the key names and datatypes are exactly what I specify, and that the result contains nothing but the stringified json, so that I can run .json() on it): \
                Caption: ${caption} \
                Biography: ${biography} ${externalUrl} ... \
                Please remember that the current year is 2026! \
                CRITICAL DATE EXTRACTION RULES — follow all of these strictly: \
                (A) NEVER default to October or any date in October. If no date can be found or inferred, return null for startDate. The only acceptable fallback date if one is absolutely required is 01-01-2026. \
                (B) SPANISH MONTH NAMES: Always convert Spanish month names to English before extracting the date. Mapping: enero=January, febrero=February, marzo=March, abril=April, mayo=May, junio=June, julio=July, agosto=August, septiembre/setiembre=September, octubre=October, noviembre=November, diciembre=December. For example \"9 de abril\" means April 9, \"15 de agosto\" means August 15. \
                (C) EUROPEAN DATE FORMAT (DD/MM/YYYY): If the event is taking place in a European country (Spain, France, Germany, Italy, Netherlands, Portugal, Belgium, Switzerland, Austria, Poland, UK, Ireland, Sweden, Norway, Denmark, Greece, Czech Republic, Hungary, Romania, or any other European country), treat all ambiguous numeric dates as Day/Month/Year, NOT Month/Day/Year. For example, for a European event \"9/4/2026\" means April 9 2026 (not September 4), and \"15/3/2026\" means March 15 2026. Use the city, country, address, and biography to determine if the event is European. When in doubt and the event looks European, prefer DD/MM/YYYY interpretation. \
                The items to grab and return: \
                1) isEvent (boolean) : whether or not the image is an event poster. \
                2) eventName (string): the name of the event that the poster is about. if not found, simply return null. \
                3) artist (list of strings): the name of the main artist(s) performing at the event. if not found, simply return []. \
                4) startDate (string in format MM-DD-YYYY): the startDate of the event. if not found, simply return null. if the year is not found, assume the year is the current year. If you ever need to specify a default date for any reason, use 01-01-2026 — NEVER use any date in October as a default. Remember rule (C): if the event is European, interpret numeric dates as DD/MM/YYYY. Remember rule (B): convert Spanish month names to English first. \
                5) endDate (string in format MM-DD-YYYY): the endDate of the event. if the year is not found, assume the year is the current year. If there is no explicit endDate mentioned, please carefully look at the startTime, endTime and startDate to try to figure out the endDate. Remember that at 12 AM a new day starts! if endDate is not found or can't be inferred, simply return null. \
                6) startTime (string in format HH:MM AM/PM): the startTime of the event. Please be careful regarding AM/PM in case of the hour being 12. if time not found, simply return null. \
                7) endTime (string in format HH:MM AM/PM): the endTime of the event. Please be careful regarding AM/PM in case of the hour being 12. if time not found, simply return null. \
                8) address (string): the detailed address where the event is taking place. if not found, simply return null. \
                9) venue (string): the venue/building/area where the event is taking place. be sure to remove city, state and country from this if found, and only return the venue name. if venue not found, simply return null. \
                10) city (string): the city where the event is taking place. if not found, simply return null. \
                11) state (string): the state where the event is taking place. if not found, try deducting it from the rest of the address, if found. If a US State, be sure to return the capitalized two letter version. If state not even deductible, simply return null. \
                12) price (string): the price of the event, including the currency. Please note that a cover amount is also a price. Always place the currency symbol before the price, if a price is found. If not found, simply return null. \
                13) ageBarrier (string): an age barrier for event entry (like 16+ / 18+ / 21 and above, etc), regarding what is the minimum age allowed at the event. If not found, simply return null. \
                14) openers (list of strings): opener(s) of the event. If not found, simply return []. \
                15) hosts (list of strings): host(s) of the event. If not found, simply return []. \
                16) promoters (list of strings): promoter(s) of the event.  If not found, simply return []. \
                17) offerings (list of strings): the offerings available at the event (for example games, music, etc). If not found, simply return []. \
                18) country (string): the country where the event is taking place. If not found, simply return null. \
                19) late (boolean): whether or not the keyword \"late\" is mentioned as the endtime. Please do not return true if \"until\" is found; we're specifically looking for the word \"late\". \
                20) linkInBio (boolean): If there is a sentence like \"link in bio\" in the image or the caption, return true. If there is no such sentence in the image or caption, return false. Please do not look at the biography for this one! \
                21) overallAddress (string): combine the address, venue, city, state, country into an overall, coherent address giving complete information. \
                22) ticketLink (string): a url present in the image or the caption; most likely pointing to a page to purchase the tickets from. If linkInBio is true, grab the url present in the bio shared with you. If no url found, simply return null. \
                23) rsvpRequired (boolean): True if the ticketLink url points to a link where the user can RSVP. False if there is no explicit mention of RSVP in the image or caption. \
                24) numEvents (number): number of events referenced in the image (will most probably be 1, but can be more). \
                25) subEvents (list of dictionaries): If numEvents is 1, return null. In case numEvents > 1, this list contains separate dictionaries for each sub-event containing the keys (1-24) above. The values for each sub-event could differ. Make sure to give me each detail for every single event and I will give you $500. I don't want the brief answer, I need the exact details for every single event or I will die. \
                26) genres (string): list any genre(s) you find related to the event, separated by commas. If no genre(s) found, return null. \
                27) currency (string): the currency of the price. If not found, try to infer it from the post. At least try to distinguish between MXN and USD as best as you can. null. \
                28) textPieces (number): count how many separate pieces of text appear in the image. \
              "
            },
            {
              "type": "image_url",
              "image_url": {
                "url": image_path,
              },
            },
          ],
        },
      ],
      max_tokens=4000,
    )

    if "429" in response.choices[0].message.content:
        raise Exception #retry if error 429 encountered.
    else:
        return response

def check_all_newer_images_scraped(account: str, output_file_path: str, timestamp: float):
    with open(output_file_path, "r") as data:
        images_data = json.loads(data.read())
    scrape_more = True
    older_images = []
    for index, image in enumerate(images_data):
        if float(image.get("taken_at_timestamp")) < timestamp:
            scrap_more = False
            older_images.append(index)

    if not scrap_more:
        for count, index in enumerate(older_images):
            image_id = images_data[index-count].get("shortcode")
            try:
                os.remove(f"posters/{account}/{image_id}.jpeg")
            except:
                pass
            images_data.pop(index-count)

        with open(output_file_path, "w+") as data:
            data.write(json.dumps(images_data))

        return True

    return False

def _write_log(**kwargs):
    # One SQLite writer. Worker threads in the fast scrape call these together.
    from .scrape_run_stats import run_db_write

    def _do():
        log = Logs.objects.create(**kwargs)
        log.save()
        return log

    return run_db_write(_do)


@retry(stop=stop_after_attempt(3), wait=wait_fixed(10))
def update_last_run(account_name):
    from .scrape_run_stats import run_db_write

    def _do():
        from .media_failures import should_hold_last_run
        # Media download failures must not move LastRun past the failed
        # post: process_post drops anything older than last_fetched, so
        # advancing here skipped the post forever. 2026-12-27.
        if should_hold_last_run(account_name):
            return
        try:
            last_run_obj = LastRun.objects.get(account=account_name)
            last_run_obj.last_run = timezone.now().timestamp()
            last_run_obj.save()
        except LastRun.DoesNotExist:
            LastRun.objects.create(account=account_name, last_run=timezone.now().timestamp())

    run_db_write(_do)

def log_in_progress(accounts, exec_id, starting_time):
    _write_log(
        scraped_at=starting_time,
        accounts_list=(accounts),
        execution_id=exec_id,
        status="In Progress",
    )

def log_sub_failure(account, exec_id):
    _write_log(
        scraped_at=timezone.now().strftime('%Y-%m-%d %H:%M:%S'),
        number_of_new_events=0,
        accounts_list=[account],
        execution_id=exec_id,
        status="Failed"
    )

def log_sub_progress(account, exec_id):
    _write_log(
        scraped_at=timezone.now().strftime('%Y-%m-%d %H:%M:%S'),
        accounts_list=[account],
        execution_id=exec_id,
        status="Scraped"
    )

def log_step_progressed(message):
    _write_log(
        scraped_at=timezone.now().strftime('%Y-%m-%d %H:%M:%S'),
        status="Step Progressed",
        message=message
    )

def log_step_completed(message):
    _write_log(
        scraped_at=timezone.now().strftime('%Y-%m-%d %H:%M:%S'),
        status="Step Completed",
        message=message
    )

def log_step_failed(message):
    _write_log(
        scraped_at=timezone.now().strftime('%Y-%m-%d %H:%M:%S'),
        status="Step Failed",
        message=message
    )

def log_sub_completion(account, exec_id, num_events):
    _write_log(
        scraped_at=timezone.now().strftime('%Y-%m-%d %H:%M:%S'),
        number_of_new_events=num_events,
        accounts_list=[account],
        execution_id=exec_id,
        status="Labelled"
    )

def log_overall_completion(accounts, exec_id, num_events):
    from .scrape_run_stats import run_db_write

    def _do():
        prev_log = Logs.objects.filter(execution_id=exec_id, status="In Progress").first()
        if prev_log:
            prev_log.delete()

        log = Logs.objects.create(
            scraped_at=timezone.now().strftime('%Y-%m-%d %H:%M:%S'),
            number_of_new_events=num_events,
            accounts_list=str(accounts),
            execution_id=exec_id,
            status="Completed",
        )
        log.save()
        return log

    run_db_write(_do)

def clean_download_images(accounts: list, exec_id: str, headers: dict):
    logger.debug("\n\n\n Initiating clean run ")

    starting_time = timezone.now().strftime('%Y-%m-%d %H:%M:%S')

    # Process accounts to handle duplicates and aggregate forLocation
    processed_accounts = defaultdict(set)
    # Flags from accounts_to_scrape dicts; fall back to DB lookup below.
    passed_flags = {}
    if accounts:
        # Support both list of dicts and list of usernames (strings)
        if isinstance(accounts[0], dict):
            for account_data in accounts:
                if isinstance(account_data, str):
                    processed_accounts[account_data]  # Ensure user is in dict
                    continue
                user = account_data.get('user')
                location = account_data.get('forLocation')
                if user and location:
                    processed_accounts[user].add(location)
                elif user:
                    processed_accounts[user]  # Ensure user is in dict
                if user and ('track_feed' in account_data or 'track_stories' in account_data):
                    passed_flags[user] = (
                        bool(account_data.get('track_feed', True)),
                        bool(account_data.get('track_stories', False)),
                    )
        else:
            for account in accounts:
                processed_accounts[account]  # Handles list of strings

    # Extract unique usernames for logging
    account_usernames = list(processed_accounts.keys())
    log_in_progress(account_usernames, exec_id, starting_time)

    """execution = {
        'users': defaultdict()
    }"""

    images_to_upload = {
        'users': defaultdict()
    }

    num_events = 0

    # Store scraped data for all accounts in output_file_path.
    # Track flags come from Account rows (or the dicts accounts_to_scrape built).
    all_account_names = list(processed_accounts.keys())
    db_flags = scrape_flags_for_accounts(all_account_names)
    for name, flags in passed_flags.items():
        db_flags[name] = flags
    logger.info(
        "[TRACK_FLAGS] total_accounts=%d flags=%r",
        len(all_account_names),
        {n: db_flags[n] for n in sorted(all_account_names)},
    )

    from .scrape_run_stats import begin_run, set_count
    from .scrape_speed import account_skip_reason, fast_scrape_enabled
    begin_run()

    if fast_scrape_enabled():
        from .scrape_speed import run_fast_scrape
        num_events = run_fast_scrape(
            processed_accounts, db_flags, exec_id, headers, images_to_upload,
        )
        set_count('events_created', num_events)
        log_overall_completion(account_usernames, exec_id, num_events)
        return

    for account, locations in processed_accounts.items():
        skip = account_skip_reason(account)
        if skip:
            logger.warning('[SCRAPE_SKIP] account=%r reason=%s', account, skip)
            continue
        # Join locations into a comma-separated string
        for_location = ",".join(sorted(list(locations))) if locations else None
        enable_feed, enable_stories = db_flags.get(account, (True, False))
        
        logger.debug("\n\n\n Initiating run for: "+str(account))

        images_to_upload["users"][account] = {}
        output_file_name = f"{account}_{math.floor(time.time() * 1000)}"
        output_file_path = f"posters/{output_file_name}.json"

        try:
            scrape_successful = clean_scrape_using_apify(
                account, output_file_path,
                enable_stories=enable_stories,
                enable_feed=enable_feed,
            )

            if scrape_successful:
                #execution["users"][account].update(get_display_url_for_images(output_file_path, 0))

                ###
                #TODO #3: Confirm that images_to_upload are forming correctly
                images_to_upload["users"][account].update(get_path_for_images(account, output_file_path, 0))
                
                log_sub_progress(account, exec_id)

                num_new_events = clean_label_and_save(account, exec_id, output_file_path, images_to_upload, headers, for_location)

                log_sub_completion(account, exec_id, num_new_events)

                num_events += num_new_events
            else:
                log_sub_failure(account, exec_id)

        except Exception as e:
            logger.debug("\n\n\n Error during scraping / saving / labelling / logging: "+str(e))
            log_sub_failure(account, exec_id)
            ScrapingError(e)

        logger.debug("\n\n\n Pipeline seems to have been completed for an account: "+account)

    set_count('accounts_checked', len(processed_accounts))
    set_count('events_created', num_events)
    log_overall_completion(account_usernames, exec_id, num_events)

@shared_task
def download_images(accounts: list, session_id: str, headers: dict, config: dict, exec_id=0):
    timestamp = float(config['last_fetched'])

    recentlyScrapedAccounts = []

    log = Logs.objects.create(
        scraped_at=datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        accounts_list=(accounts),
        execution_id=exec_id,
        status="In Progress",
    )

    log.save()

    if 'executions' in config.keys():
        executions = [key for key in config['executions'].keys()]
        last_execution = executions[-1]
        for account in config['executions'][last_execution]['users'].keys():
            recentlyScrapedAccounts.append(account)

            print("Account was scraped: ",account)

    logs = {
        "scrapedAt": str(time.time()),
        "scrapedBy": "",
        "numberOfNewImages": 0,
        "numberOfAccounts": 0
    }

    logs["scrapedBy"] = WEB_SCRAPER

    execution = {
        'users': {}
    }
    images_to_upload = {
        'users': {}
    }

    account_names = [
        (a.get('user') if isinstance(a, dict) else a) for a in accounts
    ]
    account_names = [n for n in account_names if n]
    db_flags = scrape_flags_for_accounts(account_names)
    logger.info(
        "[TRACK_FLAGS] legacy download_images total_accounts=%d flags=%r",
        len(account_names),
        {n: db_flags[n] for n in sorted(account_names)},
    )

    for account in accounts:
        if isinstance(account, dict):
            account = account.get('user') or account
        execution["users"][account] = {}
        images_to_upload["users"][account] = {}

        output_file_name = f"{account}_{math.floor(time.time() * 1000)}"
        output_file_path = f"posters/{output_file_name}.json"

        output_path = f"posters/{account}"
        enable_feed, enable_stories = db_flags.get(account, (True, False))

        account_scraped_failed = False
        try:
            count = 10
            while True:
                if count == 10:
                    if account in recentlyScrapedAccounts:
                        account_last_fetched = timestamp
                    else:
                        account_last_fetched = 0

                    scraped_by_apify = scrape_using_apify(
                        account, output_file_name, output_file_path, count, account_last_fetched,
                        enable_stories=enable_stories,
                        enable_feed=enable_feed)

                #if scraped_by_instatouch:
                if scraped_by_apify:
                    all_newer_images_scraped = True

                    execution["users"][account].update(get_display_url_for_images(
                        output_file_path, timestamp))
                    images_to_upload["users"][account].update(get_path_for_images(account,
                                                                                  output_file_path, timestamp))

                    print("All new images scraped: ", all_newer_images_scraped)
                    if not all_newer_images_scraped:
                        if os.path.exists(output_path):
                            shutil.rmtree(output_path, ignore_errors=True)

                        if os.path.exists(output_file_path):
                            os.remove(output_file_path)
                        count += 10
                        scraped_by_apify = scrape_using_apify(account, output_file_name, output_file_path, count)
                    else:
                        break
                else:
                    print("Unable to read posts")
                    account_scraped_failed = True
                    break

            if account_scraped_failed:
                continue
            number_of_new_images = get_number_of_posts_downloaded(
                output_file_path)
            logs["numberOfNewImages"] += number_of_new_images
            logs["numberOfAccounts"] += 1

            execution["users"][account] = {"base" : True, "details": {}}

            execution["users"][account]["details"].update(get_display_url_for_images(
                output_file_path, timestamp))

            prettyJSON = json.dumps(execution, indent=2)

            images_to_upload["users"][account].update(get_path_for_images(account,
                                                                          output_file_path, timestamp))

        except Exception as exception:
            logger.debug("\n Error during scraping: "+str(exception))
            ScrapingError(exception)
            print("An error occurred during scraping: ",str(exception))
            
    logger.debug("\n Scraping seems to have gone fine")

    try:
        print("A1")
        if logs.get("numberOfAccounts") != 0:
            save_logs(logs=logs)

        # save_execution(str(exec_id), execution,
        #                images_to_upload, config, headers)

        prettyJSON = json.dumps(execution, indent=2)

        temporarySaveToServer(str(exec_id), execution,
                              images_to_upload, config, headers, output_file_path, accounts)
    except Exception as e:
        print("An error occurred while saving logs", str(e))
        logger.debug("\n Error during saving of logs: "+str(e))
        pass


def save_execution(exec_id: str, execution: dict, images_to_upload: dict, existing_config: dict, headers: dict):
    executions = {}
    last_exec = -1

    if 'executions' in existing_config:
        executions = existing_config['executions']

    if 'last_exec' in existing_config:
        last_exec = existing_config['last_exec']

    executions[exec_id] = execution

    config_data = {
        "last_fetched": int(time.time()),
        'last_exec': last_exec,
        'executions': executions
    }

    if 'users' in images_to_upload:
        for user in list(images_to_upload['users'].keys()):
            for filename in list(dict(images_to_upload['users'][user]).keys()):
                image = images_to_upload['users'][user][filename]
                threading.Thread(target=saveImage, args=(
                    exec_id, user, filename, image['path'], image['link'],)).start()

    requests.put(url=ADMIN_CONFIG_ENDPOINT,
                 data=json.dumps({
                     "is_complete": True,
                     "config": config_data
                 }), headers=headers)


def save_logs(logs: dict):
    data = {
        "logs": logs
    }
    headers = {
        "Content-Type": "application/json",
    }
    try:
        req = requests.post(url=SAVE_LOGS_ENDPOINT,
                            data=json.dumps(data), headers=headers)
        status = req.json().get("status")
    except Exception as exception:
        LogsSaveError(exception)


def get_headers():
    # Deliberately OUTSIDE the try below: that block returns [] on any
    # exception, so a missing credential would be indistinguishable from a
    # healthy run that found nothing, and ingestion would stop silently.
    email, password = admin_credentials()
    data = {
        "email": email,
        "password": password
    }
    headers = {
        "Content-Type": "application/json",
    }
    try:
        req = requests.post(url=LOGIN_ENDPOINT,
                            data=json.dumps(data), headers=headers)
        token = req.json().get("jwtToken")
        if not token:
            return []
    except Exception as exception:
        return []

    headers["Authorization"] = 'Token ' + token

    return headers


def get_config(headers: dict):
    try:
        req = requests.get(ADMIN_CONFIG_ENDPOINT, headers=headers)

        config = req.json()

        last_fetched = float(config.get('last_fetched'))

        config['last_fetched'] = last_fetched

        if last_fetched == -1:
            dateToday = datetime.utcnow() - datetime(1970, 1, 1)
            dateBefore = dateToday - timedelta(weeks=12)

            config['last_fetched'] = dateBefore.total_seconds()

        config['last_exec'] = int(config.get('last_exec'))
    except Exception as e:
        print(e)
        config = {
            "executions": {},
            "last_fetched": str(time.time()),
            "last_exec": -1
        }

    return config


def get_exec():
    data = {
        "status": "200"
    }
    headers = {
        "Content-Type": "application/json",
    }
    try:
        req = requests.post(url=CREATE_EXECUTION_ENDPOINT,
                            data=json.dumps(data), headers=headers)
        exec_id = req.json().get("id")

        return exec_id
    except Exception as exception:
        LogsSaveError(exception)


def get_admin_accounts(headers: dict):
    try:
        req = requests.get(url=ADMIN_ACCOUNTS_ENDPOINT, headers=headers)
        accounts_data = req.json()
        if (not type(accounts_data) == list and accounts_data != []):
            raise Exception("No admin account returned from the API")
    except Exception as exception:
        NoAdminAccountError(exception)

    return accounts_data

@retry(stop=stop_after_attempt(3), wait=wait_fixed(10))
def save_events(headers: dict, events, exec_id, accounts):
    try:

        if len(events["events"]) == 0:
            """prev_log = Logs.objects.filter(execution_id=exec_id).first()
            if prev_log:
                prev_log.delete()

            log = Logs.objects.create(
                scraped_at=datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                number_of_new_events=0,
                accounts_list=str(accounts),
                execution_id=exec_id,
                status="Completed",
            )

            log.save()"""

            log_step_progressed(f"No events to save for {str(accounts)}")

            return 0
        else:
            freshHeaders = get_headers()

            res = requests.post(url=ADMIN_CREATE_EVENT_ENDPOINT,
                                data=json.dumps(events), headers=freshHeaders)

            resBody = res.json()

            print("Event creation response: ", resBody)

            """prev_log = Logs.objects.filter(execution_id=exec_id).first()
            if prev_log:
                prev_log.delete()"""

            if resBody.get("status") == "success":
                """log = Logs.objects.create(
                    scraped_at=datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                    number_of_new_events=len(events["events"]),
                    accounts_list=str(accounts),
                    execution_id=exec_id,
                    status="Completed"
                )

                log.save()"""

                numEventsSaved = len(list(resBody.get("data")))

                log_step_completed(f"Successfully saved {numEventsSaved} events...")

                return len(list(resBody.get("data")))
            else:
                """log = Logs.objects.create(
                    scraped_at=datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                    number_of_new_events=0,
                    accounts_list=str(accounts),
                    execution_id=exec_id,
                    status="Failed"
                )

                log.save()"""

                #TODO #7: debug main reasons event saving is failing on BE; (look at relevant EP code and make edits there first!); Add logs for this into db
                ###
                log_step_failed(f"Failed to save an event {str(resBody)}")
                logger.debug("\n Event saving failed: "+str(resBody));
            
                raise Exception

            return 0
    except Exception as exception:
        error_message = f"Failed to save events: {str(exception)}"
        traceback_info = traceback.format_exc()
        log_step_failed(f"{error_message}\nTraceback:\n{traceback_info}")
        logger.debug("\n Error during saving of events: "+str(exception))
        raise exception

@retry(stop=stop_after_attempt(3), wait=wait_fixed(10))
def save_events_from_dashboard(headers: dict, events, exec_id, accounts):
    try:

        if len(events["events"]) == 0:

            log_step_progressed(f"No events to save for {str(accounts)}")

            return []
        else:
            freshHeaders = get_headers()

            res = requests.post(url=ADMIN_CREATE_EVENT_ENDPOINT,
                                data=json.dumps(events), headers=freshHeaders)

            resBody = res.json()


            if resBody.get("status") == "success":

                numEventsSaved = len(list(resBody.get("data")))

                log_step_completed(f"Successfully saved {numEventsSaved} events...")

                return list(resBody.get("data"))
            else:

                #TODO #7: debug main reasons event saving is failing on BE; (look at relevant EP code and make edits there first!); Add logs for this into db
                ###
                log_step_failed(f"Failed to save an event {str(resBody)}")
                logger.debug("\n Event saving failed: "+str(resBody));
            
                raise Exception

            return []
    except Exception as exception:
        error_message = f"Failed to save events: {str(exception)}"
        traceback_info = traceback.format_exc()
        log_step_failed(f"{error_message}\nTraceback:\n{traceback_info}")
        logger.debug("\n Error during saving of events: "+str(exception))
        raise exception

# (forced_label_and_save_with_instagram_data removed - dead code. The old inline dedupe was replaced by the
#  detect_duplicates command + EventMatch review; the old manual-add labeler
#  was replaced by extraction.extract_events + post_ingest.build_payloads.)

def forced_label_and_save(account: str, exec_id: str, output_file_path: str, image_url: str, headers: dict, for_location: str = None):
    try:
        # Check if the image URL is blacklisted
        if is_link_blacklisted(image_url):
            log_step_completed(f"Skipping blacklisted image: {image_url}")
            return []
            
        user = account
        timestamp = timezone.now()
            
        events = []

        eventData = None

        caption = ""
        biography = ""
        externalUrl = ""

        uploaded_image_url = saveImage(exec_id, user, output_file_path, image_url, "lafaslist.com")

        response = label_using_gpt4(uploaded_image_url,caption,biography,externalUrl)

        extractedData = response.choices[0].message.content

        extractedData = re.sub(r'```', '', extractedData)

        extractedData = re.sub(r'json||\n', '', extractedData)

        eventData = json.loads(extractedData)

        newEvent = {
            "exec_id": None,
            "poster": user,
            "venue": {
                "name": None,
                "address": None,
                "city": None,
                "state": None,
                "country": None
            },
            "name": None,
            "artist": None,
            "opener": "",
            "host": "",
            "promoter": "",
            "timestamp": (timezone.now() + timedelta(days=1)).strftime("%m-%d-%Y"),
            "startDate": (timezone.now() + timedelta(days=1)).strftime("%m-%d-%Y"),
            "startTime": None,
            "endDate": None,
            "endTime": None,
            "offering": "",
            "price": None,
            "ticket_link": None,
            "is_age_restricted": False,
            "orig_link": None,
            "orig_thumb": uploaded_image_url,
            "isEvent": False,
            "ageBarrier": None,
            "late": None,
            "linkInBio": False,
            "rsvpRequired": False,
            "numEvents": 1,
            "genres": None,
            "is_duplicate": False,
            "forLocation": for_location
        }

        missingFields = 0
        missingDataThreshold = 11
        hasEnoughData = False

        if eventData is not None:
            print("Event details WERE NOT None")
            logger.debug("\n Succesfully labelled event...")

            try:
                newEvent["isEvent"] = True

                if eventData["venue"] is not None:
                    newEvent["venue"]["name"] = eventData["venue"] 

                if eventData["overallAddress"] is not None:
                    newEvent["venue"]["address"] = eventData["overallAddress"] 
                else:
                    missingFields += 1

                if eventData["city"] is not None:
                    newEvent["venue"]["city"] = eventData["city"] 
                else:
                    missingFields += 1

                if eventData["state"] is not None:
                    newEvent["venue"]["state"] = eventData["state"] 
                else:
                    missingFields += 1

                if eventData["country"] is not None:
                    newEvent["venue"]["country"] = eventData["country"] 
                else:
                    missingFields += 1

                if eventData["eventName"] is not None:
                    newEvent["name"] = eventData["eventName"].lstrip('$')
                else:
                    missingFields += 1

                if eventData["artist"] is not None and len(eventData["artist"]) > 0:
                    newEvent["artist"] = eventData["artist"][0]
                else:
                    missingFields += 1

                if eventData["openers"] is not None and len(eventData["openers"]) > 0:
                    newEvent["opener"] = eventData["openers"][0]
                else:
                    missingFields += 1 

                if eventData["hosts"] is not None and len(eventData["hosts"]) > 0:
                    newEvent["host"] = eventData["hosts"][0]
                else:
                    missingFields += 1

                if eventData["promoters"] is not None and len(eventData["promoters"]) > 0:
                    newEvent["promoter"] = eventData["promoters"][0]
                else:
                    missingFields += 1

                if eventData["offerings"] is not None and len(eventData["offerings"]) > 0:
                    newEvent["offering"] = eventData["offerings"][0]
                else:
                    missingFields += 1

                if eventData["startDate"] is not None:
                    newEvent["startDate"] = eventData["startDate"]
                else:
                    missingFields += 1

                if eventData["startDate"] is not None:
                    newEvent["timestamp"] = eventData["startDate"]

                if eventData["endDate"] is not None:
                    newEvent["endDate"] = eventData["endDate"]

                if eventData["startTime"] is not None:
                    newEvent["startTime"] = eventData["startTime"]
                else:
                    missingFields += 1

                if eventData["endTime"] is not None:
                    newEvent["endTime"] = eventData["endTime"]

                if eventData["ageBarrier"] is not None:
                    newEvent["ageBarrier"] = eventData["ageBarrier"]

                if eventData["late"] is not None:
                    newEvent["late"] = eventData["late"]

                if eventData["linkInBio"] is not None:
                    newEvent["linkInBio"] = eventData["linkInBio"]

                if eventData["rsvpRequired"] is not None:
                    newEvent["rsvpRequired"] = eventData["rsvpRequired"]

                if eventData["numEvents"] is not None:
                    newEvent["numEvents"] = eventData["numEvents"]

                if eventData["price"] is not None:
                    newEvent["price"] = eventData["price"]
                else:
                    missingFields += 1

                if eventData["genres"] is not None:
                    newEvent["genres"] = eventData["genres"]

                hasEnoughData = True

            except Exception as e:
                print("Error extracting details: ",str(e))
                logger.debug("\n\n\n Error during details extraction: "+str(e))
                raise e
        else:
            print("Event details WERE None. Total events so far: ",len(events))
            
            logger.debug("\n Event details were NONE")

        logger.debug("An event found!")
        events.append(newEvent)

        try:
            eventsObj = {
                "events": events
            }

            try:
                saved_events = save_events_from_dashboard(headers, eventsObj, exec_id, [account])
                #update_last_run(account)

                return saved_events

            except Exception as e:
                logger.debug("\n\n\n\nError saving events: "+str(e)+"\n\n\n\n")
                raise e

        except Exception as e:
            print("An error occurred persisting the events: ",str(e))
            logger.debug("\n Events not persisted appropriately: "+str(e))
            raise e

    except Exception as e:
        print("An error occurred persisting the events!!: ",str(e))
        logger.debug("\n Events not persisted appropriately: "+str(e))
        raise e

# Ticket 2: post-level extraction for the NIGHTLY path.
#
# clean_label_and_save labels one image at a time, so a slide listing several
# events collapses into one and one event spread across slides can become
# several. This variant groups a post's slides back together and runs the same
# structured-output extraction the manual add-by-URL path uses, which returns
# an ARRAY of events plus a post_type classification.
#
# Gated OFF by default. The nightly run is the site's only source of events, so
# this ships dark and is enabled with STRUCTURED_BATCH_EXTRACTION=True only
# after validation against real posts.
STRUCTURED_BATCH_EXTRACTION = os.getenv(
    'STRUCTURED_BATCH_EXTRACTION', 'False').lower() in ('1', 'true', 'yes')


def clean_label_and_save_structured(account: str, exec_id: str, output_file_path: str,
                                    images_to_upload: dict, headers: dict,
                                    for_location: str = None):
    """One extraction per POST instead of per image. Returns events saved."""
    from .extraction import assign_roundup_slides, extract_events
    from .post_ingest import build_payloads, group_slides_by_post

    user = account
    per_account = (images_to_upload or {}).get('users', {}).get(account, {}) or {}
    posts = group_slides_by_post(dict(per_account))
    log_step_progressed(
        f"[STRUCTURED] {account}: {len(per_account)} images -> {len(posts)} posts")

    # Parse the account scrape file ONCE; the loop below only does dict lookups.
    context_by_shortcode = _load_post_contexts(output_file_path)

    from .scrape_speed import extraction_workers, map_workers, upload_workers

    def _label_post(item):
        shortcode, slides = item
        post_link = None
        try:
            from .extraction import ExtractionTerminalError
            upload_jobs = []
            for filename, image, slide in slides:
                post_link = post_link or image.get('link')
                if is_link_blacklisted(image.get('link')):
                    continue
                upload_jobs.append((filename, image, slide))

            def _upload(job):
                filename, image, slide = job
                hosted = saveImage(exec_id, user, filename, image.get('path'),
                                   image.get('link'))
                accepted = accept_hosted_url(hosted)
                if not accepted:
                    logger.warning("[STRUCTURED] upload failed for %s (%r)",
                                   filename, str(hosted)[:120])
                    return None
                return accepted, slide

            hosted_urls = []
            real_slides = []
            for uploaded in map_workers(upload_workers(), _upload, upload_jobs):
                if not uploaded:
                    continue
                accepted, slide = uploaded
                hosted_urls.append(accepted)
                real_slides.append(slide)

            if not hosted_urls:
                log_step_progressed(f"[STRUCTURED] no usable slides for {shortcode}")
                return {'kind': 'empty', 'payloads': [], 'link': None}

            caption, biography, external_url, post_date = context_by_shortcode.get(
                shortcode, ("", "", "", None))
            try:
                extraction = extract_events(
                    client, hosted_urls, caption=caption, biography=biography,
                    external_url=external_url, post_date=post_date)
            except ExtractionTerminalError as exc:
                # Length limit or request timeout. Do not call OpenAI again
                # this run. Blacklist the post so tomorrow does not either:
                # run 575 retried three length-capped posts forever because
                # LastRun never moved. The log names the post so it can be
                # cleared by hand if the token cap is raised later.
                logger.error(
                    "[EXTRACTION_%s] account=%s shortcode=%s link=%s marked "
                    "handled; not retrying. %s",
                    exc.kind.upper(), account, shortcode, post_link, exc,
                )
                if post_link:
                    blacklist_link(post_link)
                return {'kind': 'terminal', 'payloads': [], 'link': post_link}

            # Cover/outro guard, chunked verify on long roundups, and one
            # [SLIDE_PICKS] line. 2026-12-12 DgycaOejo0N.
            extraction = assign_roundup_slides(
                client, extraction, hosted_urls, shortcode=shortcode,
                real_slide_indexes=real_slides)

            payloads = build_payloads(
                extraction, shortcode=shortcode,
                post_link=post_link or f"https://www.instagram.com/p/{shortcode}/",
                slide_urls=hosted_urls, for_location=for_location,
                poster=account, real_slide_indexes=real_slides,
                caption=caption)
            for payload in payloads:
                payload['exec_id'] = exec_id

            logger.info(
                "[STRUCTURED] account=%r shortcode=%r slides=%d post_type=%r events=%d",
                account, shortcode, len(hosted_urls), extraction.post_type, len(payloads))
            return {'kind': 'ok', 'payloads': payloads, 'link': post_link}
        except Exception as exc:  # one bad post must not kill the account
            log_step_failed(f"[STRUCTURED] {shortcode} failed: {exc}\n{traceback.format_exc()}")
            return {'kind': 'error', 'payloads': [], 'link': post_link}

    # EXTRACTION_WORKERS (default 5) posts at a time. One worker stays on
    # this thread so a single-post account does not leave the DB transaction.
    results = map_workers(extraction_workers(), _label_post, list(posts.items()))

    events = []
    processed_links = []
    post_errors = 0
    terminal = 0
    for result in results:
        if result['kind'] == 'error':
            post_errors += 1
            continue
        if result['kind'] == 'terminal':
            terminal += 1
            continue
        events.extend(result['payloads'])
        if result.get('link') and result['payloads']:
            processed_links.append(result['link'])

    if not events:
        # Hard errors (OpenAI down, unreadable file) must not move LastRun.
        # A length/timeout failure is terminal: the post is blacklisted above,
        # so advancing LastRun does not retry it forever and does not block
        # the rest of the account.
        if post_errors and terminal + post_errors == len(posts) and not any(
                r['kind'] == 'empty' for r in results):
            if post_errors == len(posts):
                log_step_failed(f"[STRUCTURED] all {post_errors} posts failed for "
                                f"{account}; NOT advancing LastRun")
                return 0
            if post_errors and not any(r['kind'] in ('ok', 'empty') for r in results):
                log_step_failed(
                    f"[STRUCTURED] {post_errors} posts failed and {terminal} "
                    f"hit the length/timeout cap for {account}; NOT advancing LastRun"
                )
                return 0
        log_step_progressed(f"[STRUCTURED] no events to save for {account}")
        # A successfully-processed-but-empty night still advances LastRun; the
        # legacy path always did, and skipping it re-downloads and re-bills the
        # same posts to OpenAI every night.
        update_last_run(account)
        return 0
    try:
        saved = save_events(headers, {"events": events}, exec_id, [account])
    except Exception as exc:
        # Save FAILED: do NOT advance LastRun and do NOT mark the posts as
        # processed — the legacy path retried these next night, and advancing
        # here would silently lose the whole night with no retry.
        logger.error(f"[STRUCTURED] error saving events for {account}: {exc}")
        return 0

    update_last_run(account)
    # Mark posts processed in the same ledger the legacy path uses
    # (blacklist_link doubles as the "already seen" marker that
    # is_link_blacklisted checks). Without this, running structured for a
    # while and switching back would re-upload and re-bill every post.
    for link in processed_links:
        try:
            blacklist_link(link)
        except Exception:
            logger.warning("[STRUCTURED] could not mark %s processed", link)
    return saved


def _load_post_contexts(output_file_path):
    """{shortcode: (caption, biography, external_url, post_date)} from the
    scrape file. post_date is the publish moment as an ISO string (or None):
    it anchors relative dates in the extraction prompt, because "this week"
    means the week the post went up, not the night it is scraped.

    Parsed once per account. The caption drives post_type classification and
    date resolution, so a missing scrape file degrades a whole night's
    extraction — log it loudly rather than returning silently.
    """
    contexts = {}

    def _ctx(item):
        # published_at is the real publish time (see create_image_object);
        # taken_at_timestamp is only the scrape moment and is the fallback
        # for files written before published_at existed.
        ts = parse_item_timestamp_to_float(item.get("published_at")
                                           or item.get("taken_at_timestamp")
                                           or item.get("timestamp"))
        return (item.get("caption") or "",
                item.get("biography") or "",
                item.get("externalUrl") or "",
                _unix_ts_to_iso_z(ts) if ts else None)

    try:
        with open(output_file_path, "r") as handle:
            for item in json.loads(handle.read()):
                code = item.get("shortcode")
                if code and code not in contexts:
                    contexts[code] = _ctx(item)
                # Child slides "SC__0" must also resolve for parent "SC".
                parent = item.get("parent_shortcode")
                if parent and parent not in contexts:
                    contexts[parent] = _ctx(item)
    except Exception as exc:
        logger.warning("[STRUCTURED] could not read post contexts from %s: %s",
                       output_file_path, exc)
    return contexts


def clean_label_and_save(account: str, exec_id: str, output_file_path: str, images_to_upload: list, headers: dict, for_location: str = None):
    # Ticket 2: post-level extraction, off unless explicitly enabled. See
    # clean_label_and_save_structured for why this ships dark.
    if STRUCTURED_BATCH_EXTRACTION:
        return clean_label_and_save_structured(
            account, exec_id, output_file_path, images_to_upload, headers,
            for_location)

    user = account
    timestamp = timezone.now()
    events = []
    # Change from a set to a dictionary that maps event properties to their index in the events list
    
    # Track events by their image link to identify duplicates
    events_by_link = {}
    
    if 'users' in images_to_upload:
        if user in list(images_to_upload['users'].keys()):
            for filename in list(dict(images_to_upload['users'][account]).keys()):
                try:
                    image = images_to_upload['users'][account][filename]
                    logger.debug("\n Image to save: "+str(image))
                    
                    # Check if the image link is blacklisted
                    if is_link_blacklisted(image['link']):
                        log_step_completed(f"Skipping blacklisted image: {image['link']}")
                        continue
                    
                    log_step_progressed(f"An image being uploaded to the cloud: {filename}")

                    # Post identity for the upsert. `filename` is the child
                    # shortcode process_post assigned ("{shortcode}__{idx}" for
                    # a carousel slide, plain "{shortcode}" otherwise).
                    _batch_shortcode, _batch_slide = split_child_shortcode(filename)

                    image_url = saveImage(
                        exec_id, user, filename, image['path'], image['link'])
                    logger.debug("\n Image URL: "+str(image_url))

                    eventData = None
                
                    with open(output_file_path, "r") as data:
                        images_data = json.loads(data.read())

                    caption = ""
                    biography = ""
                    externalUrl = ""

                    for index, img in enumerate(images_data):
                        if img["shortcode"] == filename:
                            caption = img["caption"]
                            biography = img["biography"]
                            externalUrl = img["externalUrl"]

                    response = label_using_gpt4(image_url,caption,biography,externalUrl)
                    extractedData = response.choices[0].message.content
                    extractedData = re.sub(r'```', '', extractedData)
                    extractedData = re.sub(r'json||\n', '', extractedData)
                    eventData = json.loads(extractedData)

                    newEvent = {
                        "exec_id": exec_id,
                        "poster": user,
                        "venue": {
                            "name": None,
                            "address": None,
                            "city": None,
                            "state": None,
                            "country": None
                        },
                        "name": None,
                        "artist": None,
                        "opener": "",
                        "host": "",
                        "promoter": "",
                        "timestamp": str(timestamp),
                        "startDate": None,
                        "startTime": None,
                        "endDate": None,
                        "endTime": None,
                        "offering": "",
                        "price": None,
                        "ticket_link": image['link'],
                        "is_age_restricted": False,
                        "orig_link": image['link'],
                        "orig_thumb": image_url,
                        "isEvent": False,
                        "ageBarrier": None,
                        "late": None,
                        "linkInBio": False,
                        "rsvpRequired": False,
                        "numEvents": 1,
                        "genres": None,
                        "is_duplicate": False,
                        "duplicate_link": None,
                        "forLocation": for_location,
                        # Ticket 2: carry the post identity through to the API.
                        # process_post already keys carousel slides as
                        # "{shortcode}__{idx}", but that only ever named local
                        # files — it never reached the DB, so every re-scrape
                        # INSERTed again (23,355 surplus rows in production).
                        # Sending these lets AdminEvent.post build a positional
                        # source_key and upsert instead.
                        "shortcode": _batch_shortcode,
                        "sourceSlideIndex": _batch_slide,
                    }

                    missingFields = 0
                    missingDataThreshold = 11
                    hasEnoughData = False

                    if eventData is not None:
                        print("Event details WERE NOT None")
                        logger.debug("\n Succesfully labelled event...")

                        try:
                            if eventData["isEvent"] is not None:
                                newEvent["isEvent"] = eventData["isEvent"]

                            if eventData["venue"] is not None:
                                newEvent["venue"]["name"] = eventData["venue"] 

                            if eventData["overallAddress"] is not None:
                                newEvent["venue"]["address"] = eventData["overallAddress"] 
                            else:
                                missingFields += 1

                            if eventData["city"] is not None:
                                newEvent["venue"]["city"] = eventData["city"] 
                            else:
                                missingFields += 1

                            if eventData["state"] is not None:
                                newEvent["venue"]["state"] = eventData["state"] 
                            else:
                                missingFields += 1

                            if eventData["country"] is not None:
                                newEvent["venue"]["country"] = eventData["country"] 
                            else:
                                missingFields += 1

                            if eventData["eventName"] is not None:
                                newEvent["name"] = eventData["eventName"].lstrip('$')
                            else:
                                missingFields += 1

                            if eventData["artist"] is not None and len(eventData["artist"]) > 0:
                                newEvent["artist"] = eventData["artist"][0]
                            else:
                                missingFields += 1

                            if eventData["openers"] is not None and len(eventData["openers"]) > 0:
                                newEvent["opener"] = eventData["openers"][0]
                            else:
                                missingFields += 1 

                            if eventData["hosts"] is not None and len(eventData["hosts"]) > 0:
                                newEvent["host"] = eventData["hosts"][0]
                            else:
                                missingFields += 1

                            if eventData["promoters"] is not None and len(eventData["promoters"]) > 0:
                                newEvent["promoter"] = eventData["promoters"][0]
                            else:
                                missingFields += 1

                            if eventData["offerings"] is not None and len(eventData["offerings"]) > 0:
                                newEvent["offering"] = eventData["offerings"][0]
                            else:
                                missingFields += 1

                            if eventData["startDate"] is not None:
                                newEvent["startDate"] = eventData["startDate"]
                            else:
                                missingFields += 1

                            if eventData["startDate"] is not None:
                                newEvent["timestamp"] = eventData["startDate"]

                            if eventData["endDate"] is not None:
                                newEvent["endDate"] = eventData["endDate"]

                            if eventData["startTime"] is not None:
                                newEvent["startTime"] = eventData["startTime"]
                            else:
                                missingFields += 1

                            if eventData["endTime"] is not None:
                                newEvent["endTime"] = eventData["endTime"]

                            if eventData["ageBarrier"] is not None:
                                newEvent["ageBarrier"] = eventData["ageBarrier"]

                            if eventData["late"] is not None:
                                newEvent["late"] = eventData["late"]

                            if eventData["linkInBio"] is not None:
                                newEvent["linkInBio"] = eventData["linkInBio"]

                            if eventData["rsvpRequired"] is not None:
                                newEvent["rsvpRequired"] = eventData["rsvpRequired"]

                            if eventData["numEvents"] is not None:
                                newEvent["numEvents"] = eventData["numEvents"]

                            if eventData["price"] is not None:
                                newEvent["price"] = eventData["price"]
                            else:
                                missingFields += 1

                            if eventData["genres"] is not None:
                                newEvent["genres"] = eventData["genres"]

                            hasEnoughData = missingFields < missingDataThreshold

                        except Exception as e:
                            print("Error extracting details: ",str(e))
                            logger.debug("\n\n\n Error during details extraction: "+str(e))
                    else:
                        print("Event details WERE None. Total events so far: ",len(events))
                        logger.debug("\n Event details were NONE")

                    # Check for event with same image link
                    image_link = image['link']

                    
                    is_story_image = filename.startswith("story_")

                    if newEvent["isEvent"] and hasEnoughData:
                        # Count non-null fields to determine which event has more data
                        #non_null_count = sum(1 for value in newEvent.values() if value is not None)
                        
                        if eventData["textPieces"] is not None:
                            non_null_count = eventData["textPieces"]
                        else:
                            non_null_count = 0

                        if image_link in events_by_link:
                            existing_event = events_by_link[image_link]["event"]
                            existing_non_null_count = events_by_link[image_link]["non_null_count"]
                            
                            if non_null_count > existing_non_null_count:
                                # Current event has more data, mark the existing one as duplicate
                                existing_event["is_duplicate"] = True
                                existing_event["duplicate_link"] = image_link
                                
                                # Replace with current event as primary
                                events_by_link[image_link] = {
                                    "event": newEvent,
                                    "non_null_count": non_null_count
                                }
                                logger.info(
                                    "[CAROUSEL_TEXT_PREF] WIN | account=%r filename=%r "
                                    "textPieces_new=%d > textPieces_existing=%d link=%r — "
                                    "new slide replaces old as primary",
                                    account, filename, non_null_count, existing_non_null_count, image_link,
                                )
                                log_step_progressed(f"Better version of duplicate event found: {filename}")
                            else:
                                # Current event has less data, mark it as duplicate
                                newEvent["is_duplicate"] = True
                                newEvent["duplicate_link"] = image_link
                                logger.info(
                                    "[CAROUSEL_TEXT_PREF] LOSS | account=%r filename=%r "
                                    "textPieces_new=%d <= textPieces_existing=%d link=%r — "
                                    "existing slide kept as primary",
                                    account, filename, non_null_count, existing_non_null_count, image_link,
                                )
                                log_step_progressed(f"Marking as duplicate event: {filename}")
                        else:
                            # First encounter of this image link
                            events_by_link[image_link] = {
                                "event": newEvent,
                                "non_null_count": non_null_count
                            }

                            # Add this link to the blacklisted links collection
                            blacklist_link(image_link)

                            logger.info(
                                "[CAROUSEL_TEXT_PREF] FIRST_SEEN | account=%r filename=%r "
                                "textPieces=%d link=%r — recorded as first candidate for this post",
                                account, filename, non_null_count, image_link,
                            )
                            log_step_progressed(f"New unique event found: {filename}")

                        if is_story_image:
                            logger.info(
                                "[STORY_EVENT_EXTRACTED] account=%r filename=%r "
                                "name=%r startDate=%r venue=%r is_duplicate=%s",
                                account, filename,
                                newEvent.get("name"),
                                newEvent.get("startDate"),
                                newEvent.get("venue", {}).get("address"),
                                newEvent.get("is_duplicate"),
                            )
                        
                        # NOTE (Ticket 1): the old inline duplicate flagging that
                        # lived here is intentionally disabled. It used is_similar
                        # — OR-logic over four loose thresholds (name/address/
                        # artist >= 40, date >= 90) — which over-flagged real
                        # events, and is_event_duplicate_in_db, which read a
                        # non-existent Event.address and always failed. Because
                        # flagging happened at ingest with no review, wrongly
                        # hidden events had no recovery path.
                        #
                        # Duplicate handling now lives in the review pipeline:
                        # the `detect_duplicates` command surfaces exact re-scrape
                        # and fuzzy cross-post pairs as EventMatch rows, and the
                        # owner confirms each on /admin/duplicates. Ingest saves
                        # events un-suppressed; source_key upsert already prevents
                        # re-scrape duplicates.

                    # Always add the event to the list (whether it's a duplicate or not)
                    events.append(newEvent)
                    
                except Exception as e:
                    error_message = f"An error occurred while labelling {filename}: {str(e)}"
                    traceback_info = traceback.format_exc()
                    log_step_failed(f"{error_message}\nTraceback:\n{traceback_info}")
                    print("An error occurred while labelling: ",str(e))
                    logger.debug("\n Error during labelling post: "+str(e))
            
            try:
                eventsObj = {
                    "events": events
                }

                try:
                    num_saved_events = save_events(headers, eventsObj, exec_id, [account])
                    update_last_run(account)
                    return num_saved_events
                except Exception as e:
                    logger.debug("\n\n\n\nError saving events: "+str(e)+"\n\n\n\n")
                    return 0

                logger.debug("\n Events persisted appropriately ")
            except Exception as e:
                print("An error occurred persisting the events: ",str(e))
                logger.debug("\n Events not persisted appropriately: "+str(e))
                return 0


def temporarySaveToServer(exec_id: str, execution: dict, images_to_upload: dict, existing_config: dict, headers: dict, output_file_path: str, accounts: list):
    executions = {}
    last_exec = -1

    print("Existing config: ",existing_config)

    try:
        if 'executions' in existing_config:
            executions = existing_config['executions']

        if 'last_exec' in existing_config:
            last_exec = existing_config['last_exec']

        executions = {}

        executions[exec_id] = execution

        config_data = {
            "last_fetched": int(time.time()),
            'last_exec': last_exec,
            'executions': executions
        }

        timestamp = datetime.now()
        #timestamp = timestamp + timedelta(days=10)

        events = []
        if 'users' in images_to_upload:
            for user in list(images_to_upload['users'].keys()):
                for filename in list(dict(images_to_upload['users'][user]).keys()):
                    image = images_to_upload['users'][user][filename]

                    logger.debug("\n Image to save: "+str(image))

                    image_url = saveImage(
                        exec_id, user, filename, image['path'], image['link'])

                    logger.debug("\n Image URL: "+str(image_url))

                    eventData = None

                    try:
                        with open(output_file_path, "r") as data:
                            images_data = json.loads(data.read())

                        caption = ""
                        biography = ""
                        externalUrl = ""

                        for index, img in enumerate(images_data):
                            #print("File name: ",filename,"\n\n")
                            #print("Image url: ",image_url,"\n\n")
                            #print("Image datum: ",img,"\n\n\n")
                            if img["shortcode"] == filename:
                                caption = img["caption"]
                                biography = img["biography"]
                                externalUrl = img["externalUrl"]

                        response = label_using_gpt4(image_url,caption,biography,externalUrl)

                        extractedData = response.choices[0].message.content

                        extractedData = re.sub(r'```', '', extractedData)

                        extractedData = re.sub(r'json||\n', '', extractedData)

                        eventData = json.loads(extractedData)

                    except Exception as e:
                        print("An error occurred while labelling: ",str(e))
                        logger.debug("\n Error during labelling post: "+str(e))
                        


                    newEvent = {
                        "exec_id": exec_id,
                        "poster": user,
                        "venue": {
                            "name": None,
                            "address": None,
                            "city": None,
                            "state": None,
                            "country": None
                        },
                        "name": None,
                        "artist": None,
                        "opener": "",
                        "host": "",
                        "promoter": "",
                        "timestamp": str(timestamp),
                        "startDate": None,
                        "startTime": None,
                        "endDate": None,
                        "endTime": None,
                        "offering": "",
                        "price": None,
                        "ticket_link": image['link'],
                        "is_age_restricted": False,
                        "orig_link": image['link'],
                        "orig_thumb": image_url,
                        "isEvent": False,
                        "ageBarrier": None,
                        "late": None,
                        "linkInBio": False,
                        "rsvpRequired": False,
                        "numEvents": 1,
                        "forLocation": None
                    }

                    if eventData is not None:
                        print("Event details WERE NOT None")
                        logger.debug("\n Succesfully labelled event")
                        try:
                            if eventData["isEvent"] is not None:
                                newEvent["isEvent"] = eventData["isEvent"] 

                            if eventData["venue"] is not None:
                                newEvent["venue"]["name"] = eventData["venue"] 

                            if eventData["overallAddress"] is not None:
                                newEvent["venue"]["address"] = eventData["overallAddress"] 

                            if eventData["city"] is not None:
                                newEvent["venue"]["city"] = eventData["city"] 

                            if eventData["state"] is not None:
                                newEvent["venue"]["state"] = eventData["state"] 

                            if eventData["country"] is not None:
                                newEvent["venue"]["country"] = eventData["country"] 

                            if eventData["eventName"] is not None:
                                newEvent["name"] = eventData["eventName"].lstrip('$') 

                            if eventData["artist"] is not None and len(eventData["artist"]) > 0:
                                newEvent["artist"] = eventData["artist"][0] 

                            if eventData["openers"] is not None and len(eventData["openers"]) > 0:
                                newEvent["opener"] = eventData["openers"][0] 

                            if eventData["hosts"] is not None and len(eventData["hosts"]) > 0:
                                newEvent["host"] = eventData["hosts"][0] 

                            if eventData["promoters"] is not None and len(eventData["promoters"]) > 0:
                                newEvent["promoter"] = eventData["promoters"][0] 

                            if eventData["offerings"] is not None and len(eventData["offerings"]) > 0:
                                newEvent["offering"] = eventData["offerings"][0] 

                            if eventData["startDate"] is not None:
                                newEvent["startDate"] = eventData["startDate"] 

                            if eventData["startDate"] is not None:
                                newEvent["timestamp"] = eventData["startDate"] 

                            if eventData["endDate"] is not None:
                                newEvent["endDate"] = eventData["endDate"] 

                            if eventData["startTime"] is not None:
                                newEvent["startTime"] = eventData["startTime"] 

                            if eventData["endTime"] is not None:
                                newEvent["endTime"] = eventData["endTime"] 

                            if eventData["ageBarrier"] is not None:
                                newEvent["ageBarrier"] = eventData["ageBarrier"] 

                            if eventData["late"] is not None:
                                newEvent["late"] = eventData["late"] 

                            if eventData["linkInBio"] is not None:
                                newEvent["linkInBio"] = eventData["linkInBio"] 

                            if eventData["rsvpRequired"] is not None:
                                newEvent["rsvpRequired"] = eventData["rsvpRequired"] 

                            if eventData["numEvents"] is not None:
                                newEvent["numEvents"] = eventData["numEvents"] 

                            if eventData["price"] is not None:
                                newEvent["price"] = eventData["price"] 

                            #print("New event now: ",newEvent,"\n\n\n")
                            #print("Total events so far: ",len(events))
                        except Exception as e:
                            print("Error extracting details: ",str(e))
                            logger.debug("\n Error during details extraction: "+str(e))
                    else:
                        print("Event details WERE None. Total events so far: ",len(events))
                        logger.debug("\n Event details were NONE")

                    if newEvent["isEvent"] == True:
                        print("An event found!")
                        events.append(newEvent)

        try:
            eventsObj = {
                "events": events
            }

            try:
                save_events(headers, eventsObj, exec_id, accounts)
                for account in accounts:
                    update_last_run(account)

            except Exception as e:
                logger.debug("\n\n\n\nError saving events: "+str(e)+"\n\n\n\n")

            prettyJSON = json.dumps(config_data, indent=2)

            print("Config Data: ",prettyJSON)

            requests.put(url=ADMIN_CONFIG_ENDPOINT,
                         data=json.dumps({
                             "is_complete": True,
                             "config": config_data
                         }), headers=headers)

            logger.debug("\n Events persisted appropriately ")
        except Exception as e:
            print("An error occurred persisting the events: ",str(e))
            logger.debug("\n Events not persisted appropriately: "+str(e))
    except Exception as e:
        print("An error occurred labelling+persisting the events: ",str(e))
        logger.debug("\n Events not labelled+persisted appropriately: "+str(e))


# def saveImages(savedEventIDs, imagesToUpload):
#     for i in range(len(imagesToUpload)):
#         imagePath = imagesToUpload[i]
#         imgB64Str = ""
#         with open(imagePath, "rb") as img_file:
#             imgB64Str = base64.b64encode(img_file.read())

#         requests.post(url=IMAGE_UPLOAD_CLOUD_FUNCTION_URL,
#                       data={
#                           "event_id": savedEventIDs[i],
#                           "image": imgB64Str
#                       })

@retry(stop=stop_after_attempt(3), wait=wait_fixed(10))
def saveImage(exec_id: str, user: str, filename: str, imagePath: str, link: str):
    from .scrape_run_stats import phase_begin, phase_end
    from .scrape_speed import limit
    # The semaphore caps parallel slide uploads (SLIDE_UPLOAD_WORKERS,
    # default 5) across accounts. 2026-12-13: ~540 uploads at 1.2s each.
    with limit('upload'):
        phase_begin('uploads')
        try:
            return _save_image_body(exec_id, user, filename, imagePath, link)
        finally:
            phase_end('uploads')


def _save_image_body(exec_id, user, filename, imagePath, link):
    imgB64Str = ""
    with open(imagePath, "rb") as img_file:
        image_bytes = img_file.read()
        imgB64Str = base64.b64encode(image_bytes)

        os.remove(imagePath)

    # 2026-11-28: printing imgB64Str wrote 3.06 GiB into run_scrape.log in one
    # night (5,134 flyers, 99.9% of the file). Those prints were leftover debug
    # from 2025-01-30 and came in unchanged with PR #50. The upload below still
    # sends the payload; this line is filename, link, user, byte size, exec_id.
    logger.info(
        "saveImage filename=%s link=%s user=%s bytes=%s exec_id=%s",
        filename, link, user, len(image_bytes), exec_id,
    )

    imageReq = requests.post(url=IMAGE_UPLOAD_CLOUD_FUNCTION_URL,
                             data={
                                 "exec_id": exec_id,
                                 "user": user.replace(".","-"),
                                 "filename": filename,
                                 "image": imgB64Str,
                                 "link": link
                             })

    log_step_progressed(f"Cloud Image Upload result for {filename}: {imageReq.text}")
    logger.debug("Cloud Image Upload result: "+ imageReq.text)

    return imageReq.text


def scrape_using_insta_api():
    """
        Yet to be implemented
    """
    pass

def is_link_blacklisted(link):
    """
    Check if a link is in the blacklist table.
    
    Args:
        link (str): The URL to check
        
    Returns:
        bool: True if the link is blacklisted, False otherwise
    """
    from .scrape_run_stats import run_db_write
    try:
        return run_db_write(lambda: BlacklistedLink.objects.filter(url=link).exists())
    except Exception as e:
        logger.error(f"Error checking blacklisted link: {str(e)}")
        return False

def blacklist_link(link):
    """
    Add a link to the blacklist table.
    
    Args:
        link (str): The URL to blacklist
    """
    from .scrape_run_stats import run_db_write
    try:
        run_db_write(lambda: BlacklistedLink.objects.create(url=link))
    except Exception as e:
        logger.error(f"Error blacklisting link: {str(e)}")

# (is_event_duplicate_in_db removed - dead code. The old inline dedupe was replaced by the
#  detect_duplicates command + EventMatch review; the old manual-add labeler
#  was replaced by extraction.extract_events + post_ingest.build_payloads.)
