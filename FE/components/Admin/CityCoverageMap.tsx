import React, { useEffect } from 'react';
import {
  AdvancedMarker,
  Circle,
  Map,
  Pin,
  useMap,
} from '@vis.gl/react-google-maps';
import { resolveGoogleMapsMapId } from '../../utils/googleMapsMapId';
import { milesToMeters } from '../../utils/cityCoverage';

export type LatLng = { lat: number; lng: number };

type CityCoverageMapProps = {
  center: LatLng;
  radiusMiles: number;
  /** Bump when the city is re-geocoded so the map re-fits the circle. */
  fitToken?: number;
  onCenterChange: (next: LatLng) => void;
};

/** Fit the map so the coverage circle stays in view after search / radius edits. */
const FitCoverageBounds = ({
  center,
  radiusMiles,
  fitToken = 0,
}: {
  center: LatLng;
  radiusMiles: number;
  fitToken?: number;
}) => {
  const map = useMap();

  useEffect(() => {
    if (!map || typeof google === 'undefined') return;
    // Read latest center when fitToken / radius changes; omit center from
    // deps so dragging the pin does not keep re-fitting the camera.
    const circle = new google.maps.Circle({
      center,
      radius: milesToMeters(radiusMiles),
    });
    const bounds = circle.getBounds();
    if (bounds) {
      map.fitBounds(bounds, 24);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [map, radiusMiles, fitToken]);

  return null;
};

/**
 * Interactive coverage map for New city / Edit city: draggable center pin
 * and a live circle whose radius follows the miles slider (LAF-150).
 */
const CityCoverageMap = ({
  center,
  radiusMiles,
  fitToken = 0,
  onCenterChange,
}: CityCoverageMapProps) => {
  const radiusM = milesToMeters(radiusMiles);

  return (
    <div className="w-full h-[220px] sm:h-[260px] rounded-xl overflow-hidden border border-stone-gray/40 bg-midnight">
      <Map
        defaultCenter={center}
        defaultZoom={10}
        mapId={resolveGoogleMapsMapId()}
        className="w-full h-full"
        gestureHandling="greedy"
        disableDefaultUI={false}
        zoomControl={true}
        mapTypeControl={false}
        streetViewControl={false}
        fullscreenControl={false}
        clickableIcons={false}
      >
        <FitCoverageBounds
          center={center}
          radiusMiles={radiusMiles}
          fitToken={fitToken}
        />
        <Circle
          center={center}
          radius={radiusM}
          strokeColor="#DA702C"
          strokeOpacity={0.95}
          strokeWeight={2}
          fillColor="#DA702C"
          fillOpacity={0.18}
          clickable={false}
        />
        <AdvancedMarker
          position={center}
          draggable
          title="Drag to set city center"
          onDragEnd={(e) => {
            const ll = e.latLng;
            if (!ll) return;
            onCenterChange({ lat: ll.lat(), lng: ll.lng() });
          }}
        >
          <Pin
            background="#DA702C"
            borderColor="#BC5215"
            glyphColor="#171615"
          />
        </AdvancedMarker>
      </Map>
    </div>
  );
};

export default CityCoverageMap;
