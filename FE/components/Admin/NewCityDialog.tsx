import React, { useEffect, useState } from 'react';
import { FiPlus, FiSearch, FiX } from 'react-icons/fi';
import { APIProvider } from '@vis.gl/react-google-maps';
import {
  actionDialogButtonClass,
  actionDialogButtonsRowClass,
} from '../../utils/actionDialogLayout';
import {
  addManualAlias,
  aliasesForSave,
  clearAliasSelection,
  normalizeAliasList,
  removeAlias,
  removeSelectedAliases,
  selectAllAliasKeys,
  toggleSuggestionSelection,
} from '../../utils/cityAliasEditor';
import {
  DEFAULT_COVERAGE_RADIUS_MILES,
  MAX_COVERAGE_RADIUS_MILES,
  MIN_COVERAGE_RADIUS_MILES,
  clampCoverageMiles,
  formatCoverageMilesLabel,
  resolveInitialCoverageMiles,
} from '../../utils/cityCoverage';
import { geocodeLocation } from '../../utils/geocode';
import {
  createAdminCity,
  lookupAdminCityTimezone,
  suggestAdminCityPlaces,
  updateAdminCity,
} from '../../services/lib/admin';
import CityCoverageMap, { LatLng } from './CityCoverageMap';

export type NewCityResult = {
  id?: number | null;
  name: string;
  center_lat?: number | null;
  center_lng?: number | null;
  coverage_radius_miles?: number | null;
  out_of_region_miles?: number | null;
  aliases: string[];
  timezone?: string | null;
};

/** Existing registry row when opening Edit city… */
export type EditableCity = {
  id?: number | null;
  name: string;
  center_lat?: number | null;
  center_lng?: number | null;
  coverage_radius_miles?: number | null;
  out_of_region_miles?: number | null;
  aliases?: string[];
  timezone?: string | null;
};

type NewCityDialogProps = {
  open: boolean;
  onClose: () => void;
  onCreated: (city: NewCityResult) => void;
  /** Fired after a successful PUT when editing an existing city. */
  onUpdated?: (city: NewCityResult) => void;
  /** When set, dialog edits this city (PUT /admin/cities/) instead of create. */
  initialCity?: EditableCity | null;
};

const mapsApiKey = () =>
  (process.env.NEXT_PUBLIC_GOOGLE_MAPS_API_KEY as string) || '';

/**
 * New city… / Edit city… : city search, interactive map + coverage circle,
 * one Coverage radius (miles) for alias bias and out-of-region sort, and
 * removable location-alias chips (LAF-150). No visible lat/lng fields.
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
  const [aliases, setAliases] = useState<string[]>([]);
  const [selectedAliasKeys, setSelectedAliasKeys] = useState<Set<string>>(
    () => new Set()
  );
  const [manualAlias, setManualAlias] = useState('');
  const [center, setCenter] = useState<LatLng | null>(null);
  const [radiusMiles, setRadiusMiles] = useState(DEFAULT_COVERAGE_RADIUS_MILES);
  const [fitToken, setFitToken] = useState(0);
  const [mapStatus, setMapStatus] = useState<string | null>(null);
  const [suggestStatus, setSuggestStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [geocoding, setGeocoding] = useState(false);
  const [suggesting, setSuggesting] = useState(false);
  const [timezone, setTimezone] = useState('');
  const [timezoneTouched, setTimezoneTouched] = useState(false);
  const [timezoneStatus, setTimezoneStatus] = useState<string | null>(null);
  useEffect(() => {
    if (!open) return;
    if (initialCity?.name) {
      const seedAliases = normalizeAliasList(initialCity.aliases || []);
      setName(initialCity.name);
      setAliases(seedAliases);
      setSelectedAliasKeys(selectAllAliasKeys(seedAliases));
      const hasPin =
        typeof initialCity.center_lat === 'number' &&
        typeof initialCity.center_lng === 'number';
      setCenter(
        hasPin
          ? {
              lat: initialCity.center_lat as number,
              lng: initialCity.center_lng as number,
            }
          : null
      );
      setRadiusMiles(
        resolveInitialCoverageMiles(
          initialCity.coverage_radius_miles,
          initialCity.out_of_region_miles
        )
      );
      setFitToken((t) => t + 1);
      setMapStatus(
        hasPin ? 'Drag the pin or adjust coverage radius.' : null
      );
      setTimezone((initialCity.timezone || '').trim());
      setTimezoneTouched(Boolean((initialCity.timezone || '').trim()));
      setTimezoneStatus(
        (initialCity.timezone || '').trim()
          ? null
          : hasPin
            ? 'Looking up timezone from the pin…'
            : 'Timezone stays empty until a pin is set.'
      );
      if (hasPin && !(initialCity.timezone || '').trim()) {
        void lookupTimezone({
          lat: initialCity.center_lat as number,
          lng: initialCity.center_lng as number,
        });
      }
    } else {
      setName('');
      setAliases([]);
      setSelectedAliasKeys(new Set());
      setCenter(null);
      setRadiusMiles(DEFAULT_COVERAGE_RADIUS_MILES);
      setFitToken(0);
      setMapStatus(null);
      setTimezone('');
      setTimezoneTouched(false);
      setTimezoneStatus('Timezone stays empty until a pin is set.');
    }
    setManualAlias('');
    setSuggestStatus(null);
    setError(null);
    setSaving(false);
    setGeocoding(false);
    setSuggesting(false);
  }, [open, initialCity]);

  if (!open) return null;

  const selectedCount = aliases.filter((a) =>
    selectedAliasKeys.has(a.toLowerCase())
  ).length;

  const runSuggest = async (
    cityName: string,
    coords?: LatLng | null,
    radius?: number
  ) => {
    const trimmed = cityName.trim();
    if (!trimmed) return;
    setSuggesting(true);
    setSuggestStatus('Looking up neighborhood suggestions…');
    try {
      const latNum = coords?.lat ?? center?.lat ?? null;
      const lngNum = coords?.lng ?? center?.lng ?? null;
      const radiusVal = clampCoverageMiles(radius ?? radiusMiles);
      const res = await suggestAdminCityPlaces({
        name: trimmed,
        lat:
          typeof latNum === 'number' && !Number.isNaN(latNum) ? latNum : null,
        lng:
          typeof lngNum === 'number' && !Number.isNaN(lngNum) ? lngNum : null,
        radius_miles: radiusVal,
      });
      const data = res.data || {};
      const rows = Array.isArray(data.places_suggestions)
        ? data.places_suggestions
        : [];
      const cleaned = normalizeAliasList(
        rows.map((s: unknown) => String(s || '').trim()).filter(Boolean)
      );
      const sources = data.suggestion_sources || {};
      const placesN =
        typeof sources.places === 'number' ? sources.places : null;
      const osmN = typeof sources.osm === 'number' ? sources.osm : null;
      const sourceHint =
        placesN != null && osmN != null
          ? ` · Places ${placesN}, OSM ${osmN}`
          : '';
      setAliases(cleaned);
      setSelectedAliasKeys(selectAllAliasKeys(cleaned));
      setSuggestStatus(
        cleaned.length
          ? `${cleaned.length} location alias${cleaned.length === 1 ? '' : 'es'}${sourceHint}`
          : 'No neighborhood suggestions — add aliases by hand.'
      );
    } catch {
      setSuggestStatus(
        'Neighborhood suggestions unavailable — add aliases by hand.'
      );
    } finally {
      setSuggesting(false);
    }
  };

  const lookupTimezone = async (coords: LatLng | null) => {
    if (!coords) {
      setTimezone('');
      setTimezoneTouched(false);
      setTimezoneStatus('Timezone stays empty until a pin is set.');
      return;
    }
    setTimezoneStatus('Looking up timezone from the pin…');
    try {
      const res = await lookupAdminCityTimezone({
        lat: coords.lat,
        lng: coords.lng,
      });
      const zone = String(res.data?.timezone || '').trim();
      setTimezone(zone);
      setTimezoneTouched(false);
      setTimezoneStatus(
        zone
          ? 'Looked up from the map pin. You can type a different zone.'
          : 'No timezone for this pin — leave empty or type a zone.'
      );
    } catch {
      setTimezoneStatus(
        'Timezone lookup failed — type a zone or save and try again.'
      );
    }
  };

  const runGeocode = async (cityName: string, alsoSuggest: boolean) => {
    const trimmed = cityName.trim();
    if (!trimmed) return;
    setGeocoding(true);
    setMapStatus('Looking up map center…');
    try {
      const coords = await geocodeLocation(trimmed);
      if (coords) {
        setCenter(coords);
        setFitToken((t) => t + 1);
        setMapStatus('Drag the pin or adjust coverage radius.');
        void lookupTimezone(coords);
        if (alsoSuggest) {
          void runSuggest(trimmed, coords);
        }
      } else {
        setMapStatus(
          'Could not find a pin — try a different city name.'
        );
        if (alsoSuggest) {
          void runSuggest(trimmed);
        }
      }
    } catch {
      setMapStatus('Map lookup failed — try a different city name.');
      if (alsoSuggest) {
        void runSuggest(trimmed);
      }
    } finally {
      setGeocoding(false);
    }
  };

  const onSearchCity = () => {
    if (isEdit) return;
    const trimmed = name.trim();
    if (!trimmed) {
      setError('Enter a city name.');
      return;
    }
    setError(null);
    void runGeocode(trimmed, true);
  };

  const onAddManualAlias = () => {
    const next = addManualAlias(aliases, manualAlias);
    if (!next) {
      setSuggestStatus(
        manualAlias.trim()
          ? 'That alias is already in the list.'
          : 'Type an alias to add.'
      );
      return;
    }
    setAliases(next);
    setSelectedAliasKeys((prev) => {
      const copy = new Set(prev);
      copy.add(manualAlias.trim().toLowerCase());
      return copy;
    });
    setManualAlias('');
    setSuggestStatus(null);
  };

  const onSave = async () => {
    const trimmed = name.trim();
    if (!trimmed) {
      setError('Enter a city name.');
      return;
    }
    setError(null);
    setSaving(true);
    // Persist every chip still listed; flush Add alias… text if Save is hit
    // before + / Enter (LAF-162).
    const savedAliases = aliasesForSave(
      aliases,
      selectedAliasKeys,
      manualAlias
    );
    if (savedAliases.length !== aliases.length || manualAlias.trim()) {
      setAliases(savedAliases);
      setSelectedAliasKeys(selectAllAliasKeys(savedAliases));
      setManualAlias('');
    }
    const center_lat = center?.lat ?? null;
    const center_lng = center?.lng ?? null;
    // One Coverage radius drives alias bias AND out-of-region sort.
    const coverage_radius_miles = clampCoverageMiles(radiusMiles);
    const out_of_region_miles = coverage_radius_miles;
    try {
      if (isEdit) {
        const res = await updateAdminCity({
          id: initialCity?.id ?? null,
          name: trimmed,
          // Keep rename on the opened row when id is missing (LAF-162).
          previous_name: initialCity?.name || null,
          center_lat,
          center_lng,
          coverage_radius_miles,
          out_of_region_miles,
          aliases: savedAliases,
          timezone: timezone.trim() || null,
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
          aliases: Array.isArray(data.aliases) ? data.aliases : savedAliases,
          timezone: data.timezone ?? (timezone.trim() || null),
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
          aliases: savedAliases,
          timezone: timezone.trim() || null,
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
          aliases: Array.isArray(data.aliases) ? data.aliases : savedAliases,
          timezone: data.timezone ?? (timezone.trim() || null),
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

  const hasMapsKey = Boolean(mapsApiKey());

  return (
    <div className="flex justify-center items-center backdrop-filter backdrop-blur-md overflow-x-hidden overflow-y-auto fixed inset-0 z-50 outline-none w-full focus:outline-none px-0">
      <div className="relative my-4 mx-3 sm:mx-auto w-auto sm:w-[560px] max-w-full max-h-[92vh]">
        <div className="border-0 rounded-xl shadow-lg relative flex flex-col w-full bg-slate-black outline-none focus:outline-none max-h-[92vh] overflow-y-auto">
          <div className="flex flex-col py-5 px-4 sm:py-6 sm:px-6 gap-4">
            <div className="font-medium text-lg sm:text-xl text-beaming-orange text-center">
              {isEdit ? 'Edit city' : 'New city'}
            </div>

            <div className="w-full text-left">
              <label className="block text-sm text-stone-gray mb-1.5">
                City
              </label>
              <div className="flex gap-2">
                <input
                  type="text"
                  value={name}
                  autoFocus={!isEdit}
                  placeholder={isEdit ? 'City name' : 'Search city…'}
                  aria-label={isEdit ? 'City name' : 'City search'}
                  className="flex-1 min-w-0 rounded-xl bg-midnight border border-stone-gray/40 px-3.5 py-2.5 text-off-white text-sm outline-none focus:border-beaming-orange"
                  onChange={(e) => {
                    setName(e.target.value);
                    if (error) setError(null);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      e.preventDefault();
                      if (!isEdit) onSearchCity();
                    }
                  }}
                />
                {!isEdit ? (
                  <button
                    type="button"
                    disabled={geocoding || !name.trim()}
                    onClick={onSearchCity}
                    aria-label="Search city"
                    className="shrink-0 rounded-xl bg-beaming-orange text-midnight px-3.5 py-2.5 disabled:opacity-40 hover:bg-beaming-orange-light"
                  >
                    <FiSearch className="w-4 h-4" />
                  </button>
                ) : null}
              </div>
            </div>

            <div className="w-full">
              {center && hasMapsKey ? (
                <APIProvider apiKey={mapsApiKey()}>
                  <CityCoverageMap
                    center={center}
                    radiusMiles={radiusMiles}
                    fitToken={fitToken}
                    onCenterChange={(next) => {
                      setCenter(next);
                      void lookupTimezone(next);
                    }}
                  />
                </APIProvider>
              ) : (
                <div className="w-full h-[220px] sm:h-[260px] rounded-xl border border-stone-gray/40 bg-midnight flex items-center justify-center px-4">
                  <p className="text-sm text-stone-gray text-center">
                    {geocoding
                      ? 'Looking up map…'
                      : hasMapsKey
                        ? 'Search a city to place the coverage map.'
                        : 'Map preview needs a Google Maps key on this machine.'}
                  </p>
                </div>
              )}
              {mapStatus ? (
                <p className="text-xs text-stone-gray mt-1.5">{mapStatus}</p>
              ) : null}
            </div>

            <div className="w-full text-left">
              <label
                htmlFor="city-timezone"
                className="block text-sm text-stone-gray mb-1.5"
              >
                Timezone
              </label>
              <input
                id="city-timezone"
                type="text"
                value={timezone}
                placeholder="Looked up from the pin"
                aria-label="City timezone"
                className="w-full rounded-xl bg-midnight border border-stone-gray/40 px-3.5 py-2.5 text-off-white text-sm outline-none focus:border-beaming-orange"
                onChange={(e) => {
                  setTimezone(e.target.value);
                  setTimezoneTouched(true);
                  setTimezoneStatus('Manual override. Save to keep this zone.');
                }}
              />
              {timezoneStatus ? (
                <p className="text-xs text-stone-gray mt-1.5">{timezoneStatus}</p>
              ) : null}
            </div>

            <div className="w-full">
              <div className="flex items-end justify-between gap-3 mb-2">
                <label
                  htmlFor="coverage-radius-slider"
                  className="block text-sm text-stone-gray"
                >
                  Coverage radius
                </label>
                <span
                  className="text-base sm:text-lg font-semibold text-beaming-orange tabular-nums"
                  aria-live="polite"
                >
                  {formatCoverageMilesLabel(radiusMiles)}
                </span>
              </div>
              <input
                id="coverage-radius-slider"
                type="range"
                min={MIN_COVERAGE_RADIUS_MILES}
                max={MAX_COVERAGE_RADIUS_MILES}
                step={1}
                value={radiusMiles}
                aria-label="Coverage radius in miles"
                aria-valuemin={MIN_COVERAGE_RADIUS_MILES}
                aria-valuemax={MAX_COVERAGE_RADIUS_MILES}
                aria-valuenow={radiusMiles}
                aria-valuetext={formatCoverageMilesLabel(radiusMiles)}
                className="w-full h-2 rounded-full appearance-none cursor-pointer bg-stone-gray/40 accent-beaming-orange"
                onChange={(e) =>
                  setRadiusMiles(clampCoverageMiles(Number(e.target.value)))
                }
              />
              <p className="text-xs text-stone-gray mt-1.5">
                Biases alias suggestions and how far venues sort as
                out-of-region. Does not delete events.
              </p>
            </div>

            <div className="w-full">
              <div className="flex items-center justify-between gap-2 mb-2">
                <label className="block text-sm text-stone-gray">
                  Location aliases
                  <span className="text-beaming-orange ml-1.5 tabular-nums">
                    ({selectedCount})
                  </span>
                </label>
                <button
                  type="button"
                  disabled={suggesting || !name.trim()}
                  onClick={() => void runSuggest(name)}
                  className="text-xs font-medium text-beaming-orange disabled:opacity-40"
                >
                  {suggesting ? 'Regenerating…' : 'Regenerate'}
                </button>
              </div>

              <div className="flex flex-wrap items-center gap-2 mb-2">
                <button
                  type="button"
                  disabled={aliases.length === 0}
                  onClick={() =>
                    setSelectedAliasKeys(selectAllAliasKeys(aliases))
                  }
                  className="text-xs rounded-lg px-2.5 py-1 border border-beaming-orange/50 text-beaming-orange hover:bg-beaming-orange/10 disabled:opacity-40"
                >
                  Select all
                </button>
                <button
                  type="button"
                  disabled={selectedCount === 0}
                  onClick={() => {
                    const next = removeSelectedAliases(
                      aliases,
                      selectedAliasKeys
                    );
                    setAliases(next);
                    setSelectedAliasKeys(clearAliasSelection());
                  }}
                  className="text-xs rounded-lg px-2.5 py-1 border border-stone-gray/40 text-stone-gray hover:bg-midnight disabled:opacity-40"
                >
                  Remove selected
                </button>
                <button
                  type="button"
                  disabled={aliases.length === 0}
                  onClick={() => {
                    // Empty the list (membership), not just selection —
                    // greying chips used to leave them visible while Save
                    // dropped them (LAF-162).
                    setAliases([]);
                    setSelectedAliasKeys(clearAliasSelection());
                  }}
                  className="text-xs rounded-lg px-2.5 py-1 border border-stone-gray/40 text-stone-gray hover:bg-midnight disabled:opacity-40"
                >
                  Clear all
                </button>
              </div>

              {aliases.length > 0 ? (
                <div className="flex flex-wrap gap-1.5 mb-3 max-h-40 overflow-y-auto">
                  {aliases.map((alias) => {
                    const key = alias.toLowerCase();
                    const selected = selectedAliasKeys.has(key);
                    return (
                      <span
                        key={alias}
                        className={
                          'inline-flex items-center gap-1 text-xs rounded-lg pl-2.5 pr-1 py-1 border ' +
                          (selected
                            ? 'border-beaming-orange bg-beaming-orange/20 text-beaming-orange'
                            : 'border-stone-gray/40 text-stone-gray')
                        }
                      >
                        <button
                          type="button"
                          aria-pressed={selected}
                          onClick={() =>
                            setSelectedAliasKeys((prev) =>
                              toggleSuggestionSelection(prev, alias)
                            )
                          }
                          className="text-left"
                        >
                          {alias}
                        </button>
                        <button
                          type="button"
                          aria-label={`Remove ${alias}`}
                          onClick={() => {
                            setAliases((prev) => removeAlias(prev, alias));
                            setSelectedAliasKeys((prev) => {
                              const next = new Set(prev);
                              next.delete(key);
                              return next;
                            });
                          }}
                          className="p-0.5 rounded hover:bg-beaming-orange/20"
                        >
                          <FiX className="w-3.5 h-3.5" />
                        </button>
                      </span>
                    );
                  })}
                </div>
              ) : (
                <p className="text-xs text-stone-gray mb-3">
                  Search a city or tap Regenerate to fill neighborhood chips.
                </p>
              )}

              <div className="flex gap-2">
                <input
                  type="text"
                  value={manualAlias}
                  placeholder="Add alias…"
                  aria-label="Add location alias"
                  className="flex-1 min-w-0 rounded-xl bg-midnight border border-stone-gray/40 px-3.5 py-2 text-off-white text-sm outline-none focus:border-beaming-orange"
                  onChange={(e) => setManualAlias(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      e.preventDefault();
                      onAddManualAlias();
                    }
                  }}
                />
                <button
                  type="button"
                  onClick={onAddManualAlias}
                  aria-label="Add alias"
                  className="shrink-0 rounded-xl border border-beaming-orange/50 text-beaming-orange px-3 py-2 hover:bg-beaming-orange/10"
                >
                  <FiPlus className="w-4 h-4" />
                </button>
              </div>
              {suggestStatus ? (
                <p className="text-xs text-stone-gray mt-1.5">{suggestStatus}</p>
              ) : null}
            </div>

            {error ? (
              <p className="text-sm text-red-400">{error}</p>
            ) : null}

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
                {saving ? 'Saving…' : 'Save city'}
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};

export default NewCityDialog;
