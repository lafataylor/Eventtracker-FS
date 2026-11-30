// Expanded flyer overlay. 2026-11-29: owner dropped the orange expand
// icon — tap the flyer to open — and asked the expanded view to go
// edge-to-edge (no left/right margin). The old panel was lg:w-[70vw]
// with px-6, which left gutters on both phone and desktop.

export function imageDialogPanelClass(): string {
  return (
    'absolute inset-0 w-full h-full flex flex-col ' +
    'pt-4 pb-4 gap-3 bg-slate-black'
  );
}

export function imageDialogCloseRowClass(): string {
  // Close control keeps a little inset so the X is tappable; the flyer
  // itself still bleeds edge-to-edge below.
  return 'flex justify-end px-4 shrink-0';
}

export function imageDialogImageWrapClass(): string {
  return 'flex-1 min-h-0 flex items-center justify-center relative';
}

export function imageDialogImageClass(): string {
  return 'w-full h-full object-contain';
}
