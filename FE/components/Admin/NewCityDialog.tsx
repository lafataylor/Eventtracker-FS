import React, { useEffect, useState } from 'react';
import {
  actionDialogBodyClass,
  actionDialogButtonClass,
  actionDialogButtonsRowClass,
  actionDialogMessageClass,
  actionDialogShellClass,
  actionDialogTitleClass,
} from '../../utils/actionDialogLayout';
import {
  acceptAllSuggestions,
  acceptSelectedSuggestions,
  aliasKeySet,
  formatAliasLines,
  parseAliasLines,
  pendingSuggestions,
  toggleSuggestionSelection,
} from '../../utils/cityAliasEditor';
import { geocodeLocation } from '../../utils/geocode';
import {
  createAdminCity,
  suggestAdminCityPlaces,
  updateAdminCity,
} from '../../services/lib/admin';

export type NewCityResult = {
  id?: number | null;
  name: string;
  center_lat?: number | null;
  center_lng?: number | null;
  coverage_radius_miles?: number | null;
  out_of_region_miles?: number | null;
  aliases: string[];
};

/** Existing registry row when opening Edit aliases… */
export type EditableCity = {
  id?: number | null;
  name: string;
  center_lat?: number | null;
  center_lng?: number | null;
  coverage_radius_miles?: number | null;
  out_of_region_miles?: number | null;
  aliases?: string[];
};

const DEFAULT_OUT_OF_REGION_MILES = '20';

type NewCityDialogProps = {
  open: boolean;
  onClose: () => void;
  onCreated: (city: NewCityResult) => void;
  /** Fired after a successful PUT when editing an existing city. */
  onUpdated?: (city: NewCityResult) => void;
  /** When set, dialog edits this city (PUT /admin/cities/) instead of create. */
  initialCity?: EditableCity | null;
};

/**
 * New city… / Edit aliases… : name, geocode pin, coverage radius,
 * out-of-region miles, aliases. Suggest merges Places (New) + OSM Overpass
 * inside pin + radius (setup only). Phase 2 Accept UI; Phase 3 radius +
 * free gazetteer fill; Phase 4 per-city out-of-region miles (display only).
 */
const NewCityDialog = ({
  open,
  onClose,
  onCreated,
  onUpdated,
  initialCity = null,
}: NewCityDialogProps) => {
  const isEdit = Boolean(initialCity?.name);
  const [name, setName] = useState('');
  const [aliasesText, setAliasesText] = useState('');
  const [lat, setLat] = useState('');
  const [lng, setLng] = useState('');
  const [radiusMiles, setRadiusMiles] = useState('');
  const [outOfRegionMiles, setOutOfRegionMiles] = useState(
    DEFAULT_OUT_OF_REGION_MILES
  );
  const [geocodeStatus, setGeocodeStatus] = useState<string | null>(null);
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const [selectedSuggestionKeys, setSelectedSuggestionKeys] = useState<
    Set<string>
  >(() => new Set());
  const [suggestStatus, setSuggestStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [geocoding, setGeocoding] = useState(false);
  const [suggesting, setSuggesting] = useState(false);

  useEffect(() => {
    if (!open) return;
    if (initialCity?.name) {
      setName(initialCity.name);
      setAliasesText(formatAliasLines(initialCity.aliases || []));
      setLat(
        typeof initialCity.center_lat === 'number'
          ? String(initialCity.center_lat)
          : ''
      );
      setLng(
        typeof initialCity.center_lng === 'number'
          ? String(initialCity.center_lng)
          : ''
      );
      setRadiusMiles(
        typeof initialCity.coverage_radius_miles === 'number'
          ? String(initialCity.coverage_radius_miles)
          : ''
      );
      setOutOfRegionMiles(
        typeof initialCity.out_of_region_miles === 'number'
          ? String(initialCity.out_of_region_miles)
          : DEFAULT_OUT_OF_REGION_MILES
      );
      setGeocodeStatus(
        typeof initialCity.center_lat === 'number' &&
          typeof initialCity.center_lng === 'number'
          ? `Map center ${initialCity.center_lat.toFixed(4)}, ${initialCity.center_lng.toFixed(4)}`
          : null
      );
    } else {
      setName('');
      setAliasesText('');
      setLat('');
      setLng('');
      setRadiusMiles('');
      setOutOfRegionMiles(DEFAULT_OUT_OF_REGION_MILES);
      setGeocodeStatus(null);
    }
    setSuggestions([]);
    setSelectedSuggestionKeys(new Set());
    setSuggestStatus(null);
    setError(null);
    setSaving(false);
    setGeocoding(false);
    setSuggesting(false);
  }, [open, initialCity]);

  if (!open) return null;

  const parsedRadiusMiles = (): number | null => {
    if (!radiusMiles.trim()) return null;
    const n = Number(radiusMiles);
    return Number.isNaN(n) ? null : n;
  };

  const runSuggest = async (
    cityName: string,
    coords?: { lat: number; lng: number } | null
  ) => {
    const trimmed = cityName.trim();
    if (!trimmed) return;
    setSuggesting(true);
    setSuggestStatus('Looking up neighborhood suggestions…');
    setSelectedSuggestionKeys(new Set());
    try {
      const latNum =
        coords?.lat ?? (lat.trim() ? Number(lat) : null);
      const lngNum =
        coords?.lng ?? (lng.trim() ? Number(lng) : null);
      const radius = parsedRadiusMiles();
      const res = await suggestAdminCityPlaces({
        name: trimmed,
        lat:
          typeof latNum === 'number' && !Number.isNaN(latNum) ? latNum : null,
        lng:
          typeof lngNum === 'number' && !Number.isNaN(lngNum) ? lngNum : null,
        radius_miles: radius != null && radius > 0 ? radius : null,
      });
      const data = res.data || {};
      const rows = Array.isArray(data.places_suggestions)
        ? data.places_suggestions
        : [];
      const cleaned = rows
        .map((s: unknown) => String(s || '').trim())
        .filter(Boolean);
      const sources = data.suggestion_sources || {};
      const placesN =
        typeof sources.places === 'number' ? sources.places : null;
      const osmN = typeof sources.osm === 'number' ? sources.osm : null;
      const sourceHint =
        placesN != null && osmN != null
          ? ` (Places ${placesN}, OSM ${osmN})`
          : '';
      setSuggestions(cleaned);
      setSuggestStatus(
        cleaned.length
          ? `${cleaned.length} suggestion${cleaned.length === 1 ? '' : 's'}${sourceHint} — select chips, then Accept.`
          : 'No neighborhood suggestions returned — type aliases by hand.'
      );
    } catch {
      setSuggestions([]);
      setSuggestStatus(
        'Neighborhood suggestions unavailable — type aliases by hand.'
      );
    } finally {
      setSuggesting(false);
    }
  };

  const runGeocode = async (cityName: string) => {
    const trimmed = cityName.trim();
    if (!trimmed) return;
    setGeocoding(true);
    setGeocodeStatus('Looking up map center…');
    try {
      const coords = await geocodeLocation(trimmed);
      if (coords) {
        setLat(String(coords.lat));
        setLng(String(coords.lng));
        setGeocodeStatus(
          `Map center set to ${coords.lat.toFixed(4)}, ${coords.lng.toFixed(4)}`
        );
        void runSuggest(trimmed, coords);
      } else {
        setGeocodeStatus(
          'Could not find a pin — you can type latitude and longitude.'
        );
        void runSuggest(trimmed);
      }
    } catch {
      setGeocodeStatus(
        'Geocode failed — you can type latitude and longitude.'
      );
      void runSuggest(trimmed);
    } finally {
      setGeocoding(false);
    }
  };

  const onAcceptAll = () => {
    setAliasesText((prev) => acceptAllSuggestions(prev, suggestions));
    setSelectedSuggestionKeys(new Set());
  };

  const onAcceptSelected = () => {
    setAliasesText((prev) =>
      acceptSelectedSuggestions(prev, suggestions, selectedSuggestionKeys)
    );
    setSelectedSuggestionKeys(new Set());
  };

  const onClearSelection = () => {
    setSelectedSuggestionKeys(new Set());
  };

  const onSave = async () => {
    const trimmed = name.trim();
    if (!trimmed) {
      setError('Enter a city name.');
      return;
    }
    setError(null);
    setSaving(true);
    const aliases = parseAliasLines(aliasesText);
    const center_lat = lat.trim() ? Number(lat) : null;
    const center_lng = lng.trim() ? Number(lng) : null;
    const coverage_radius_miles = radiusMiles.trim()
      ? Number(radiusMiles)
      : null;
    const milesRaw = outOfRegionMiles.trim();
    const out_of_region_miles = milesRaw ? Number(milesRaw) : 20;
    if (
      (lat.trim() && Number.isNaN(center_lat)) ||
      (lng.trim() && Number.isNaN(center_lng))
    ) {
      setError('Latitude and longitude must be numbers.');
      setSaving(false);
      return;
    }
    if (
      radiusMiles.trim() &&
      Number.isNaN(coverage_radius_miles as number)
    ) {
      setError('Coverage radius must be a number (miles).');
      setSaving(false);
      return;
    }
    if (Number.isNaN(out_of_region_miles) || out_of_region_miles <= 0) {
      setError('Out-of-region miles must be a positive number.');
      setSaving(false);
      return;
    }
    try {
      if (isEdit) {
        const res = await updateAdminCity({
          id: initialCity?.id ?? null,
          name: trimmed,
          center_lat,
          center_lng,
          coverage_radius_miles,
          out_of_region_miles,
          aliases,
        });
        const data = res.data || {};
        const result: NewCityResult = {
          id: data.id ?? initialCity?.id ?? null,
          name: data.name || trimmed,
          center_lat: data.center_lat ?? center_lat,
          center_lng: data.center_lng ?? center_lng,
          coverage_radius_miles:
            data.coverage_radius_miles ?? coverage_radius_miles,
          out_of_region_miles:
            data.out_of_region_miles ?? out_of_region_miles,
          aliases: Array.isArray(data.aliases) ? data.aliases : aliases,
        };
        onUpdated?.(result);
        onClose();
      } else {
        const res = await createAdminCity({
          name: trimmed,
          center_lat,
          center_lng,
          coverage_radius_miles,
          out_of_region_miles,
          aliases,
        });
        const data = res.data || {};
        onCreated({
          id: data.id ?? null,
          name: data.name || trimmed,
          center_lat: data.center_lat ?? center_lat,
          center_lng: data.center_lng ?? center_lng,
          coverage_radius_miles:
            data.coverage_radius_miles ?? coverage_radius_miles,
          out_of_region_miles:
            data.out_of_region_miles ?? out_of_region_miles,
          aliases: Array.isArray(data.aliases) ? data.aliases : aliases,
        });
        onClose();
      }
    } catch (e) {
      setError(
        isEdit ? `Could not update city: ${e}` : `Could not save city: ${e}`
      );
    } finally {
      setSaving(false);
    }
  };

  const usedAliasKeys = aliasKeySet(aliasesText);
  const pending = pendingSuggestions(aliasesText, suggestions);
  const selectedPendingCount = pending.filter((s) =>
    selectedSuggestionKeys.has(s.toLowerCase())
  ).length;

  return (
    <div className="flex justify-center items-center backdrop-filter backdrop-blur-md overflow-x-hidden overflow-y-auto fixed inset-0 z-50 outline-none w-full focus:outline-none px-0">
      <div className={actionDialogShellClass()}>
        <div className="border-0 rounded-lg shadow-lg relative flex flex-col w-full bg-slate-black outline-none focus:outline-none">
          <div className={actionDialogBodyClass()}>
            <div className={actionDialogTitleClass()}>
              {isEdit ? 'Edit aliases' : 'New city'}
            </div>
            <div className={actionDialogMessageClass() + ' text-left w-full'}>
              <label className="block text-sm text-stone-gray mb-1.5">
                City name
              </label>
              <input
                type="text"
                value={name}
                autoFocus={!isEdit}
                readOnly={isEdit}
                placeholder="e.g. Bogotá"
                className={
                  'w-full rounded-xl bg-midnight border border-stone-gray/40 px-3.5 py-2.5 text-off-white text-sm outline-none focus:border-beaming-orange' +
                  (isEdit ? ' opacity-80 cursor-default' : '')
                }
                onChange={(e) => {
                  if (isEdit) return;
                  setName(e.target.value);
                  if (error) setError(null);
                }}
                onBlur={() => {
                  if (isEdit) return;
                  if (name.trim() && !lat.trim() && !lng.trim()) {
                    void runGeocode(name);
                  }
                }}
              />

              <div className="mt-4 flex items-center justify-between gap-2">
                <label className="block text-sm text-stone-gray">
                  Map center
                </label>
                <button
                  type="button"
                  disabled={geocoding || !name.trim()}
                  onClick={() => void runGeocode(name)}
                  className="text-xs text-beaming-orange disabled:opacity-40"
                >
                  {geocoding ? 'Looking up…' : 'Look up with Google'}
                </button>
              </div>
              <div className="mt-1.5 grid grid-cols-2 gap-2">
                <input
                  type="text"
                  inputMode="decimal"
                  value={lat}
                  placeholder="Latitude"
                  aria-label="Latitude"
                  className="w-full rounded-xl bg-midnight border border-stone-gray/40 px-3 py-2.5 text-off-white text-sm outline-none focus:border-beaming-orange"
                  onChange={(e) => setLat(e.target.value)}
                />
                <input
                  type="text"
                  inputMode="decimal"
                  value={lng}
                  placeholder="Longitude"
                  aria-label="Longitude"
                  className="w-full rounded-xl bg-midnight border border-stone-gray/40 px-3 py-2.5 text-off-white text-sm outline-none focus:border-beaming-orange"
                  onChange={(e) => setLng(e.target.value)}
                />
              </div>
              {geocodeStatus ? (
                <p className="text-xs text-stone-gray mt-1.5">{geocodeStatus}</p>
              ) : (
                <p className="text-xs text-stone-gray mt-1.5">
                  Uses the same geocode path as the map. Optional — leave blank
                  if you only need accounts for now.
                </p>
              )}

              <label className="block text-sm text-stone-gray mt-4 mb-1.5">
                Coverage radius (miles)
              </label>
              <input
                type="text"
                inputMode="decimal"
                value={radiusMiles}
                placeholder="25 (default)"
                aria-label="Coverage radius in miles"
                className="w-full rounded-xl bg-midnight border border-stone-gray/40 px-3.5 py-2.5 text-off-white text-sm outline-none focus:border-beaming-orange"
                onChange={(e) => setRadiusMiles(e.target.value)}
              />
              <p className="text-xs text-stone-gray mt-1.5">
                Biases Suggest (Places + OSM) around the pin. Not used to
                keep or drop events. Leave blank for ~25 miles.
              </p>

              <label className="block text-sm text-stone-gray mt-4 mb-1.5">
                Out-of-region miles
              </label>
              <input
                type="text"
                inputMode="decimal"
                value={outOfRegionMiles}
                placeholder="20"
                aria-label="Out-of-region miles from downtown"
                className="w-full rounded-xl bg-midnight border border-stone-gray/40 px-3.5 py-2.5 text-off-white text-sm outline-none focus:border-beaming-orange"
                onChange={(e) => setOutOfRegionMiles(e.target.value)}
              />
              <p className="text-xs text-stone-gray mt-1.5">
                Venues farther than this from the map center sort lower and
                get a quiet cue on the city page. Does not delete events.
                Default 20.
              </p>

              <div className="mt-4 flex items-center justify-between gap-2">
                <label className="block text-sm text-stone-gray">
                  Neighborhood aliases
                </label>
                <button
                  type="button"
                  disabled={suggesting || !name.trim()}
                  onClick={() => void runSuggest(name)}
                  className="text-xs text-beaming-orange disabled:opacity-40"
                >
                  {suggesting ? 'Suggesting…' : 'Suggest neighborhoods'}
                </button>
              </div>
              <textarea
                value={aliasesText}
                rows={4}
                placeholder={
                  'One per line or comma-separated.\nLeave empty to start with just the city name.'
                }
                className="w-full rounded-xl bg-midnight border border-stone-gray/40 px-3.5 py-2.5 text-off-white text-sm outline-none focus:border-beaming-orange resize-y min-h-[96px]"
                onChange={(e) => setAliasesText(e.target.value)}
              />
              {suggestions.length > 0 ? (
                <div className="mt-2">
                  <div className="flex flex-wrap items-center gap-2 mb-2">
                    <button
                      type="button"
                      disabled={pending.length === 0}
                      onClick={onAcceptAll}
                      className="text-xs rounded-lg px-2.5 py-1 border border-beaming-orange/50 text-beaming-orange hover:bg-beaming-orange/10 disabled:opacity-40"
                    >
                      Accept all
                    </button>
                    <button
                      type="button"
                      disabled={selectedPendingCount === 0}
                      onClick={onAcceptSelected}
                      className="text-xs rounded-lg px-2.5 py-1 border border-beaming-orange/50 text-beaming-orange hover:bg-beaming-orange/10 disabled:opacity-40"
                    >
                      Accept selected
                      {selectedPendingCount > 0
                        ? ` (${selectedPendingCount})`
                        : ''}
                    </button>
                    <button
                      type="button"
                      disabled={selectedSuggestionKeys.size === 0}
                      onClick={onClearSelection}
                      className="text-xs rounded-lg px-2.5 py-1 border border-stone-gray/40 text-stone-gray hover:bg-midnight disabled:opacity-40"
                    >
                      Clear
                    </button>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {suggestions.map((suggestion) => {
                      const key = suggestion.toLowerCase();
                      const used = usedAliasKeys.has(key);
                      const selected = selectedSuggestionKeys.has(key);
                      return (
                        <button
                          key={suggestion}
                          type="button"
                          disabled={used}
                          aria-pressed={selected && !used}
                          onClick={() =>
                            setSelectedSuggestionKeys((prev) =>
                              toggleSuggestionSelection(prev, suggestion)
                            )
                          }
                          className={
                            'text-xs rounded-lg px-2.5 py-1 border ' +
                            (used
                              ? 'border-stone-gray/30 text-stone-gray opacity-50'
                              : selected
                                ? 'border-beaming-orange bg-beaming-orange/20 text-beaming-orange'
                                : 'border-beaming-orange/50 text-beaming-orange hover:bg-beaming-orange/10')
                          }
                        >
                          {suggestion}
                        </button>
                      );
                    })}
                  </div>
                </div>
              ) : null}
              {suggestStatus ? (
                <p className="text-xs text-stone-gray mt-1.5">{suggestStatus}</p>
              ) : (
                <p className="text-xs text-stone-gray mt-1.5">
                  Aliases keep real neighborhood flyers when the AI marks them
                  OTHER. The city name is always included. Suggest merges
                  Google Places and free OSM places inside the coverage
                  radius — owner click only (rate-limited); Accept all or
                  Accept selected after Suggest.
                </p>
              )}

              {error ? (
                <p className="text-sm text-red-400 mt-3">{error}</p>
              ) : null}
            </div>

            <div className={actionDialogButtonsRowClass()}>
              <button
                type="button"
                className={actionDialogButtonClass('cancel')}
                onClick={onClose}
                disabled={saving}
              >
                Cancel
              </button>
              <button
                type="button"
                className={actionDialogButtonClass('submit')}
                onClick={() => void onSave()}
                disabled={saving}
              >
                {saving ? 'Saving…' : isEdit ? 'Save aliases' : 'Save city'}
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};

export default NewCityDialog;
