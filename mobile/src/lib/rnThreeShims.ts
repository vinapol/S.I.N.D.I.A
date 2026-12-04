/**
 * Shims DOM manquants sous Hermes / React Native pour three.js.
 * Doit être importé avant tout usage de three / expo-gl.
 */

type ProgressEventInitLike = {
  lengthComputable?: boolean;
  loaded?: number;
  total?: number;
};

class RnProgressEvent {
  type: string;
  lengthComputable: boolean;
  loaded: number;
  total: number;
  bubbles = false;
  cancelable = false;

  constructor(type: string, init: ProgressEventInitLike = {}) {
    this.type = type;
    this.lengthComputable = Boolean(init.lengthComputable);
    this.loaded = Number(init.loaded) || 0;
    this.total = Number(init.total) || 0;
  }
}

function needsProgressEvent(g: Record<string, unknown>): boolean {
  try {
    return typeof g.ProgressEvent === 'undefined';
  } catch {
    // Hermes : accès à certaines props DOM absentes → ReferenceError
    return true;
  }
}

export function ensureRnThreeShims(): void {
  const g = globalThis as unknown as Record<string, unknown>;
  if (!needsProgressEvent(g)) return;

  try {
    Object.defineProperty(g, 'ProgressEvent', {
      configurable: true,
      writable: true,
      enumerable: false,
      value: RnProgressEvent,
    });
  } catch {
    try {
      g.ProgressEvent = RnProgressEvent;
    } catch {
      /* ignore */
    }
  }
}

ensureRnThreeShims();
