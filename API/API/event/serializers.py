from rest_framework.serializers import ListSerializer, ModelSerializer, SerializerMethodField

from .models import Event, Venue, Account, Execution, Feedback
from .venue_coords import build_venue_coords_map, is_finished_venue_pin


def _metro_hint_for_event(event):
    raw = getattr(event, 'forLocation', None)
    if not (raw or '').strip():
        poster = getattr(event, 'poster', None)
        raw = getattr(poster, 'forLocation', None) if poster else None
    if not (raw or '').strip():
        return None
    return raw.split(',', 1)[0].strip() or None


class EventListSerializer(ListSerializer):
    """Bulk-attach stored / cached coords once per page of events."""

    def to_representation(self, data):
        iterable = data.all() if hasattr(data, 'all') else data
        events = list(iterable)
        venues = [getattr(event, 'venue', None) for event in events]
        metro_hints = {}
        for event in events:
            venue = getattr(event, 'venue', None)
            if venue is None:
                continue
            hint = _metro_hint_for_event(event)
            if hint:
                metro_hints[venue.id] = hint
        self.child.context['venue_coords'] = build_venue_coords_map(
            venues, metro_hints=metro_hints)
        return super().to_representation(events)


class EventSerializer(ModelSerializer):
    venue = SerializerMethodField()
    poster = SerializerMethodField()
    # Every occurrence of this row's recurring series that was in the same
    # list, soonest first (see event.series.collapse_series). A row serialized
    # on its own is a series of one.
    series_ids = SerializerMethodField()

    class Meta:
        model = Event
        exclude = ['exec']
        list_serializer_class = EventListSerializer

    def get_venue(self, obj):
        if obj.venue is None:
            return None
        _venue = VenueSerializer(obj.venue, many=False).data
        # Prefer columns already on the venue; fill from cache when empty.
        # The LA city geocode pin is not a finished venue pin (2026-12-20).
        has_stored = is_finished_venue_pin(
            _venue.get('latitude'), _venue.get('longitude'))
        if not has_stored:
            _venue['latitude'] = None
            _venue['longitude'] = None
            coords_map = self.context.get('venue_coords')
            if coords_map is None:
                hint = _metro_hint_for_event(obj)
                metro_hints = (
                    {obj.venue_id: hint} if hint and obj.venue_id else None
                )
                coords_map = build_venue_coords_map(
                    [obj.venue], metro_hints=metro_hints)
                self.context['venue_coords'] = coords_map
            coords = coords_map.get(obj.venue_id)
            if coords is not None:
                _venue['latitude'] = coords[0]
                _venue['longitude'] = coords[1]
        return _venue

    def get_poster(self, obj):
        _poster = AccountSerializer(obj.poster, many=False).data
        return _poster

    def get_series_ids(self, obj):
        return list(getattr(obj, 'series_ids', None) or [obj.id])


class VenueSerializer(ModelSerializer):
    class Meta:
        model = Venue
        fields = "__all__"


class AccountSerializer(ModelSerializer):
    class Meta:
        model = Account
        exclude = ['created_by']


class ExecutionSerializer(ModelSerializer):
    class Meta:
        model = Execution
        fields = ["id", "status", "timestamp"]


class FeedbackSerializer(ModelSerializer):
    class Meta:
        model = Feedback
        fields = "__all__"
