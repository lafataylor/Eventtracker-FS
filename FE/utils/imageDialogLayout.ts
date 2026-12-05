// Expanded flyer overlay. 2026-11-29: #68 made the panel full-bleed but
// left a slate-black frame with the X in chrome above the photo. Owner
// then asked for raw photo only — no gray bars above/below — tap empty
// space to dismiss, and the X on the image top-right.

export function imageDialogBackdropClass(): string {
  // Dim + blur the page behind; this is the dismiss target for taps
  // outside the photo. No opaque slate panel.
  // z-[70]: above public EventDetails (z-[60]) and city sticky header (z-50).
  return (
    'fixed top-0 left-0 z-[70] flex justify-center items-center ' +
    'w-[100vw] h-[100vh] bg-black/60 backdrop-blur-sm'
  );
}

export function imageDialogFrameClass(): string {
  // Shrink-wrap the img so letterbox space is backdrop (tappable), and
  // absolute X anchors to the photo corner rather than a full-height box.
  return 'relative max-w-full max-h-full w-fit h-fit';
}

export function imageDialogImageClass(): string {
  return 'block max-w-full max-h-[100vh] w-auto h-auto';
}

export function imageDialogCloseClass(): string {
  // On-image control: small dark disc so the X stays readable on light
  // flyers without reintroducing gray chrome bars.
  return (
    'absolute top-2 right-2 z-10 flex items-center justify-center ' +
    'w-8 h-8 lg:w-10 lg:h-10 rounded-full bg-black/50 text-mist-white ' +
    'hover:cursor-pointer'
  );
}
