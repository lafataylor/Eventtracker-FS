// Shared placement for auto-dismiss toast overlays (InfoOverlay, deletion
// result banner). 2026-12-06: owner asked that logged-out / deleted /
// success / error toasts sit at the TOP of the screen, not mid-viewport
// (InfoOverlay used bottom-[50vh]) or bottom (DeletionConfirmationOverlay
// used bottom-10). New toasts should import this so they inherit top.

/** Fixed X/Y placement: top-centered. Width / chrome stay per-component. */
export function toastOverlayPositionClass(): string {
  return 'fixed top-4 md:top-6 left-1/2 -translate-x-1/2';
}
