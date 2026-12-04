import React, { useEffect, useState } from 'react';
import {
  actionDialogBodyClass,
  actionDialogButtonClass,
  actionDialogButtonsRowClass,
  actionDialogMessageClass,
  actionDialogShellClass,
  actionDialogTitleClass,
} from '../../utils/actionDialogLayout';
import { geocodeLocation } from '../../utils/geocode';
import { createAdminCity } from '../../services/lib/admin';

export type NewCityResult = {
  name: string;
  center_lat?: number | null;
  center_lng?: number | null;
  aliases: string[];
};

type NewCityDialogProps = {
  open: boolean;
  onClose: () => void;
  onCreated: (city: NewCityResult) => void;
};

const parseAliasLines = (raw: string): string[] => {
  const parts = raw
    .split(/[\n,;]+/)
    .map((p) => p.trim())
    .filter(Boolean);
  const seen = new Set<string>();
  const out: string[] = [];
  for (const part of parts) {
    const key = part.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(part);
  }
  return out;
};

/**
 * Short New city… setup: name, geocode pin, editable neighborhood aliases.
 * Places suggestions stay empty until Console + Places wiring lands.
 */
const NewCityDialog = ({ open, onClose, onCreated }: NewCityDialogProps) => {
  const [name, setName] = useState('');
  const [aliasesText, setAliasesText] = useState('');
  const [lat, setLat] = useState('');
  const [lng, setLng] = useState('');
  const [geocodeStatus, setGeocodeStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [geocoding, setGeocoding] = useState(false);

  useEffect(() => {
    if (!open) return;
    setName('');
    setAliasesText('');
    setLat('');
    setLng('');
    setGeocodeStatus(null);
    setError(null);
    setSaving(false);
    setGeocoding(false);
  }, [open]);

  if (!open) return null;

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
      } else {
        setGeocodeStatus(
          'Could not find a pin — you can type latitude and longitude.'
        );
      }
    } catch {
      setGeocodeStatus(
        'Geocode failed — you can type latitude and longitude.'
      );
    } finally {
      setGeocoding(false);
    }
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
    if (
      (lat.trim() && Number.isNaN(center_lat)) ||
      (lng.trim() && Number.isNaN(center_lng))
    ) {
      setError('Latitude and longitude must be numbers.');
      setSaving(false);
      return;
    }
    try {
      const res = await createAdminCity({
        name: trimmed,
        center_lat,
        center_lng,
        aliases,
      });
      const data = res.data || {};
      onCreated({
        name: data.name || trimmed,
        center_lat: data.center_lat ?? center_lat,
        center_lng: data.center_lng ?? center_lng,
        aliases: Array.isArray(data.aliases) ? data.aliases : aliases,
      });
      onClose();
    } catch (e) {
      setError(`Could not save city: ${e}`);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="flex justify-center items-center backdrop-filter backdrop-blur-md overflow-x-hidden overflow-y-auto fixed inset-0 z-50 outline-none w-full focus:outline-none px-0">
      <div className={actionDialogShellClass()}>
        <div className="border-0 rounded-lg shadow-lg relative flex flex-col w-full bg-slate-black outline-none focus:outline-none">
          <div className={actionDialogBodyClass()}>
            <div className={actionDialogTitleClass()}>New city</div>
            <div className={actionDialogMessageClass() + ' text-left w-full'}>
              <label className="block text-sm text-stone-gray mb-1.5">
                City name
              </label>
              <input
                type="text"
                value={name}
                autoFocus
                placeholder="e.g. Bogotá"
                className="w-full rounded-xl bg-midnight border border-stone-gray/40 px-3.5 py-2.5 text-off-white text-sm outline-none focus:border-beaming-orange"
                onChange={(e) => {
                  setName(e.target.value);
                  if (error) setError(null);
                }}
                onBlur={() => {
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
                Neighborhood aliases
              </label>
              <textarea
                value={aliasesText}
                rows={4}
                placeholder={
                  'One per line or comma-separated.\nLeave empty to start with just the city name.\n(Places suggestions not wired yet.)'
                }
                className="w-full rounded-xl bg-midnight border border-stone-gray/40 px-3.5 py-2.5 text-off-white text-sm outline-none focus:border-beaming-orange resize-y min-h-[96px]"
                onChange={(e) => setAliasesText(e.target.value)}
              />
              <p className="text-xs text-stone-gray mt-1.5">
                Aliases keep real neighborhood flyers when the AI marks them
                OTHER. The city name is always included.
              </p>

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
