/** Écoute wake-word « SINDIA » — préférence persistée (pas push-to-talk). */

const LISTEN_KEY = "sindia_listen";

export function isListenOn(): boolean {
  try {
    const v = localStorage.getItem(LISTEN_KEY);
    // défaut ON : réveil vocal sans geste à chaque phrase
    if (v === null) return true;
    return v === "1";
  } catch {
    return true;
  }
}

export function setListenOn(on: boolean) {
  try {
    localStorage.setItem(LISTEN_KEY, on ? "1" : "0");
  } catch {
    /* ignore */
  }
  try {
    window.dispatchEvent(new CustomEvent("sindia-listen", { detail: on }));
  } catch {
    /* ignore */
  }
}
