from django.urls import path
from .views import *

urlpatterns = [
    path("event/", event),
    path("admin/event/", AdminEvent.as_view()),
    path("event/user/", user_events),
    path("event/search/", search_events),
    path("event/clientError/", report_client_error),
    path("event/date/", date_events),
    path("event/date/range/", date_range_events),
    path("event/filter/", filter_events),
    path("event/feedback/", add_event_feedback),
    path("event/favorites/", get_favorites),
    path("event/favorites/shared/", get_shared_favorites),
    path("event/favorites/add/", add_to_favorites),
    path("event/favorites/remove/", remove_from_favorites),
    path("event/recoverDuplicate/", remove_duplicate_label),
    path("event/addDuplicate/", add_duplicate_label),
    path("event/getDuplicateEvents/", get_duplicate_events),
    path("event/matches/", get_event_matches),
    path("event/matches/resolve/", resolve_event_match),
    path("event/matches/groups/", get_event_match_groups),
    path("event/matches/groups/resolve/", resolve_event_match_group),
    path("event/locations/", list_locations),
    path("event/served-cities/", list_served_cities_public),
]
