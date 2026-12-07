// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { toastOverlayPositionClass } from './toastOverlayLayout.ts';

const here = dirname(fileURLToPath(import.meta.url));

test('toast placement is fixed at the top and horizontally centered', () => {
  const cls = toastOverlayPositionClass();
  assert.match(cls, /\bfixed\b/);
  assert.match(cls, /\btop-4\b/);
  assert.match(cls, /\bmd:top-6\b/);
  assert.match(cls, /\bleft-1\/2\b/);
  assert.match(cls, /-translate-x-1\/2/);
  assert.doesNotMatch(cls, /bottom-\[50vh\]/);
  assert.doesNotMatch(cls, /\bbottom-10\b/);
  assert.doesNotMatch(cls, /\btop-1\/2\b/);
  assert.doesNotMatch(cls, /-translate-y-1\/2/);
});

test('InfoOverlay and DeletionConfirmationOverlay use shared top placement', () => {
  const infoSrc = readFileSync(
    join(here, '../components/Admin/InfoOverlay.tsx'),
    'utf8'
  );
  const deletionSrc = readFileSync(
    join(here, '../components/Admin/DeletionConfirmationOverlay.tsx'),
    'utf8'
  );

  assert.match(infoSrc, /toastOverlayPositionClass/);
  assert.match(deletionSrc, /toastOverlayPositionClass/);
  assert.doesNotMatch(infoSrc, /bottom-\[50vh\]/);
  assert.doesNotMatch(deletionSrc, /\bbottom-10\b/);
  // Confirm dialogs stay centered; do not route them through this helper.
  const actionSrc = readFileSync(
    join(here, '../components/overlay/ActionDialog.tsx'),
    'utf8'
  );
  assert.doesNotMatch(actionSrc, /toastOverlayPositionClass/);
  assert.match(actionSrc, /items-center/);
});
