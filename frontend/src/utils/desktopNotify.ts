/** Notifications OS (onglet en arrière-plan / autre app). */

const PREF_KEY = "sindia_desktop_notify";

export type NotifyPermission = NotificationPermission | "unsupported";

export function desktopNotifySupported(): boolean {
  return typeof window !== "undefined" && "Notification" in window;
}

export function getDesktopNotifyPermission(): NotifyPermission {
  if (!desktopNotifySupported()) return "unsupported";
  return Notification.permission;
}

/** Préférence locale : l'utilisateur veut des notifs (après grant). */
export function isDesktopNotifyWanted(): boolean {
  try {
    const v = localStorage.getItem(PREF_KEY);
    if (v === "0") return false;
    if (v === "1") return true;
  } catch {
    /* ignore */
  }
  return true; // défaut : oui si permission accordée
}

export function setDesktopNotifyWanted(on: boolean) {
  try {
    localStorage.setItem(PREF_KEY, on ? "1" : "0");
  } catch {
    /* ignore */
  }
}

export async function ensureDesktopNotifyPermission(): Promise<NotifyPermission> {
  if (!desktopNotifySupported()) return "unsupported";
  if (Notification.permission === "granted") return "granted";
  if (Notification.permission === "denied") return "denied";
  try {
    const p = await Notification.requestPermission();
    if (p === "granted") setDesktopNotifyWanted(true);
    return p;
  } catch {
    return Notification.permission;
  }
}

export type DesktopAlertPayload = {
  id: string;
  title: string;
  body?: string;
  channel?: string;
};

const ORB_ICON = `${typeof window !== "undefined" ? window.location.origin : ""}/sindia-orb.png`;

/** Affiche une notif OS si autorisé. Retourne true si affichée. */
export function showDesktopAlert(alert: DesktopAlertPayload): boolean {
  if (!desktopNotifySupported()) return false;
  if (Notification.permission !== "granted") return false;
  if (!isDesktopNotifyWanted()) return false;

  // Hors focus fenêtre → toast navigateur (le backend gère aussi GTK always-on-top)
  if (document.hasFocus() && !document.hidden) return false;

  const tone = (alert.channel || "").toLowerCase();
  const tag = `sindia-alert-${alert.id}`;
  try {
    const n = new Notification(alert.title || "S.I.N.D.I.A.", {
      body: (alert.body || "").slice(0, 180) || "Nouvelle alerte",
      tag,
      renotify: true,
      silent: false,
      requireInteraction: true,
      icon: ORB_ICON,
      badge: ORB_ICON,
      data: { id: alert.id, channel: tone },
    });
    n.onclick = () => {
      try {
        window.focus();
        window.dispatchEvent(
          new CustomEvent("sindia-open-alerts", { detail: { id: alert.id } }),
        );
      } finally {
        n.close();
      }
    };
    return true;
  } catch {
    return false;
  }
}

export function showDesktopAlertsBatch(
  alerts: DesktopAlertPayload[],
): number {
  if (!alerts.length) return 0;
  // Une notif résumé si plusieurs, sinon détail
  if (alerts.length === 1) {
    return showDesktopAlert(alerts[0]) ? 1 : 0;
  }
  if (!desktopNotifySupported()) return 0;
  if (Notification.permission !== "granted") return 0;
  if (!isDesktopNotifyWanted()) return 0;
  if (document.hasFocus() && !document.hidden) return 0;

  const mails = alerts.filter((a) =>
    ["mail", "gmail"].includes((a.channel || "").toLowerCase()),
  ).length;
  const slacks = alerts.filter(
    (a) => (a.channel || "").toLowerCase() === "slack",
  ).length;
  const parts: string[] = [];
  if (mails) parts.push(`${mails} mail${mails > 1 ? "s" : ""}`);
  if (slacks) parts.push(`${slacks} Slack`);
  const other = alerts.length - mails - slacks;
  if (other > 0) parts.push(`${other} autre${other > 1 ? "s" : ""}`);

  try {
    const n = new Notification("S.I.N.D.I.A. — alertes", {
      body: parts.join(" · ") || `${alerts.length} nouvelles alertes`,
      tag: "sindia-alert-batch",
      renotify: true,
      requireInteraction: true,
      icon: ORB_ICON,
      badge: ORB_ICON,
    });
    n.onclick = () => {
      window.focus();
      window.dispatchEvent(new CustomEvent("sindia-open-alerts", { detail: {} }));
      n.close();
    };
    return 1;
  } catch {
    return 0;
  }
}
