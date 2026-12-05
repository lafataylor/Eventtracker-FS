import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import {
  MAP_FIT_PADDING_PX,
  MAP_SINGLE_PIN_ZOOM,
  coordsSetSignature,
  planMapFit,
  resolveMapFitCoords,
  shouldRefitMap,
} from './mapFit.ts';

const weho = { lat: 34.0900, lng: -118.3617 };
const santaMonica = { lat: 34.0195, lng: -118.4912 };
const downtown = { lat: 34.0407, lng: -118.2468 };
const riverside = { lat: 33.9533, lng: -117.3962 };

describe('coordsSetSignature', () => {
  it('is order-independent', () => {
    assert.equal(
      coordsSetSignature([weho, downtown]),
      coordsSetSignature([downtown, weho])
    );
  });

  it('changes when a new in-region pin is added', () => {
    const early = coordsSetSignature([weho]);
    const later = coordsSetSignature([weho, santaMonica, downtown]);
    assert.notEqual(early, later);
  });
});

describe('resolveMapFitCoords', () => {
  it('prefers in-region preferCoords over all pins', () => {
    const preferred = resolveMapFitCoords(
      [weho, downtown],
      [weho, downtown, riverside]
    );
    assert.deepEqual(preferred, [weho, downtown]);
  });

  it('falls back to all coords when preferCoords is empty', () => {
    const preferred = resolveMapFitCoords([], [weho, riverside]);
    assert.deepEqual(preferred, [weho, riverside]);
  });

  it('falls back when preferCoords is undefined', () => {
    const preferred = resolveMapFitCoords(undefined, [santaMonica]);
    assert.deepEqual(preferred, [santaMonica]);
  });
});

describe('shouldRefitMap', () => {
  it('refits when the in-region set grows after an early WeHo-only fit', () => {
    const earlySig = coordsSetSignature([weho]);
    assert.equal(
      shouldRefitMap(earlySig, [weho, santaMonica, downtown]),
      true
    );
  });

  it('does not refit when the set is unchanged', () => {
    const sig = coordsSetSignature([weho, downtown]);
    assert.equal(shouldRefitMap(sig, [downtown, weho]), false);
  });

  it('does not refit on an empty next set', () => {
    assert.equal(shouldRefitMap('', []), false);
  });

  it('refits from an empty last signature once pins exist', () => {
    assert.equal(shouldRefitMap('', [weho]), true);
  });
});

describe('planMapFit', () => {
  it('centers a single pin at a reasonable zoom', () => {
    assert.deepEqual(planMapFit([weho]), {
      mode: 'center',
      center: weho,
      zoom: MAP_SINGLE_PIN_ZOOM,
    });
  });

  it('uses fitBounds with padding for multiple pins', () => {
    assert.deepEqual(planMapFit([weho, downtown]), {
      mode: 'bounds',
      coords: [weho, downtown],
      padding: MAP_FIT_PADDING_PX,
    });
  });

  it('returns null when there are no coords', () => {
    assert.equal(planMapFit([]), null);
  });
});
