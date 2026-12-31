import pyrebase
from rest_framework.decorators import api_view
from rest_framework.views import APIView

from .models import Account, LastRun, Logs, Keywords, UserFeedback, GeocodingCache, AccountDetail, DETAIL_FIELD_CHOICES, LIST_DETAIL_FIELDS
from .city_registry import (
    coverage_radius_miles_from_request,
    create_served_city, list_served_cities, serialize_city,
    update_served_city,
)
from .gazetteer_suggest import (
    km_to_miles,
    merge_alias_suggestion_lists,
    radius_miles_from_m,
    resolve_coverage_radius_m,
    suggest_osm_aliases,
)
from .places_suggest import suggest_neighborhood_aliases
from .script_forms import (
    expand_missing_script_forms,
    local_places_language_codes,
    script_fill_language_codes,
    scripts_added_count,
)
from event.models import Execution, Feedback
from .serializers import AccountSerializer, LogsSerializer, KeywordsSerializer, UserFeedbackSerializer, GeocodingCacheSerializer, AccountDetailSerializer
from event.serializers import EventSerializer, ExecutionSerializer, FeedbackSerializer

from event_tracker_api.response import *
from event_tracker_api.modules import update_data_persistence_value, get_data_persistence_value
from event_tracker_api.validator import Validator

from c_auth.authentication import get_uid_from_token

from .scraper import *
from .session import *
from .constants import *
from .run_state import live_run_exists, reap_stale_runs

# Ticket 2 — post-level carousel extraction.
# `client` from scraper is the OpenAI client, but create_event_from_instagram_link
# rebinds `client` to an ApifyClient locally, so alias it to stay reachable.
from .scraper import client as openai_client
from .extraction import assign_roundup_slides, extract_events
from .post_ingest import (build_payloads, fast_download, mirror_slides,
                          post_shortcode, shortcode_from_url, slide_image_urls)

import base64
import os
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed

from datetime import datetime
import json

import subprocess
import sys

from threading import Thread

from django.conf import settings

import logging
logger = logging.getLogger('django')

from dotenv import load_dotenv
from apify_client import ApifyClient

# Load environment variables from .env.local
load_dotenv(dotenv_path=os.path.join(settings.BASE_DIR, '.env.local'))

validator = Validator()

# Google Maps API configuration
GOOGLE_MAPS_API_KEY = os.getenv('GOOGLE_MAPS_API_KEY')


def _load_firebase_service_account():
    service_account_path = os.getenv(
        "FIREBASE_SERVICE_ACCOUNT_PATH",
        "firebase-service-account.json",
    )
    if not os.path.isabs(service_account_path):
        service_account_path = os.path.join(settings.BASE_DIR, service_account_path)
    if not os.path.exists(service_account_path):
        raise FileNotFoundError(
            f"Firebase service account file not found at {service_account_path}. "
            "Copy firebase-service-account.example.json and set FIREBASE_SERVICE_ACCOUNT_PATH."
        )
    with open(service_account_path, "r") as service_account_file:
        return json.load(service_account_file)


config = {
    "apiKey": os.getenv("FIREBASE_API_KEY"),
    "authDomain": os.getenv("FIREBASE_AUTH_DOMAIN"),
    "databaseURL": os.getenv("FIREBASE_DATABASE_URL"),
    "projectId": os.getenv("FIREBASE_PROJECT_ID"),
    "storageBucket": os.getenv("FIREBASE_STORAGE_BUCKET"),
    "serviceAccount": _load_firebase_service_account(),
}

firebase = pyrebase.initialize_app(config)

db = firebase.database()


@api_view(["POST"])
def add_user(request):
    users = request.data.get("users")
    token = request.headers.get("Authorization")
    uid = get_uid_from_token(token=token)

    if validator.is_missing([users, uid]):
        return MissingInformation()
    if not validator.is_valid([[users, list]]):
        return InvalidParameters()

    try:
        user_accounts = []
        for user in users:
            _user = user.get("user")
            is_personal = user.get("is_personal")
            for_location = user.get("for_location")
            user_account = Account.objects.create(
                user=_user,
                is_personal=is_personal,
                created_by=uid,
                forLocation=for_location
            )
            user_account.save()
            user_accounts.append(user_account)

        user_account_serializer = AccountSerializer(user_accounts, many=True)

        response_data = user_account_serializer.data
        return Success(response_data, status=True)

    except:
        return ServerProcessingError()


class AdminAccounts(APIView):
    def get(self, request, format=None):
        token = request.headers.get("Authorization")
        uid = get_uid_from_token(token=token)

        logger.debug("\n\n\n\nGetting the users!")

        try:
            user_accounts = list(Account.objects.filter(
                created_by=uid,
            ).exclude(id=uid).all())

            # Prefetch LastRun by username once for the list (LAF-104).
            usernames = [a.user for a in user_accounts if a.user]
            last_runs = {}
            if usernames:
                for row in LastRun.objects.filter(account__in=usernames):
                    last_runs[row.account] = row.last_run

            user_accounts_serializer = AccountSerializer(
                user_accounts,
                many=True,
                context={'last_runs': last_runs},
            )

            response_data = user_accounts_serializer.data
            return Success(response_data)

        except:
            return ServerProcessingError()

    def put(self, request, format=None):
        """Update per-account track_feed / track_stories (Manage Accounts toggles)."""
        account_id = request.data.get("id")
        if validator.is_missing([account_id]):
            return MissingInformation()

        try:
            account = Account.objects.filter(id=int(account_id)).first()
            if not account:
                return ServerProcessingError(message='Account not found')

            update_fields = []
            if 'track_feed' in request.data:
                account.track_feed = bool(request.data.get('track_feed'))
                update_fields.append('track_feed')
            if 'track_stories' in request.data:
                account.track_stories = bool(request.data.get('track_stories'))
                update_fields.append('track_stories')

            if not update_fields:
                return InvalidParameters()

            account.save(update_fields=update_fields)
            return Success(AccountSerializer(account).data, status=True)
        except Exception as e:
            logger.debug("Error updating account track flags: " + str(e))
            return ServerProcessingError(message=str(e))

    def delete(self, request, format=None):
        accounts = request.data.get("accounts")

        logger.debug("\n\n\n\nAccount deletion initiation 000: "+str(accounts))

        if validator.is_missing([accounts]):
            return MissingInformation()
        if not validator.is_valid([[accounts, list]]):
            return InvalidParameters()
        try:
            logger.debug("\n\n\n\nAccount deletion initiation: "+str(accounts))
            for account in accounts:
                user_account = Account.objects.filter(id=int(account)).first()

                if not user_account:
                    continue

                username = user_account.user

                user_account.delete()

                logger.debug("Account deleted")

                try: 
                    last_run_obj = LastRun.objects.get(account=username)

                    logger.debug("About to check if lastRun exists")
                    
                    if not last_run_obj:
                        logger.debug("lastRun didnt exist")
                        continue

                    logger.debug("lastRun did exist")

                    last_run_obj.delete()

                    logger.debug("lastRun deleted")
                except Exception as e:
                    logger.debug("Excep: lastRun didnt exist")
                
            return Success()
        except Exception as e:
            logger.debug("Error during account deletion: "+str(e))

            return ServerProcessingError(message="Error during account deletion: "+str(e))

TRACKING_STATUS = "Tracking"


def accounts_to_scrape(usernames):
    """The accounts a run should actually fetch, honouring status + track flags.

    `status` has existed since the model was written and nothing read it:
    cronRun.py asks admin/accounts/ for every account with no filter, and the
    admin table prints "Tracking" as literal text whatever the row says. So
    retiring an account by setting its status silently did nothing, and the
    only other option was deleting the row - which cascades through
    Event.poster and would take all of that account's events with it.

    Filtering here rather than in the listing endpoint keeps retired accounts
    visible in the admin UI and needs no change to cronRun.py on the server.

    A username with no Account row is still passed through: that was the
    previous behaviour and the scraper relies on it. A NULL status means the
    model default, i.e. Tracking.

    track_feed / track_stories (2026-11-20) replace STORIES_SUBSET_ACCOUNTS.
    Both off means the account stays listed but is not scraped for either path.
    Duplicate city rows OR their flags together.
    """
    from .track_flags import effective_track_feed, effective_track_stories

    selected = []
    for username in usernames:
        rows = list(Account.objects.filter(user=username))
        if not rows:
            selected.append({
                'user': username,
                'forLocation': None,
                'track_feed': True,
                'track_stories': False,
            })
            continue
        # The same handle can exist more than once with different cities; the
        # account is live if ANY of its rows is still tracking, and only the
        # live rows' locations are carried forward.
        live = [a for a in rows if (a.status or TRACKING_STATUS) == TRACKING_STATUS]
        if not live:
            logger.info("[ACCOUNTS] skipping %r: no row is still Tracking", username)
            continue
        track_feed = any(effective_track_feed(a.track_feed) for a in live)
        track_stories = any(effective_track_stories(a.track_stories) for a in live)
        if not track_feed and not track_stories:
            logger.info(
                "[ACCOUNTS] skipping %r: Tracking but track_feed and track_stories both off",
                username,
            )
            continue
        locations = sorted({a.forLocation for a in live if a.forLocation})
        selected.append({
            'user': username,
            'forLocation': ','.join(locations) if locations else None,
            'track_feed': track_feed,
            'track_stories': track_stories,
        })
    return selected


class AdminRunScraper(APIView):
    """Start a scrape as its own process (manage.py run_scrape).

    It used to run as a Thread in this web worker, so a gunicorn restart or
    WORKER TIMEOUT killed it mid-run and left its "In Progress" row open
    (2026-11-08: no scrape for three weeks). Same request and response as
    before, so the Runs button and cronRun.py keep working.
    """
    def post(self, request, format=None):
        try:
            logger.debug("\n\n\n Run scraper request received")

            accounts = request.data.get("accounts")

            if len(accounts) > 0:
                if live_run_exists():
                    return Success(data={"message": "A run is already in progress"})

                exec_id = Execution.objects.create(status="200").id

                accounts_file = os.path.join(settings.BASE_DIR, "logs", "run_scrape_accounts_%s.json" % exec_id)
                with open(accounts_file, "w") as f:
                    json.dump(accounts, f)

                with open(os.path.join(settings.BASE_DIR, "logs", "run_scrape.log"), "a") as out:
                    subprocess.Popen(
                        [sys.executable, os.path.join(settings.BASE_DIR, "manage.py"), "run_scrape",
                         "--exec-id", str(exec_id), "--accounts-file", accounts_file],
                        cwd=settings.BASE_DIR, env=os.environ.copy(),
                        stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                        start_new_session=True,
                    )

                return Success(data={"id":exec_id})

            return Success(data={"message":"1.."})
        except Exception as e:
            logger.debug("\n\n\n Run scraper problem: "+str(e))

            return Success(data={"message":str(e)})

class AdminPreferences(APIView):
    def put(self, request, format=None):
        use = request.data.get("use")
        persistence_day_count = request.data.get("persistence_day_count")
        prompt = request.data.get("prompt")

        if validator.is_missing([use, persistence_day_count]):
            return MissingInformation()
        try:
            if not validator.is_valid([[use, str], [persistence_day_count, int]]):
                raise ValueError()
        except ValueError:
            return InvalidParameters()

        try:
            update_data_persistence_value(use, persistence_day_count, prompt)
            return Success()
        except:
            return ServerProcessingError()

    def get(self, request, format=None):
        try:
            preferences_data = get_data_persistence_value()

            return Success(preferences_data, status=True)
        except:
            return ServerProcessingError()


# How far back (in log rows) a run can still count as in progress.
IN_PROGRESS_LOOKBACK = 50000


@api_view(["GET"])
def read_logs(request):
    last_fetched = request.GET.get("last_fetched")

    try:
        if last_fetched:
            try:
                last_fetched = float(last_fetched)/1000
            except:
                return InvalidParameters()

            logs = Logs.objects.filter(scraped_at__gt=last_fetched).all()
        else:
            logs = Logs.objects.all()

        # Ordered by primary key, NOT by scraped_at: rows are appended in
        # time order so the order is identical, but scraped_at is an
        # unindexed text column, and sorting 2.1 million rows by it cost
        # 7.6 s per page view on production (2026-09-18).
        # ...and `status` has no index either, so finding the running scrape
        # scanned every row too (1.2 s on a copy of production). A run in
        # progress is recent by definition: look only at the newest ids. A
        # nightly run writes a few thousand rows, so the window is weeks wide.
        # A run that died without closing its row would block cronRun.py's
        # "already in progress" check for ever; close it first (run_state.py).
        reap_stale_runs()

        newest_id = Logs.objects.order_by('-id').values_list('id', flat=True).first() or 0
        latest_in_progress = (Logs.objects
                              .filter(id__gt=newest_id - IN_PROGRESS_LOOKBACK, status="In Progress")
                              .order_by('-id').first())

        recent_logs = Logs.objects.all().order_by('-id')[:500]
        
        # Combine and deduplicate
        all_logs = list(recent_logs)
        if latest_in_progress and latest_in_progress not in all_logs:
            all_logs.append(latest_in_progress)
        
        # Newest first (same order the query used).
        all_logs.sort(key=lambda x: x.id, reverse=True)
        
        # Ensure we keep the "In Progress" log even if it's older than the 500th log
        if latest_in_progress:
            # Remove the "In Progress" log from the list temporarily
            all_logs = [log for log in all_logs if log.id != latest_in_progress.id]
            # Take 499 most recent logs
            all_logs = all_logs[:499]
            # Add the "In Progress" log back at the beginning
            all_logs.insert(0, latest_in_progress)
        else:
            # If no "In Progress" log, just take 500 most recent
            all_logs = all_logs[:500]
        
        logs = all_logs[::-1]  # Reverse the order (oldest first)

        logs_serializer = LogsSerializer(logs, many=True)

        response_data = logs_serializer.data
        return Success(response_data, status=True)
    except Exception as e:
        return ServerProcessingError(message="An error occurred while reading logs: "+str(e))


@api_view(["POST"])
def save_logs(request):
    logs = request.data.get("logs")

    if validator.is_missing([logs]):
        return MissingInformation()
    if not validator.is_valid([[logs, dict]]):
        return InvalidParameters()

    scraped_at = logs.get("scrapedAt")
    scraped_by = logs.get("scrapedBy")
    number_of_new_images = logs.get("numberOfNewImages")
    number_of_accounts = logs.get("numberOfAccounts")

    """logs = Logs.objects.create(
        scraped_at=scraped_at,
        scraped_by=scraped_by,
        number_of_new_images=int(number_of_new_images),
        number_of_accounts=int(number_of_accounts)
    )
    logs.save()"""

    return Success()

@api_view(["POST"])
def upload_image(request):
    image = request.FILES.get("image")

    if not image:
        return MissingInformation()
    
    try:
        current_timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        image_path = f"/tmp/{current_timestamp}_{image.name}" 
        with open(image_path, "wb") as file:
            file.write(image.read())

        file_name = image.name
            
        try:
            image_url = saveImage("-1", "admin", file_name, image_path, "https://lafaslist.com")
            return Success({"image_url": image_url})
        except Exception as e:
            return ServerProcessingError(message="An error occurred while saving the image: "+str(e))
    
    except Exception as e:
        return ServerProcessingError(message="An error occurred while saving the image: "+str(e))

@api_view(["POST"])
def create_event_from_dashboard(request):
    single_image = request.FILES.get("single_image")

    if not single_image:
        return MissingInformation()

    try:
        current_timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        image_path = f"/tmp/{current_timestamp}_{single_image.name}" 
        with open(image_path, "wb") as file:
            file.write(single_image.read())

        account = "admin_user"
        exec_id = "-1"
        output_file_path = f"{current_timestamp}"
        image_url = image_path
        headers = get_headers()

        # Since this is from dashboard, we don't have a specific account forLocation
        for_location = request.data.get("for_location")

        if not for_location:
            for_location = None

        saved_events = forced_label_and_save(account, exec_id, output_file_path, image_url, headers, for_location)

        return Success({"saved_events": saved_events})
    except Exception as e:
        return ServerProcessingError(message="An error occurred persisting the event: "+str(e))


@api_view(["POST"])
def create_event_from_instagram_link(request):
    instagram_url = request.data.get("instagram_url")

    if not instagram_url:
        return MissingInformation()

    try:
        # Validate Instagram URL format
        if not ("instagram.com" in instagram_url):
            return InvalidParameters()

        # Use Apify to scrape Instagram post data
        apify_api_key = os.getenv("APIFY_API_KEY")
        if not apify_api_key:
            return ServerProcessingError(message="Apify API key not configured")

        from apify_client import ApifyClient
        
        client = ApifyClient(apify_api_key)
        
        # One pasted post URL, not an account feed. instagram-scraper accepts
        # onlyPostsNewerThan, but there is no LastRun to attach before this
        # call, and a date filter would drop an older flyer the owner just
        # pasted. Left unchanged 2026-11-28.
        run_input = {
            "directUrls": [instagram_url],
            "resultsType": "posts",
            "resultsLimit": 1,
        }

        logger.debug(f"Scraping Instagram URL: {instagram_url}")
        from .scrape_speed import call_actor
        run = call_actor(client, "apify/instagram-scraper", run_input)

        # Get the scraped data
        post_data = None
        for item in client.dataset(run["defaultDatasetId"]).iterate_items():
            post_data = item
            break

        if not post_data:
            return ServerProcessingError(message="Could not scrape Instagram post data")

        # Ticket 2: read EVERY slide of the post, not just displayUrl. Previously
        # only the cover image was used and `type == "Sidecar"` was never
        # checked, so pasting a carousel URL could only ever yield one event.
        slide_urls = slide_image_urls(post_data)
        if not slide_urls:
            return ServerProcessingError(message="No image found in Instagram post")

        # Blacklist guard, on the IMAGE url as the previous implementation did.
        # It must not key on the post URL: the batch scraper blacklists the post
        # link for every first-seen post, so doing that here would reject every
        # post the nightly run has already ingested.
        if is_link_blacklisted(slide_urls[0]):
            return Success({"saved_events": [],
                            "message": "This post is blacklisted."})

        caption = post_data.get("caption", "")
        owner_username = post_data.get("ownerUsername", "instagram_user")
        # Parse the URL rather than splitting on '/': share links carry
        # ?igsh=... which would otherwise become part of the shortcode and give
        # a different source_key on every paste.
        shortcode = post_shortcode(post_data) or shortcode_from_url(instagram_url)
        if not shortcode:
            return ServerProcessingError(message="Could not determine the Instagram post id")

        current_timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        account = f"instagram_{owner_username}"
        exec_id = "-1"
        output_file_path = f"{current_timestamp}"
        headers = get_headers()

        for_location = request.data.get("for_location") or None

        # Mirror every slide to durable storage (Instagram CDN URLs expire, and
        # the stored orig_thumb has to keep working).
        hosted_urls, real_slide_indexes = mirror_slides(
            slide_urls, exec_id=exec_id, user=account,
            output_file_path=output_file_path,
            downloader=fast_download, uploader=saveImage)
        if not hosted_urls:
            return ServerProcessingError(message="Failed to download image from Instagram")

        logger.info("[CAROUSEL_MANUAL] shortcode=%r slides=%d hosted=%d",
                    shortcode, len(slide_urls), len(hosted_urls))

        # ONE structured-output vision call over all slides -> an ARRAY of
        # events with per-event source_slide_index (replaces the old free-text
        # prompt whose `subEvents` was requested but never parsed).
        # Pass the post URL as external_url so a "link in bio" post can use it
        # as ticket_link (the prompt falls back to the bio URL). The replaced
        # path passed the Instagram URL here; "" silently dropped ticket links.
        extraction = extract_events(
            openai_client, hosted_urls, caption=caption,
            biography=post_data.get("ownerFullName", ""),
            external_url=instagram_url,
            # Anchor "this week"-style dates on when the post went up, not on
            # today (a re-paste days later must not shift every date).
            post_date=post_data.get("timestamp"))
        extraction = assign_roundup_slides(
            openai_client, extraction, hosted_urls, shortcode=shortcode,
            real_slide_indexes=real_slide_indexes)

        payloads = build_payloads(
            extraction, shortcode=shortcode, post_link=instagram_url,
            slide_urls=hosted_urls, for_location=for_location,
            poster=owner_username, real_slide_indexes=real_slide_indexes,
            caption=caption)

        payloads = [p for p in payloads if p.get("isEvent")]
        for p in payloads:
            # Human-initiated refresh: re-pasting a URL means "update this
            # event with what the post says now" (owner-resolution fields
            # excepted). The nightly path never sets this.
            p["refresh"] = True

        logger.info("[CAROUSEL_MANUAL] shortcode=%r post_type=%s extracted=%d kept=%d",
                    shortcode, extraction.post_type, len(extraction.events), len(payloads))

        if not payloads:
            return Success({"saved_events": [], "post_type": extraction.post_type,
                            "message": "No events found in this post."})

        # AdminEvent.post derives the positional source_key from shortcode +
        # sourceSlideIndex and upserts, so re-pasting the same URL updates rows
        # instead of inserting duplicates.
        saved_events = save_events_from_dashboard(
            headers, {"events": payloads}, exec_id, [account])

        return Success({"saved_events": saved_events,
                        "post_type": extraction.post_type,
                        "events_found": len(payloads)})
    except Exception as e:
        logger.error(f"Error creating event from Instagram link: {str(e)}")
        return ServerProcessingError(message="An error occurred processing the Instagram link: "+str(e))


@api_view(["GET"])
def geocode_address(request):
    """
    Geocode an address using Google Maps API with caching to reduce API costs.
    Returns cached results if available, otherwise calls Google Maps API and caches the result.
    """
    address = request.GET.get("address")
    
    if not address:
        return MissingInformation()
    
    try:
        # Check if we have a cached result
        cached_result = GeocodingCache.objects.filter(address=address).first()
        
        if cached_result:
            logger.debug(f"Returning cached geocoding result for: {address}")
            return Success({
                "latitude": cached_result.latitude,
                "longitude": cached_result.longitude,
                "formatted_address": cached_result.formatted_address,
                "place_id": cached_result.place_id,
                "cached": True,
                "cached_at": cached_result.cached_at.isoformat()
            })
        
        # If no cached result, call Google Maps API
        logger.debug(f"Calling Google Maps API for: {address}")
        
        url = "https://maps.googleapis.com/maps/api/geocode/json"
        params = {
            "address": address,
            "key": GOOGLE_MAPS_API_KEY
        }
        
        response = requests.get(url, params=params)
        response.raise_for_status()
        
        data = response.json()
        
        if data.get("status") == "OK" and data.get("results"):
            result = data["results"][0]
            geometry = result["geometry"]["location"]
            
            # Extract coordinates and additional data
            latitude = geometry["lat"]
            longitude = geometry["lng"]
            formatted_address = result.get("formatted_address")
            place_id = result.get("place_id")
            
            # Cache the result
            try:
                cache_entry = GeocodingCache.objects.create(
                    address=address,
                    latitude=latitude,
                    longitude=longitude,
                    formatted_address=formatted_address,
                    place_id=place_id
                )
                cache_entry.save()
                logger.debug(f"Cached geocoding result for: {address}")
            except Exception as e:
                logger.warning(f"Failed to cache geocoding result: {str(e)}")
            
            return Success({
                "latitude": latitude,
                "longitude": longitude,
                "formatted_address": formatted_address,
                "place_id": place_id,
                "cached": False
            })
        else:
            error_message = data.get("error_message", "Geocoding failed")
            logger.error(f"Google Maps API error: {error_message}")
            return ServerProcessingError(message=f"Geocoding failed: {error_message}")
            
    except requests.RequestException as e:
        logger.error(f"Request error during geocoding: {str(e)}")
        return ServerProcessingError(message=f"Request error: {str(e)}")
    except Exception as e:
        logger.error(f"Unexpected error during geocoding: {str(e)}")
        return ServerProcessingError(message=f"Unexpected error: {str(e)}")


@api_view(["POST"])
def persist_venue_geocode(request):
    """Fill-empty persist of on-demand map/detail geocode onto a Venue.

    Public (same allowlist as /admin/geocode/): the first viewer who opens
    the map pays one Maps call; this caches a successful street geocode
    keyed by Venue.address. Empty address writes nothing. Never overwrites
    a finished pin. The LA city geocode pin may be replaced by a real
    street lookup, and is never stored as a venue pin. LAF-171 /
    2026-12-04; address-only persist 2026-12-20.
    """
    from event.models import Venue
    from event.venue_coords import persist_venue_coords

    body = request.data if isinstance(request.data, dict) else {}
    venue_id = body.get('venue_id') or body.get('venueId')
    latitude = body.get('latitude', body.get('lat'))
    longitude = body.get('longitude', body.get('lng'))
    address = body.get('address') or body.get('query')

    if venue_id is None or latitude is None or longitude is None:
        return MissingInformation()

    try:
        venue = Venue.objects.filter(pk=venue_id).first()
        if venue is None:
            return MissingInformation()
        wrote_venue, wrote_cache = persist_venue_coords(
            venue, latitude, longitude, address=address)
        return Success({
            'venue_id': venue.id,
            'latitude': venue.latitude,
            'longitude': venue.longitude,
            'wrote_venue': wrote_venue,
            'wrote_cache': wrote_cache,
        })
    except Exception as e:
        logger.error(f'persist_venue_geocode failed: {e}')
        return ServerProcessingError(message=f'Persist failed: {str(e)}')


@api_view(["GET"])
def get_cached_geocoding_stats(request):
    """
    Get statistics about cached geocoding results.
    Useful for monitoring cache usage and effectiveness.
    """
    try:
        total_cached = GeocodingCache.objects.count()
        oldest_cache = GeocodingCache.objects.order_by('cached_at').first()
        newest_cache = GeocodingCache.objects.order_by('cached_at').last()
        
        # Get cache hit rate (this would need to be implemented with request tracking)
        stats = {
            "total_cached_addresses": total_cached,
            "oldest_cache_entry": oldest_cache.cached_at.isoformat() if oldest_cache else None,
            "newest_cache_entry": newest_cache.cached_at.isoformat() if newest_cache else None,
        }
        
        return Success(stats)
    except Exception as e:
        logger.error(f"Error getting geocoding stats: {str(e)}")
        return ServerProcessingError(message=f"Error getting stats: {str(e)}")


@api_view(["DELETE"])
def clear_geocoding_cache(request):
    """
    Clear all cached geocoding results.
    Use with caution as this will force new API calls for all addresses.
    """
    try:
        deleted_count = GeocodingCache.objects.all().delete()[0]
        logger.info(f"Cleared {deleted_count} cached geocoding results")
        return Success({"deleted_count": deleted_count})
    except Exception as e:
        logger.error(f"Error clearing geocoding cache: {str(e)}")
        return ServerProcessingError(message=f"Error clearing cache: {str(e)}")


class AdminExecutions(APIView):
    def get(self, request, format=None):
        try:
            executions = Execution.objects.all()

            executions_serializer = ExecutionSerializer(
                executions, many=True)

            response_data = executions_serializer.data
            return Success(response_data)

        except:
            return ServerProcessingError()

    def post(self, request, format=None):
        status = request.data.get("status")

        try:
            execObj = Execution.objects.create(
                status=status
            )
            execObj.save()

            execObj_serializer = ExecutionSerializer(
                execObj, many=False)

            response_data = execObj_serializer.data
            return Success(response_data)
        except:
            return ServerProcessingError()


class AdminConfig(APIView):
    def get(self, request, format=None):
        try:
            config = db.child('/').get()

            return Success(dict(config.val()))
        except:
            return ServerProcessingError()

    def put(self, request, format=None):
        is_complete = request.data.get("is_complete")
        config = request.data.get("config")

        logger.debug("Debugging inputs for admin config update:")
        logger.debug(str(is_complete))
        logger.debug(str(config))

        try:
            if (is_complete):
                db.child('/').update(config)
            else:
                executions = config['executions']
                execution_id = list(dict(executions).keys())[0]

                logger.debug(str(execution_id))

                users = executions[execution_id]['users']
                user_account = list(dict(users).keys())[0]

                logger.debug(str(user_account))

                db.child(
                    f"/executions/{execution_id}/users/{user_account}").update(users[user_account])

            logger.debug("Success")

            return Success()
        except Exception as e:
            logger.debug("Error updating config: ")
            logger.debug(str(e))
            return ServerProcessingError(message=str(e))


class AdminKeywords(APIView):
    def get(self, request, format=None):
        try:
            keywords = Keywords.objects.all()

            keywords_serializer = KeywordsSerializer(
                keywords, many=True)

            keywords_list = keywords_serializer.data

            keywords_res = {
                'Event Name': [],
                'Event Price': [],
                'Venue': [],
                'Location': [],
                'Event Date': [],
                'Event Time': [],
                'Artist': [],
                'With/Opener': [],
                'Host': [],
                'Promoter': [],
                'Offering': [],
            }

            for keyword in keywords_list:
                keyword = dict(keyword)
                keywords_res[keyword['col_name']
                             ] = json.loads(keyword['value'])

            return Success(data=keywords_res, status=True)
        except:
            return ServerProcessingError()

    def put(self, request, format=None):
        column_name = request.data.get("column_name")
        keywords = request.data.get("keywords")

        if validator.is_missing([column_name, keywords]):
            return MissingInformation()

        try:
            if not validator.is_valid([[column_name, str], [keywords, list]]):
                raise ValueError()
        except ValueError:
            return InvalidParameters()

        try:
            column = Keywords.objects.filter(col_name=column_name).first()

            if not column:
                column = Keywords.objects.create(
                    col_name=column_name,
                    value=json.dumps(keywords)
                )
            else:
                column.value = json.dumps(keywords)

            column.save()

            return Success()
        except:
            return ServerProcessingError()


class AdminErrorsNotifs(APIView):
    def get(self, request, format=None):
        try:
            last_error = Feedback.objects.last()

            last_seen_error = db.child('/last_seen_error').get()

            if int(last_seen_error.val()) < last_error.id:
                return Success(data={'has_errors': True}, status=True)

            return Success(data={'has_errors': False}, status=True)
        except:
            return Success(data={'has_errors': False}, status=True)

    def put(self, request, format=None):
        last_seen_error = request.data.get("last_seen_error")

        try:
            db.child("/last_seen_error").set(last_seen_error)

            return Success(status=True)
        except:
            return ServerProcessingError()


class AdminErrors(APIView):
    def get(self, request, format=None):
        try:
            errors = Feedback.objects.all()

            errors_response = FeedbackSerializer(errors, many=True)

            errors_data = errors_response.data

            all_events = {}

            for error in errors:
                if error.event.id not in all_events:
                    all_events[error.event.id] = dict(EventSerializer(
                        error.event).data)

            for error in errors_data:
                error['event'] = all_events[error['event']]

            return Success(data=errors_data, status=True)
        except Exception as e:
            return ServerProcessingError()

    def delete(self, request, format=None):
        feedback_id = request.data.get("id")

        try:
            error = Feedback.objects.get(id=feedback_id)

            error.delete()

            return Success(status=True)
        except:
            return ServerProcessingError()


class AdminFeedback(APIView):
    def post(self, request, format=None):
        email = request.data.get("email")
        first_name = request.data.get("first_name")
        last_name = request.data.get("last_name")
        text = request.data.get("text")

        try:
            feedback = UserFeedback(
                email=email,
                first_name=first_name,
                last_name=last_name,
                text=text
            )
            feedback.save()

            return Success(data={'id': feedback.id}, status=True)
        except Exception as e:
            logger.error(f"Error adding feedback: {str(e)}")
            return ServerProcessingError()


    def get(self, request, format=None):
        try:
            feedbacks = UserFeedback.objects.all()
            feedbacks_data = UserFeedbackSerializer(feedbacks, many=True).data
            return Success(data=feedbacks_data, status=True)
        except Exception as e:
            logger.error(f"Error retrieving feedbacks: {str(e)}")
            return ServerProcessingError()


class AdminAccountDetails(APIView):
    """
    CRUD for per-account field overrides.
    Each detail has a field_name, value, and mode.
    - enforce: Overwrite. Always writes the account value. Existing saved
      Enforce rows stay this mode so they keep overwriting.
    - fallback: only used when the AI extracted nothing / null
    - add: list fields only (genres, offering). Keep flyer values and
      append the account value when it is not already there.
    """

    VALID_MODES = ('enforce', 'fallback', 'add')
    VALID_FIELDS = [c[0] for c in DETAIL_FIELD_CHOICES]

    def _mode_allowed(self, field_name, mode):
        if mode not in self.VALID_MODES:
            return False
        if mode == 'add' and field_name not in LIST_DETAIL_FIELDS:
            return False
        return True

    def get(self, request, format=None):
        account_id = request.GET.get('account_id')
        try:
            if account_id:
                try:
                    account_id = int(account_id)
                except (ValueError, TypeError):
                    return InvalidParameters()
                details = AccountDetail.objects.filter(account_id=account_id).select_related('account')
            else:
                details = AccountDetail.objects.all().select_related('account')

            serializer = AccountDetailSerializer(details, many=True)
            return Success(data=serializer.data)
        except Exception as e:
            logger.error(f"Error fetching account details: {str(e)}")
            return ServerProcessingError(message=str(e))

    def post(self, request, format=None):
        account_id = request.data.get('account_id')
        field_name = request.data.get('field_name')
        value = request.data.get('value')
        mode = request.data.get('mode', 'fallback')

        if validator.is_missing([account_id, field_name, value, mode]):
            return MissingInformation()

        if field_name not in self.VALID_FIELDS:
            return InvalidParameters()
        if not self._mode_allowed(field_name, mode):
            return InvalidParameters()

        try:
            account = Account.objects.get(id=int(account_id))
        except (Account.DoesNotExist, ValueError, TypeError):
            return ServerProcessingError(message='Account not found')

        try:
            detail, _ = AccountDetail.objects.update_or_create(
                account=account,
                field_name=field_name,
                defaults={'value': value, 'mode': mode}
            )
            return Success(data=AccountDetailSerializer(detail).data)
        except Exception as e:
            logger.error(f"Error creating account detail: {str(e)}")
            return ServerProcessingError(message=str(e))

    def put(self, request, format=None):
        detail_id = request.data.get('id')
        value = request.data.get('value')
        mode = request.data.get('mode')

        if validator.is_missing([detail_id]):
            return MissingInformation()

        try:
            detail = AccountDetail.objects.get(id=int(detail_id))
            if mode is not None and not self._mode_allowed(detail.field_name, mode):
                return InvalidParameters()
            if value is not None:
                detail.value = value
            if mode is not None:
                detail.mode = mode
            detail.save()
            return Success(data=AccountDetailSerializer(detail).data)
        except AccountDetail.DoesNotExist:
            return ServerProcessingError(message='Detail not found')
        except Exception as e:
            logger.error(f"Error updating account detail: {str(e)}")
            return ServerProcessingError(message=str(e))

    def delete(self, request, format=None):
        detail_id = request.data.get('id')

        if validator.is_missing([detail_id]):
            return MissingInformation()

        try:
            detail = AccountDetail.objects.get(id=int(detail_id))
            detail.delete()
            return Success()
        except AccountDetail.DoesNotExist:
            return ServerProcessingError(message='Detail not found')
        except Exception as e:
            logger.error(f"Error deleting account detail: {str(e)}")
            return ServerProcessingError(message=str(e))


@api_view(["GET"])
def list_detail_fields(request):
    """Returns the list of supported field names and their labels."""
    fields = [{'value': k, 'label': v} for k, v in DETAIL_FIELD_CHOICES]
    return Success(data=fields)


def _require_apify_client():
    """Server-only Apify token. Never exposed to the FE / Publish bundle."""
    apify_api_key = os.getenv("APIFY_API_KEY")
    if not apify_api_key:
        return None, ServerProcessingError(message="Apify API key not configured")
    return ApifyClient(apify_api_key), None


@api_view(["POST"])
def following_list(request):
    """Import Following: scrape an account's following list via Apify.

    Replaces the browser-side ApifyClient call that used
    NEXT_PUBLIC_APIFY_API_KEY (Publish finding, 2026-11). Auth is the same
    admin JWT gate as other admin endpoints.
    """
    account = request.data.get("account")
    if validator.is_missing([account]):
        return MissingInformation()
    if not isinstance(account, str) or not account.strip():
        return InvalidParameters()

    client, err = _require_apify_client()
    if err:
        return err

    try:
        from .scrape_speed import call_actor
        run = call_actor(
            client, "sejinius/instagram-following-scraper",
            {"instaId": account.strip()},
        )
        unique_ids = []
        seen = set()
        for item in client.dataset(run["defaultDatasetId"]).iterate_items():
            if item.get("introduction") == "Suggested for you":
                continue
            item_id = item.get("id")
            if item_id is None or item_id in seen:
                continue
            seen.add(item_id)
            unique_ids.append(item_id)
        return Success({"following": unique_ids})
    except Exception as e:
        logger.error("following_list Apify call failed: %s", e)
        return ServerProcessingError(message="Unable to fetch following list")


@api_view(["POST"])
def experimental_scrape(request):
    """Experimental page: profile + recent posts via server Apify.

    Same actors the FE used to call from the browser with
    NEXT_PUBLIC_APIFY_API_KEY. getImage SSRF/auth is a separate Publish
    finding and is intentionally not addressed here.
    """
    username = request.data.get("username")
    if validator.is_missing([username]):
        return MissingInformation()
    if not isinstance(username, str) or not username.strip():
        return InvalidParameters()

    username = username.strip().lstrip("@")

    client, err = _require_apify_client()
    if err:
        return err

    try:
        from .scrape_speed import call_actor
        profile_run = call_actor(
            client, "apify/instagram-profile-scraper", {"usernames": [username]},
        )
        biography = ""
        external_url = ""
        for item in client.dataset(profile_run["defaultDatasetId"]).iterate_items():
            biography = item.get("biography") or ""
            if item.get("externalUrl") is not None:
                external_url = item.get("externalUrl") or ""
            break

        posts_run = call_actor(
            client,
            "apify/instagram-post-scraper",
            with_only_posts_newer_than(
                {"username": [username], "resultsLimit": 5},
                username,
            ),
        )
        posts = []
        for item in client.dataset(posts_run["defaultDatasetId"]).iterate_items():
            posts.append({
                "type": item.get("type"),
                "displayUrl": item.get("displayUrl"),
                "caption": item.get("caption"),
                "images": item.get("images") or [],
            })

        return Success({
            "biography": biography,
            "externalUrl": external_url,
            "posts": posts,
        })
    except Exception as e:
        logger.error("experimental_scrape Apify call failed: %s", e)
        return ServerProcessingError(message="Unable to scrape Instagram profile")


class AdminCities(APIView):
    """Served-city registry for Manage Accounts New city… (LAF-141)."""

    def get(self, request, format=None):
        try:
            rows = [serialize_city(r) for r in list_served_cities()]
            return Success(rows)
        except Exception as e:
            logger.error("AdminCities GET failed: %s", e)
            return ServerProcessingError(message=str(e))

    def post(self, request, format=None):
        name = request.data.get('name') or request.data.get('city')
        if validator.is_missing([name]):
            return MissingInformation()
        try:
            radius_miles, _ = coverage_radius_miles_from_request(
                request.data
            )
            row = create_served_city(
                name,
                center_lat=request.data.get('center_lat'),
                center_lng=request.data.get('center_lng'),
                aliases=request.data.get('aliases'),
                sort_order=request.data.get('sort_order'),
                coverage_radius_miles=radius_miles,
                out_of_region_miles=request.data.get('out_of_region_miles'),
                timezone=request.data.get('timezone'),
                timezone_provided='timezone' in request.data,
            )
            return Success(serialize_city(row))
        except ValueError as e:
            return ServerProcessingError(message=str(e))
        except Exception as e:
            logger.error("AdminCities POST failed: %s", e)
            return ServerProcessingError(message=str(e))

    def put(self, request, format=None):
        city_id = request.data.get('id')
        name = request.data.get('name') or request.data.get('city')
        previous_name = (
            request.data.get('previous_name')
            or request.data.get('previousName')
        )
        # id, name, or previous_name is enough to find the row (LAF-162 rename).
        if (
            validator.is_missing([city_id])
            and validator.is_missing([name])
            and validator.is_missing([previous_name])
        ):
            return MissingInformation()
        try:
            # Only overwrite radius / miles when the client sent the field.
            radius_miles, set_radius = coverage_radius_miles_from_request(
                request.data
            )
            set_miles = 'out_of_region_miles' in request.data
            row = update_served_city(
                city_id=city_id,
                name=name,
                previous_name=previous_name,
                center_lat=request.data.get('center_lat'),
                center_lng=request.data.get('center_lng'),
                aliases=request.data.get('aliases'),
                coverage_radius_miles=radius_miles,
                set_coverage_radius=set_radius,
                out_of_region_miles=request.data.get('out_of_region_miles'),
                set_out_of_region_miles=set_miles,
                timezone=request.data.get('timezone'),
                timezone_provided='timezone' in request.data,
            )
            return Success(serialize_city(row))
        except ValueError as e:
            return ServerProcessingError(message=str(e))
        except Exception as e:
            logger.error("AdminCities PUT failed: %s", e)
            return ServerProcessingError(message=str(e))


@api_view(["GET"])
def lookup_city_timezone(request):
    """IANA zone for a New city… pin. Setup-only; never called on scrape."""
    lat = request.GET.get('lat') or request.GET.get('center_lat')
    lng = request.GET.get('lng') or request.GET.get('center_lng')
    if validator.is_missing([lat, lng]):
        return MissingInformation()
    try:
        from .timezone_lookup import timezone_from_pin
        zone = timezone_from_pin(lat, lng)
        return Success({'timezone': zone})
    except Exception as e:
        logger.error("City timezone lookup failed: %s", e)
        return ServerProcessingError(message=str(e))


@api_view(["GET"])
def suggest_city_places(request):
    """Neighborhood suggestions for New city… setup (Places + OSM).

    Setup-only: owner must click Suggest. Places uses GOOGLE_MAPS_API_KEY;
    OSM Overpass discovers admin wards/cities + place neighborhoods inside
    pin + coverage radius (no per-city seed lists; mirrors on Overpass 502).
    Query: name (required), optional lat/lng, optional radius_miles /
    coverage_radius_miles (default ~25 mi). Legacy radius_km /
    coverage_radius_km still accepted and converted. Never call from
    post_ingest / scraper.
    """
    name = request.GET.get('name') or request.GET.get('city')
    if validator.is_missing([name]):
        return MissingInformation()

    lat = request.GET.get('lat') or request.GET.get('center_lat')
    lng = request.GET.get('lng') or request.GET.get('center_lng')
    miles_raw = (
        request.GET.get('radius_miles')
        or request.GET.get('coverage_radius_miles')
    )
    km_raw = (
        request.GET.get('radius_km')
        or request.GET.get('coverage_radius_km')
    )
    try:
        lat_f = float(lat) if lat not in (None, '') else None
        lng_f = float(lng) if lng not in (None, '') else None
        if miles_raw not in (None, ''):
            radius_m = resolve_coverage_radius_m(miles_raw)
        elif km_raw not in (None, ''):
            # Legacy km query → miles → meters (LAF-149).
            radius_m = resolve_coverage_radius_m(km_to_miles(km_raw))
        else:
            radius_m = resolve_coverage_radius_m(None)
    except (TypeError, ValueError):
        return InvalidParameters()

    places = []
    places_local = []
    osm = []
    places_error = None
    osm_error = None
    # LAF-157: for metros whose primary language uses a non-Latin script,
    # also ask Places in that language (trusted local names) and expand
    # deterministic kana from Latin stems after merge.
    local_langs = local_places_language_codes(lat_f, lng_f, name)
    fill_langs = script_fill_language_codes(lat_f, lng_f, name)

    # Run Places + OSM together. After #132 Places can issue dozens of Google
    # calls; waiting for them before Overpass made Regenerate exceed the FE
    # axios timeout → "Neighborhood suggestions unavailable" with 0 chips
    # even when OSM would have returned Tokyo wards (LAF-151 / live after #135).
    # Local-script Places (text-search only) runs in parallel when needed.
    def _run_places():
        return suggest_neighborhood_aliases(
            name,
            lat=lat_f,
            lng=lng_f,
            radius_m=radius_m,
            api_key=GOOGLE_MAPS_API_KEY,
        )

    def _run_places_local(language_code):
        return suggest_neighborhood_aliases(
            name,
            lat=lat_f,
            lng=lng_f,
            radius_m=radius_m,
            api_key=GOOGLE_MAPS_API_KEY,
            language_code=language_code,
            text_search_only=True,
        )

    def _run_osm():
        return suggest_osm_aliases(
            name,
            lat=lat_f,
            lng=lng_f,
            radius_m=radius_m,
        )

    workers = 2 + len(local_langs)
    with ThreadPoolExecutor(max_workers=max(2, workers)) as pool:
        futures = {
            pool.submit(_run_places): 'places',
            pool.submit(_run_osm): 'osm',
        }
        for lang in local_langs:
            futures[pool.submit(_run_places_local, lang)] = 'places_local:%s' % lang
        for future in as_completed(futures):
            source = futures[future]
            try:
                result = future.result() or []
            except requests.RequestException as e:
                if source == 'places':
                    places_error = e
                    logger.error('Places suggest request failed: %s', e)
                elif source == 'osm':
                    osm_error = e
                    logger.error(
                        'OSM gazetteer suggest request failed: %s', e
                    )
                else:
                    logger.warning(
                        'Places local-script suggest failed (%s): %s',
                        source, e,
                    )
                continue
            except Exception as e:
                if source == 'places':
                    places_error = e
                    logger.error('Places suggest failed: %s', e)
                elif source == 'osm':
                    osm_error = e
                    logger.error('OSM gazetteer suggest failed: %s', e)
                else:
                    logger.warning(
                        'Places local-script suggest failed (%s): %s',
                        source, e,
                    )
                continue
            if source == 'places':
                places = result
            elif source == 'osm':
                osm = result
            else:
                places_local.extend(result)

    suggestions = merge_alias_suggestion_lists(places, places_local, osm)
    if not suggestions and places_error and osm_error:
        return ServerProcessingError(
            message='Neighborhood suggestions unavailable right now')

    before_expand = list(suggestions)
    suggestions = expand_missing_script_forms(
        suggestions, languages=fill_langs, city_name=name,
    )

    return Success({
        'name': name.strip(),
        # FE Accept UI still reads places_suggestions (merged Places + OSM
        # + local-script Places + deterministic kana fills).
        'places_suggestions': suggestions,
        'coverage_radius_miles': radius_miles_from_m(radius_m),
        'suggestion_sources': {
            'places': len(places),
            'osm': len(osm),
            'places_local': len(places_local),
            'local_scripts': scripts_added_count(before_expand, suggestions),
        },
    })


