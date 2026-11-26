/** Badge type dock / onglet : pastille rouge sur l’icône (Badging API + favicon). */

const BASE_FAVICON = "/favicon.svg";
const TITLE_BASE = "S.I.N.D.I.A";

let linkEl: HTMLLinkElement | null = null;
let baseImg: HTMLImageElement | null = null;
let baseReady: Promise<void> | null = null;

function ensureLink(): HTMLLinkElement {
  if (linkEl && linkEl.isConnected) return linkEl;
  let el = document.querySelector<HTMLLinkElement>("link[rel*='icon']");
  if (!el) {
    el = document.createElement("link");
    el.rel = "icon";
    document.head.appendChild(el);
  }
  linkEl = el;
  return el;
}

function loadBase(): Promise<HTMLImageElement> {
  if (baseImg && baseImg.complete) return Promise.resolve(baseImg);
  if (baseReady) {
    return baseReady.then(() => baseImg as HTMLImageElement);
  }
  baseReady = new Promise((resolve, reject) => {
    const img = new Image();
    img.decoding = "async";
    img.onload = () => {
      baseImg = img;
      resolve();
    };
    img.onerror = () => reject(new Error("favicon load"));
    img.src = BASE_FAVICON;
  });
  return baseReady.then(() => baseImg as HTMLImageElement);
}

/** Dessine le mark + pastille rouge (style dock Slack / Steam). */
async function drawFavicon(unread: number): Promise<string> {
  const size = 64;
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext("2d");
  if (!ctx) return BASE_FAVICON;

  try {
    const img = await loadBase();
    ctx.drawImage(img, 0, 0, size, size);
  } catch {
    // fallback : carré sombre + cercle néon
    ctx.fillStyle = "#0c0d10";
    ctx.beginPath();
    // rounded rect
    const r = 14;
    ctx.moveTo(r, 0);
    ctx.arcTo(size, 0, size, size, r);
    ctx.arcTo(size, size, 0, size, r);
    ctx.arcTo(0, size, 0, 0, r);
    ctx.arcTo(0, 0, size, 0, r);
    ctx.closePath();
    ctx.fill();
    ctx.strokeStyle = "#ff01e2";
    ctx.lineWidth = 4;
    ctx.beginPath();
    ctx.arc(32, 32, 18, 0, Math.PI * 2);
    ctx.stroke();
    ctx.fillStyle = "#ff01e2";
    ctx.beginPath();
    ctx.arc(32, 32, 7, 0, Math.PI * 2);
    ctx.fill();
  }

  if (unread > 0) {
    // pastille rouge bas-droite (comme l’image dock)
    const cx = 50;
    const cy = 50;
    const pr = 11;
    ctx.beginPath();
    ctx.arc(cx, cy, pr + 2, 0, Math.PI * 2);
    ctx.fillStyle = "#0c0d10";
    ctx.fill();
    ctx.beginPath();
    ctx.arc(cx, cy, pr, 0, Math.PI * 2);
    ctx.fillStyle = "#e11d48";
    ctx.fill();
  }

  return canvas.toDataURL("image/png");
}

async function setFaviconBadge(unread: number) {
  const href = unread > 0 ? await drawFavicon(unread) : BASE_FAVICON;
  const el = ensureLink();
  el.type = unread > 0 ? "image/png" : "image/svg+xml";
  el.href = href;
}

function setTitleBadge(unread: number) {
  document.title = unread > 0 ? `(${unread > 9 ? "9+" : unread}) ${TITLE_BASE}` : TITLE_BASE;
}

async function setOsAppBadge(unread: number) {
  const nav = navigator as Navigator & {
    setAppBadge?: (n?: number) => Promise<void>;
    clearAppBadge?: () => Promise<void>;
  };
  try {
    if (unread > 0 && typeof nav.setAppBadge === "function") {
      await nav.setAppBadge(unread);
    } else if (unread <= 0 && typeof nav.clearAppBadge === "function") {
      await nav.clearAppBadge();
    }
  } catch {
    /* non supporté / refusé */
  }
}

/** Met à jour pastille onglet + badge app (PWA/dock si dispo). */
export async function syncAppUnreadBadge(unread: number) {
  const n = Math.max(0, Math.floor(unread));
  setTitleBadge(n);
  await Promise.all([setFaviconBadge(n), setOsAppBadge(n)]);
}
