import { useCallback, useEffect, useState } from "react";
import {
  closeMailThread,
  listMailRelances,
  listMailThreads,
  snoozeMailThread,
  syncMailReplies,
  type MailThread,
} from "../../api/mailFollow";
import "./MailFollowPanel.css";

function shortDate(iso?: string): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(0, 10);
  return d.toLocaleDateString("fr-FR", {
    day: "numeric",
    month: "short",
  });
}

export function MailFollowPanel({ refreshKey = 0 }: { refreshKey?: number }) {
  const [threads, setThreads] = useState<MailThread[]>([]);
  const [due, setDue] = useState<MailThread[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async (opts?: { sync?: boolean }) => {
    try {
      // Liste d'abord — ne pas bloquer l'UI sur un sync Gmail lent/planté
      const [t, r] = await Promise.all([listMailThreads(), listMailRelances()]);
      setThreads(t.data || []);
      setDue(r.data || []);
      setError("");
      if (opts?.sync !== false) {
        void syncMailReplies()
          .then(async () => {
            const [t2, r2] = await Promise.all([
              listMailThreads(),
              listMailRelances(),
            ]);
            setThreads(t2.data || []);
            setDue(r2.data || []);
          })
          .catch(() => null);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "échec");
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh, refreshKey]);

  async function onSnooze(id: string) {
    setBusy(true);
    try {
      await snoozeMailThread(id, 2);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "échec");
    } finally {
      setBusy(false);
    }
  }

  async function onClose(id: string) {
    setBusy(true);
    try {
      await closeMailThread(id);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "échec");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mail-follow">
      {error ? <p className="mail-follow-err">{error}</p> : null}
      <p className="mail-follow-sub">
        Fils envoyés + relances selon l&apos;horloge propre (
        {due.length ? `${due.length} due(s)` : "rien d’échu"}).
      </p>
      {due.length > 0 ? (
        <ul className="mail-follow-list mail-follow-due">
          {due.map((t) => (
            <li key={`due-${t.id}`}>
              <span className="mail-follow-main">
                <strong>{t.subject}</strong>
                <em>{t.to_addr || t.to}</em>
              </span>
              <span className="mail-follow-meta">due {shortDate(t.due_relance_at)}</span>
              <span className="mail-follow-actions">
                <button type="button" disabled={busy} onClick={() => void onSnooze(t.id)}>
                  +2 j
                </button>
                <button type="button" disabled={busy} onClick={() => void onClose(t.id)}>
                  ok
                </button>
              </span>
            </li>
          ))}
        </ul>
      ) : null}
      {threads.length === 0 ? (
        <p className="mail-follow-empty">Aucun fil suivi — envoie un brouillon pour en ouvrir.</p>
      ) : (
        <ul className="mail-follow-list">
          {threads.map((t) => (
            <li key={t.id}>
              <span className="mail-follow-main">
                <strong>{t.subject}</strong>
                <em>{t.to_addr || t.to}</em>
              </span>
              <span className="mail-follow-meta">
                envoyé {shortDate(t.sent_at)} · relance {shortDate(t.due_relance_at)} ·{" "}
                {t.statut}
              </span>
              <span className="mail-follow-actions">
                <button type="button" disabled={busy} onClick={() => void onSnooze(t.id)}>
                  +2 j
                </button>
                <button type="button" disabled={busy} onClick={() => void onClose(t.id)}>
                  fermer
                </button>
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
