// Tailwind `md` is 768px. About page layout already switches there.
export const ABOUT_FAQ_DESKTOP_MIN_PX = 768;

// 2026-12-11: phones start with answers closed so the question list is
// scannable. Desktop keeps today's open-by-default answers.
export function aboutFaqStartsOpen(width: number): boolean {
  return width >= ABOUT_FAQ_DESKTOP_MIN_PX;
}
