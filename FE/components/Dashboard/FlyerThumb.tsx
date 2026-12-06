import React, { useEffect, useRef, useState } from 'react';
import {
  FLYER_THUMB_SKELETON_CLASS,
  flyerImgLoadingAttrs,
} from '../../utils/flyerThumb';

type FlyerThumbProps = {
  src?: string | null;
  alt?: string;
  className?: string;
  /** Above-the-fold: eager + high fetchPriority. */
  priority?: boolean;
};

/**
 * Event flyer <img> with a skeleton until load, and a hard reset when `src`
 * changes so the browser cannot keep painting the previous city’s decode.
 *
 * Cached images can finish before React attaches onLoad; without a complete
 * check the thumb stays opacity-0 (empty pin / gray skeleton). 2026-12-06.
 */
const FlyerThumb: React.FC<FlyerThumbProps> = ({
  src,
  alt = '',
  className = '',
  priority = false,
}) => {
  const url = (src || '').trim();
  const [loaded, setLoaded] = useState(false);
  const imgRef = useRef<HTMLImageElement | null>(null);
  const attrs = flyerImgLoadingAttrs(!!priority);

  useEffect(() => {
    setLoaded(false);
  }, [url]);

  useEffect(() => {
    const img = imgRef.current;
    if (!url || !img) return;
    if (img.complete && img.naturalWidth > 0) {
      setLoaded(true);
    }
  }, [url]);

  return (
    <>
      {(!url || !loaded) && (
        <div className={FLYER_THUMB_SKELETON_CLASS} aria-hidden="true" />
      )}
      {url ? (
        <img
          key={url}
          ref={imgRef}
          src={url}
          alt={alt}
          className={
            className + (loaded ? '' : ' opacity-0')
          }
          loading={attrs.loading}
          decoding={attrs.decoding}
          // React 18 / TS: fetchPriority maps to the HTML fetchpriority attr.
          fetchPriority={attrs.fetchPriority}
          onLoad={() => setLoaded(true)}
          onError={() => setLoaded(true)}
        />
      ) : null}
    </>
  );
};

export default FlyerThumb;
