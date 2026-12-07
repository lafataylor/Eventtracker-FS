import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { buildExternalMapsUrls } from './externalMapsUrls.ts';

const here = dirname(fileURLToPath(import.meta.url));

describe('buildExternalMapsUrls', () => {
  it('encodes a venue query for web, Apple, Google iOS, and Android geo', () => {
    const urls = buildExternalMapsUrls(
      '3210 Glendale Blvd, Los Angeles, CA, USA'
    );
    const encoded = encodeURIComponent(
      '3210 Glendale Blvd, Los Angeles, CA, USA'
    );
    assert.equal(
      urls.googleWeb,
      `https://www.google.com/maps/search/?api=1&query=${encoded}`
    );
    assert.equal(urls.appleMaps, `https://maps.apple.com/?q=${encoded}`);
    assert.equal(urls.googleIos, `comgooglemaps://?q=${encoded}`);
    assert.equal(urls.androidGeo, `geo:0,0?q=${encoded}`);
  });

  it('still builds URLs for coords-only queries', () => {
    const urls = buildExternalMapsUrls('34.1,-118.2');
    assert.match(urls.googleWeb, /query=34\.1%2C-118\.2$/);
  });

  it('empty location yields an empty query (callers must disable Open in Maps)', () => {
    const urls = buildExternalMapsUrls('');
    assert.equal(
      urls.googleWeb,
      'https://www.google.com/maps/search/?api=1&query='
    );
  });
});

describe('MapDialog Open in Maps stacking (LAF-199)', () => {
  it('BottomDrawer sits above MapDialog so the phone chooser is tappable', () => {
    // Regression: LAF-179 raised MapDialog to z-[70] while the drawer stayed
    // at z-40/z-50, so "Open in Maps" on iPhone/Android opened a chooser
    // trapped under the dialog.
    const mapSrc = readFileSync(
      join(here, '../components/Dashboard/MapDialog.tsx'),
      'utf8'
    );
    const drawerSrc = readFileSync(
      join(here, '../components/Dashboard/BottomDrawer.tsx'),
      'utf8'
    );
    assert.match(mapSrc, /z-\[70\]/);
    assert.match(mapSrc, /buildExternalMapsUrls/);
    assert.match(drawerSrc, /BOTTOM_DRAWER_BACKDROP_Z = 'z-\[80\]'/);
    assert.match(drawerSrc, /BOTTOM_DRAWER_PANEL_Z = 'z-\[90\]'/);
    assert.match(drawerSrc, /\$\{BOTTOM_DRAWER_BACKDROP_Z\}/);
    assert.match(drawerSrc, /\$\{BOTTOM_DRAWER_PANEL_Z\}/);
  });
});
