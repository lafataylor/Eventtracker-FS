import React, { useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useMap } from '@vis.gl/react-google-maps';

/**
 * Lat/lng-anchored HTML marker via OverlayView (overlayMouseTarget).
 *
 * Used on Radar so the Map can omit mapId and apply client JSON styles on
 * first paint. Cloud map IDs (needed by the marker library's advanced pins)
 * make Google ignore Map `styles` (2026-12-06).
 */
export default function HtmlMapMarker({
  position,
  zIndex = 10,
  title,
  onClick,
  children,
}: {
  position: google.maps.LatLngLiteral;
  zIndex?: number;
  title?: string;
  onClick?: () => void;
  children: React.ReactNode;
}) {
  const map = useMap();
  const onClickRef = useRef(onClick);
  onClickRef.current = onClick;

  const container = useMemo(() => {
    if (typeof document === 'undefined') return null;
    const el = document.createElement('div');
    el.style.position = 'absolute';
    // Center on the lat/lng (matches prior radar-pin-anchor offset used when
    // advanced pins anchored at bottom-center).
    el.style.transform = 'translate(-50%, -50%)';
    el.style.willChange = 'left, top';
    return el;
  }, []);

  const [mounted, setMounted] = useState(false);

  useEffect(() => {
    if (!map || !container || typeof google === 'undefined') return;
    const el = container;

    el.title = title ?? '';
    el.style.zIndex = String(zIndex);
    el.style.cursor = onClickRef.current ? 'pointer' : '';

    const handleClick = (event: MouseEvent) => {
      event.stopPropagation();
      onClickRef.current?.();
    };
    el.addEventListener('click', handleClick);

    class PinOverlay extends google.maps.OverlayView {
      onAdd() {
        this.getPanes()?.overlayMouseTarget.appendChild(el);
        setMounted(true);
      }

      draw() {
        const projection = this.getProjection();
        if (!projection) return;
        const point = projection.fromLatLngToDivPixel(
          new google.maps.LatLng(position.lat, position.lng)
        );
        if (!point) return;
        el.style.left = `${point.x}px`;
        el.style.top = `${point.y}px`;
      }

      onRemove() {
        setMounted(false);
        el.parentNode?.removeChild(el);
      }
    }

    const overlay = new PinOverlay();
    overlay.setMap(map);

    return () => {
      el.removeEventListener('click', handleClick);
      overlay.setMap(null);
    };
  }, [map, container, position.lat, position.lng, zIndex, title]);

  if (!container || !mounted) return null;
  return createPortal(children, container);
}
