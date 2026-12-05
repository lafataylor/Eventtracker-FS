import React, { useEffect, useRef, useState } from 'react';
import { useMap } from '@vis.gl/react-google-maps';
import {
  RADAR_HIT_MS,
  detectSweepCrossing,
  isRadarSettled,
  pinAngleDeg,
  radarLayout,
  sweepAngleDeg,
  type RadarLayout,
} from '../../utils/radarSweep';

type CoordMap = Record<number, google.maps.LatLngLiteral | null | undefined>;

type PinTrack = {
  id: number;
  angle: number;
  last: number;
  timer: ReturnType<typeof setTimeout> | null;
};

/**
 * Radar rings + beam over the live Google Map. Sweep timing, diameter-to-
 * edges, and ring sizing match lafas-radar-sharper-portrait.html. Pins ping
 * when the beam crosses their bearing from the radar center, at any distance.
 */
export default function RadarOverlay({
  eventCoordinates,
  onHitIdsChange,
  onLayoutChange,
  containerRef,
}: {
  eventCoordinates: CoordMap;
  onHitIdsChange: (ids: Set<number>) => void;
  onLayoutChange: (layout: RadarLayout) => void;
  containerRef: React.RefObject<HTMLDivElement | null>;
}) {
  const map = useMap();
  const beamRef = useRef<HTMLDivElement>(null);
  const overlayRootRef = useRef<HTMLDivElement>(null);
  const [settled, setSettled] = useState(false);
  const [layout, setLayout] = useState<RadarLayout | null>(null);

  const pinsRef = useRef<Map<number, PinTrack>>(new Map());
  const hitIdsRef = useRef<Set<number>>(new Set());
  const elapsedRef = useRef(0);
  const prevTsRef = useRef<number | null>(null);
  const projectionOverlayRef = useRef<google.maps.OverlayView | null>(null);
  const coordsRef = useRef(eventCoordinates);
  const layoutRef = useRef<RadarLayout | null>(null);
  const onHitIdsChangeRef = useRef(onHitIdsChange);
  const onLayoutChangeRef = useRef(onLayoutChange);
  coordsRef.current = eventCoordinates;
  onHitIdsChangeRef.current = onHitIdsChange;
  onLayoutChangeRef.current = onLayoutChange;

  const publishHits = (next: Set<number>) => {
    hitIdsRef.current = next;
    onHitIdsChangeRef.current(new Set(next));
  };

  const triggerHit = (id: number) => {
    const cleared = new Set(hitIdsRef.current);
    cleared.delete(id);
    publishHits(cleared);
    requestAnimationFrame(() => {
      const withHit = new Set(hitIdsRef.current);
      withHit.add(id);
      publishHits(withHit);
    });

    const track = pinsRef.current.get(id);
    if (track?.timer) clearTimeout(track.timer);
    const timer = setTimeout(() => {
      const after = new Set(hitIdsRef.current);
      after.delete(id);
      publishHits(after);
      const t = pinsRef.current.get(id);
      if (t) t.timer = null;
    }, RADAR_HIT_MS);
    if (track) track.timer = timer;
  };

  useEffect(() => {
    if (!map || typeof google === 'undefined') return;

    class PixelOverlay extends google.maps.OverlayView {
      onAdd() {}
      draw() {}
      onRemove() {}
    }

    const overlay = new PixelOverlay();
    overlay.setMap(map);
    projectionOverlayRef.current = overlay;

    return () => {
      overlay.setMap(null);
      projectionOverlayRef.current = null;
    };
  }, [map]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const apply = () => {
      const next = radarLayout(el.clientWidth, el.clientHeight);
      layoutRef.current = next;
      setLayout(next);
      onLayoutChangeRef.current(next);
      if (overlayRootRef.current) {
        overlayRootRef.current.style.setProperty(
          '--diameter',
          `${next.diameterPx}px`
        );
      }
    };

    apply();
    const ro = new ResizeObserver(apply);
    ro.observe(el);
    return () => ro.disconnect();
  }, [containerRef]);

  const refreshAngles = () => {
    const overlay = projectionOverlayRef.current;
    const proj = overlay?.getProjection?.();
    const currentLayout = layoutRef.current;
    if (!proj || !currentLayout) return;

    const { cx, cy } = currentLayout;
    const nextPins = pinsRef.current;

    for (const [idStr, coords] of Object.entries(coordsRef.current)) {
      if (!coords) continue;
      const id = Number(idStr);
      const pixel = proj.fromLatLngToContainerPixel(
        new google.maps.LatLng(coords.lat, coords.lng)
      );
      if (!pixel) continue;
      const angle = pinAngleDeg(pixel.x, pixel.y, cx, cy);
      const existing = nextPins.get(id);
      if (existing) {
        existing.angle = angle;
      } else {
        nextPins.set(id, { id, angle, last: -1, timer: null });
      }
    }

    for (const id of Array.from(nextPins.keys())) {
      if (!coordsRef.current[id]) {
        const gone = nextPins.get(id);
        if (gone?.timer) clearTimeout(gone.timer);
        nextPins.delete(id);
      }
    }
  };

  useEffect(() => {
    if (!map) return;
    refreshAngles();
    const idleListener = map.addListener('idle', refreshAngles);
    const boundsListener = map.addListener('bounds_changed', refreshAngles);
    return () => {
      google.maps.event.removeListener(idleListener);
      google.maps.event.removeListener(boundsListener);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [map, layout, eventCoordinates]);

  useEffect(() => {
    let raf = 0;
    const reduced =
      typeof window !== 'undefined' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    const tick = (t: number) => {
      const active = !reduced;
      const old = sweepAngleDeg(elapsedRef.current);
      if (active && prevTsRef.current !== null) {
        elapsedRef.current += Math.min(t - prevTsRef.current, 100);
      }
      prevTsRef.current = t;
      const angle = sweepAngleDeg(elapsedRef.current);

      if (beamRef.current) {
        beamRef.current.style.transform = `rotate(${angle % 360}deg)`;
      }

      const nowSettled = isRadarSettled(elapsedRef.current);
      setSettled((prev) => (prev === nowSettled ? prev : nowSettled));

      if (active) {
        Array.from(pinsRef.current.values()).forEach((pin) => {
          const turn = detectSweepCrossing(old, angle, pin.angle, pin.last);
          if (turn !== null) {
            pin.last = turn;
            triggerHit(pin.id);
          }
        });
      }

      raf = requestAnimationFrame(tick);
    };

    raf = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(raf);
      Array.from(pinsRef.current.values()).forEach((pin) => {
        if (pin.timer) clearTimeout(pin.timer);
      });
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    el.classList.toggle('settled', settled);
  }, [settled, containerRef]);

  if (!layout) return null;

  return (
    <div
      ref={overlayRootRef}
      className="radar"
      aria-hidden="true"
      style={{ ['--diameter' as string]: `${layout.diameterPx}px` }}
    >
      {layout.ringSizesPx.map((size, i) => (
        <div
          key={`ring_${i}`}
          className="ring"
          style={{ ['--ring-size' as string]: `${size}px` }}
        />
      ))}
      <div className="beam" ref={beamRef} />
      <div className="center" />
    </div>
  );
}
