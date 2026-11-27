import { useCallback, useEffect, useRef, useState } from "react";
import {
  ackAllAlerts,
  ackAlert,
  listChannelAlerts,
  type ChannelAlert,
} from "../api/perception";
import { isVoiceOn, playAttentionChime, speakAlert } from "../api/voice";
import { syncAppUnreadBadge } from "../utils/appBadge";
import {
  ensureDesktopNotifyPermission,
  getDesktopNotifyPermission,
  showDesktopAlertsBatch,
} from "../utils/desktopNotify";

const POLL_MS = 8000;
const SEEN_KEY = "sindia_channel_alert_seen";

export type AlertTone = "mail" | "slack" | "other";

export function channelTone(channel: string | undefined): AlertTone {
  const c = (channel || "").toLowerCase();
  if (c === "mail" || c === "gmail") return "mail";
  if (c === "slack" || c === "codeur") return "slack";
  return "other";
}

function loadSeen(): Set<string> {
  try {
    const raw = localStorage.getItem(SEEN_KEY);
    const arr = raw ? (JSON.parse(raw) as string[]) : [];
    return new Set(Array.isArray(arr) ? arr : []);
  } catch {
    return new Set();
  }
}

function saveSeen(ids: Set<string>) {
  try {
    localStorage.setItem(SEEN_KEY, JSON.stringify([...ids].slice(-200)));
  } catch {
    /* ignore */
  }
}

/** Polling + chime/voix + état des alertes externes (mail / Slack). */
export function useChannelAlerts() {
  const [alerts, setAlerts] = useState<ChannelAlert[]>([]);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notifyPermission, setNotifyPermission] = useState(
    getDesktopNotifyPermission,
  );
  const seen = useRef<Set<string>>(loadSeen());
  const speaking = useRef(false);

  const refresh = useCallback(async () => {
    try {
      const data = await listChannelAlerts({ limit: 20 });
      const list = data.alerts || [];
      setAlerts(list);

      const fresh = list.filter((a) => a.id && !seen.current.has(a.id));
      if (fresh.length === 0 || speaking.current) return;

      for (const a of fresh) seen.current.add(a.id);
      saveSeen(seen.current);

      // Notif OS si onglet en arrière-plan (permission déjà accordée)
      showDesktopAlertsBatch(
        fresh.map((a) => ({
          id: a.id,
          title: a.title || "S.I.N.D.I.A.",
          body: a.body,
          channel: a.channel,
        })),
      );

      speaking.current = true;
      try {
        if (isVoiceOn()) {
          const mails = fresh.filter((a) => channelTone(a.channel) === "mail")
            .length;
          const slacks = fresh.filter((a) => channelTone(a.channel) === "slack")
            .length;
          const parts: string[] = [];
          if (mails === 1) parts.push("Un mail en attente");
          else if (mails > 1) parts.push(`${mails} mails en attente`);
          if (slacks === 1) parts.push("Nouveau message Slack");
          else if (slacks > 1) parts.push(`${slacks} nouveaux messages Slack`);
          const other = fresh.length - mails - slacks;
          if (other === 1) parts.push("Nouvelle alerte externe");
          else if (other > 1) parts.push(`${other} alertes externes`);
          await speakAlert(
            parts.length ? `${parts.join(". ")}.` : "Nouvelle alerte externe.",
          );
        } else {
          await playAttentionChime();
        }
      } finally {
        speaking.current = false;
      }
    } catch {
      /* API down : silencieux */
    }
  }, []);

  useEffect(() => {
    void refresh();
    const t = setInterval(() => void refresh(), POLL_MS);
    return () => clearInterval(t);
  }, [refresh]);

  // Clic sur notif OS → focus + ouvrir le panneau
  useEffect(() => {
    function onOpen() {
      setOpen(true);
    }
    window.addEventListener("sindia-open-alerts", onOpen);
    return () => window.removeEventListener("sindia-open-alerts", onOpen);
  }, []);

  useEffect(() => {
    const tone = alerts.length ? channelTone(alerts[0]?.channel) : null;
    window.dispatchEvent(
      new CustomEvent("sindia-channel-alert", {
        detail: { tone, count: alerts.length },
      }),
    );
    // Pastille rouge sur l’icône onglet / dock (style Slack)
    void syncAppUnreadBadge(alerts.length);
  }, [alerts]);

  useEffect(() => {
    return () => {
      void syncAppUnreadBadge(0);
    };
  }, []);

  const tone: AlertTone | null = alerts.length
    ? channelTone(alerts[0]?.channel)
    : null;

  async function handleAckAll() {
    setBusy(true);
    try {
      await ackAllAlerts();
      setAlerts([]);
      setOpen(false);
    } finally {
      setBusy(false);
    }
  }

  async function handleAckOne(id: string) {
    setBusy(true);
    try {
      await ackAlert(id);
      setAlerts((prev) => prev.filter((a) => a.id !== id));
    } finally {
      setBusy(false);
    }
  }

  async function enableDesktopNotify() {
    const p = await ensureDesktopNotifyPermission();
    setNotifyPermission(p);
    return p;
  }

  // Demande permission au 1er ouverture du panneau (geste utilisateur)
  useEffect(() => {
    if (!open) return;
    if (getDesktopNotifyPermission() !== "default") return;
    void (async () => {
      const p = await ensureDesktopNotifyPermission();
      setNotifyPermission(p);
    })();
  }, [open]);

  return {
    alerts,
    open,
    setOpen,
    busy,
    tone,
    unacked: alerts.length,
    notifyPermission,
    handleAckAll,
    handleAckOne,
    enableDesktopNotify,
  };
}
