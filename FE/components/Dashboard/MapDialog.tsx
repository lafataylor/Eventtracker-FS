import React, { useEffect, useState } from 'react';
import {
  APIProvider,
  Map,
  AdvancedMarker,
  useMap,
  useMapsLibrary,
} from '@vis.gl/react-google-maps';
import { useStore } from '../../store/store';
import { hideMap } from '../../store/actions/mapDialog';
import { FiX } from 'react-icons/fi';
import Spinner from '../Spinner';
import BottomDrawer from './BottomDrawer';
import { resolveGoogleMapsMapId } from '../../utils/googleMapsMapId';
import { isFinishedVenuePin } from '../../utils/geocodeConstants';
import { persistVenueCoords } from '../../utils/persistVenueCoords';
import { buildExternalMapsUrls } from '../../utils/externalMapsUrls';

interface MapDialogProps {
  setIsMapDialogOpen: (open: boolean) => void;
}

type LatLng = { lat: number; lng: number };

// AdvancedMarker must wait for the map instance; attaching early throws
// getRootNode inside maps-api-v3 (same crash as city-page map view).
const DialogMarker = ({ position }: { position: google.maps.LatLngLiteral }) => {
  const map = useMap();
  if (!map) return null;
  return <AdvancedMarker position={position} />;
};

/**
 * Resolve pin coords after Maps JS is loaded. Backend /admin/geocode/ often
 * 403s (referrer-restricted key); the old code then fell back to CA-center
 * (Fresno) before the Geocoder existed. Client geocode here uses the same
 * browser key with a valid referrer, so the pin matches Open in Maps.
 */
const GeocodedMapPane = ({
  location,
  seedCoords,
  lookupPending,
  venueId,
}: {
  location: string;
  seedCoords: LatLng | null;
  lookupPending: boolean;
  venueId: number | null;
}) => {
  const usableSeed = isFinishedVenuePin(seedCoords) ? seedCoords : null;
  const [coords, setCoords] = useState<LatLng | null>(usableSeed);
  const [failed, setFailed] = useState(false);
  const geocoding = useMapsLibrary('geocoding');

  const seedLat = usableSeed?.lat;
  const seedLng = usableSeed?.lng;

  useEffect(() => {
    if (seedLat != null && seedLng != null) {
      setCoords({ lat: seedLat, lng: seedLng });
      setFailed(false);
    } else {
      setCoords(null);
      setFailed(false);
    }
  }, [seedLat, seedLng, location]);

  useEffect(() => {
    // showMap owns the first lookup (backend cache, then client fallback).
    // Client-geocode here only after that lookup finishes without a pin.
    if (lookupPending || coords || !location || !geocoding) return;

    let cancelled = false;
    const geocoder = new geocoding.Geocoder();
    geocoder.geocode({ address: location }, (results, status) => {
      if (cancelled) return;
      if (status === 'OK' && results?.[0]) {
        const loc = results[0].geometry.location;
        const next = { lat: loc.lat(), lng: loc.lng() };
        if (!isFinishedVenuePin(next)) {
          setFailed(true);
          return;
        }
        setCoords(next);
        if (typeof venueId === 'number') {
          void persistVenueCoords({
            venueId,
            lat: next.lat,
            lng: next.lng,
            address: location,
          });
        }
      } else {
        console.warn('MapDialog client geocode failed:', status);
        setFailed(true);
      }
    });

    return () => {
      cancelled = true;
    };
  }, [coords, location, geocoding, lookupPending, venueId]);

  if (!coords) {
    if (lookupPending) {
      return <Spinner size={66} colorClass="text-beaming-orange" />;
    }
    if (failed) {
      return (
        <p className="text-stone-gray text-center px-4">
          Couldn&apos;t place this address on the map. Use Open in Maps instead.
        </p>
      );
    }
    return <Spinner size={66} colorClass="text-beaming-orange" />;
  }

  // key remounts when geocode lands; defaultCenter alone would keep the first
  // (wrong) center if the Map had already mounted.
  return (
    <Map
      key={`${coords.lat},${coords.lng}`}
      defaultZoom={18}
      defaultCenter={coords}
      disableDefaultUI={false}
      zoomControl={true}
      clickableIcons={true}
      gestureHandling="greedy"
      mapId={resolveGoogleMapsMapId()}
      className="map-container"
    >
      <DialogMarker position={coords} />
    </Map>
  );
};

const MapDialog: React.FC<MapDialogProps> = ({ setIsMapDialogOpen }) => {
  const [state, dispatch] = useStore();
  const { mapDialog, loader } = state;

  // Open in Maps uses the address string — that path stayed correct while the
  // preview pin used failed-geocode fallback coords near Fresno.
  const { googleWeb, androidGeo, appleMaps, googleIos } = buildExternalMapsUrls(
    mapDialog.location
  );

  const [isDrawerOpen, setIsDrawerOpen] = useState(false);

  const getDeviceType = () => {
    if (typeof navigator !== 'undefined') {
      const ua = navigator.userAgent.toLowerCase();
      if (ua.includes('android')) return 'android';
      if (ua.includes('iphone') || ua.includes('ipad')) return 'ios';
    }
    return 'desktop';
  };

  const deviceType = getDeviceType();
  const isMobile = deviceType !== 'desktop';

  const handleOpenMaps = () => {
    if (isMobile) {
      // Chooser lives in BottomDrawer (z above this dialog). Without that
      // stack, the sheet opens under the map and looks like a dead button.
      setIsDrawerOpen(true);
    } else {
      window.open(googleWeb, '_blank', 'noopener,noreferrer');
    }
  };

  const openGoogleMapApp = () => {
    if (deviceType === 'ios') {
      window.location.href = googleIos;
    } else if (deviceType === 'android') {
      window.location.href = androidGeo;
    }
    setIsDrawerOpen(false);
  };

  const openAppleMapApp = () => {
    if (deviceType === 'ios') {
      window.location.href = appleMaps;
    }
    setIsDrawerOpen(false);
  };

  const stillLoadingBackend = !!loader?.isSpinnerVisible;
  const canOpenExternal = !!mapDialog.location && !stillLoadingBackend;

  return (
    <>
      <div
        className="fixed top-0 left-0 z-[70] flex justify-center items-center w-full h-full backdrop-blur-sm"
        onClick={() => {
          setIsMapDialogOpen(false);
          hideMap()(dispatch);
        }}
      >
        <APIProvider
          apiKey={process.env.NEXT_PUBLIC_GOOGLE_MAPS_API_KEY as string}
        >
          <div
            className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 lg:w-[70vw] h-[90%] w-full flex flex-col p-5 gap-5 lg:rounded-lg rounded-3xl bg-slate-black shadow-[8px_8px_32px_rgba(0,0,0,0.25)] shadow-transparent-black overflow-auto"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex justify-between">
              <h1 className="font-medium text-white text-2xl">
                {mapDialog.location}
              </h1>
              <FiX
                onClick={() => {
                  setIsMapDialogOpen(false);
                  hideMap()(dispatch);
                }}
                className="flex flex-shrink-0 justify-end w-5 h-5 lg:w-7 lg:h-7 hover:cursor-pointer text-white"
              />
            </div>
            <div className="h-[100%] flex rounded-xl items-center justify-center">
              {stillLoadingBackend || !mapDialog.location ? (
                <Spinner size={66} colorClass="text-beaming-orange" />
              ) : (
                <GeocodedMapPane
                  location={mapDialog.location}
                  seedCoords={mapDialog.coordinates}
                  lookupPending={!!mapDialog.lookupPending}
                  venueId={
                    typeof mapDialog.venueId === 'number'
                      ? mapDialog.venueId
                      : null
                  }
                />
              )}
            </div>
            <button
              className={`bg-beaming-orange text-black hover:bg-beaming-orange-dark border-beaming-orange-dark mx-auto flex w-64 justify-center items-center rounded-lg border-2 gap-4 p-3 font-medium self-end hover:cursor-pointer ${
                !canOpenExternal
                  ? 'opacity-80 bg-beaming-orange-dark cursor-not-allowed'
                  : ''
              }`}
              onClick={handleOpenMaps}
              disabled={!canOpenExternal}
            >
              <img className="w-5" src="/images/buy.svg" alt="Map Icon" />
              <span>Open in Maps</span>
            </button>
          </div>
        </APIProvider>
      </div>

      {isMobile && (
        <BottomDrawer
          isOpen={isDrawerOpen}
          onClose={() => setIsDrawerOpen(false)}
        >
          <div className="flex flex-col font-semibold gap-3">
            {deviceType === 'ios' ? (
              <>
                <button
                  className="flex justify-start py-2 rounded  px-4"
                  onClick={openAppleMapApp}
                >
                  Open in Maps
                </button>
                <button
                  className="flex justify-start py-2 rounded  px-4"
                  onClick={openGoogleMapApp}
                >
                  Open in Google Maps
                </button>
              </>
            ) : deviceType === 'android' ? (
              <button
                className="flex justify-start py-2 rounded  px-4"
                onClick={openGoogleMapApp}
              >
                Open in Google Maps App
              </button>
            ) : null}
          </div>
          <button
            className="mt-4 text-gray-600 underline"
            onClick={() => setIsDrawerOpen(false)}
          >
            Cancel
          </button>
        </BottomDrawer>
      )}
    </>
  );
};

export default MapDialog;
