import React, { useEffect, useState } from 'react';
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
 */
const FlyerThumb: React.FC<FlyerThumbProps> = ({
  src,
  alt = '',
  className = '',
  priority = false,
}) => {
  const url = (src || '').trim();
  const [loaded, setLoaded] = useState(false);
  const attrs = flyerImgLoadingAttrs(!!priority);

  useEffect(() => {
    setLoaded(false);
  }, [url]);

  return (
    <>
      {(!url || !loaded) && (
        <div className={FLYER_THUMB_SKELETON_CLASS} aria-hidden="true" />
      )}
      {url ? (
        <img
          key={url}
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
