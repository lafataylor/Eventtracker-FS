// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { ABOUT_FAQ_DESKTOP_MIN_PX, aboutFaqStartsOpen } from './aboutFaq.ts';

const here = dirname(fileURLToPath(import.meta.url));
const aboutEnSrc = readFileSync(join(here, '../pages/about/index.tsx'), 'utf8');
const aboutEsSrc = readFileSync(join(here, '../pages/about/es/index.tsx'), 'utf8');

test('About FAQs start closed on phones and stay open on desktop', () => {
  assert.equal(ABOUT_FAQ_DESKTOP_MIN_PX, 768);
  assert.equal(aboutFaqStartsOpen(375), false);
  assert.equal(aboutFaqStartsOpen(767), false);
  assert.equal(aboutFaqStartsOpen(768), true);
  assert.equal(aboutFaqStartsOpen(1280), true);
});

test('About pages keep the city wording and close FAQs on phones', () => {
  for (const src of [aboutEnSrc, aboutEsSrc]) {
    assert.match(
      src,
      /Mexico City \(and a couple other of my favorite cities\)/
    );
    assert.match(src, /aboutFaqStartsOpen\(window\.innerWidth\)/);
    // FAQItem used to open every answer on phones too (useState(true) only).
    const faqItem = src.match(
      /const FAQItem: React\.FC<FAQItemProps> = \(\{ question, answer \}\) => \{[\s\S]*?\n\};/
    );
    assert.ok(faqItem, 'FAQItem component missing');
    assert.match(faqItem[0], /aboutFaqStartsOpen\(window\.innerWidth\)/);
    assert.match(faqItem[0], /setIsExpanded\(aboutFaqStartsOpen\(window\.innerWidth\)\)/);
  }
});
