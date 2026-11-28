import { useCallback, useEffect, useState } from "react";
import {
  applyMailTriage,
  learnMailTriage,
  listMailTriage,
  rejectMailTriage,
  runMailTriage,
  setMailTriageGuess,
  type MailTriageGuess,
  type MailTriageItem,
} from "../../api/mailTriage";
import "../MailFollowPanel/MailFollowPanel.css";
import { DEFAULT_USER_ID } from "../../lib/identity";

const GUESS_OPTS: MailTriageGuess[] = ["promo", "utile", "incertain"];

export function MailTriagePanel({ refreshKey = 0 }: { refreshKey?: number }) {
  const [items, setItems] = useState<MailTriageItem[]>([]);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const t = await listMailTriage(DEFAULT_USER_ID, 200);
      setItems(t.data || []);
      setError("");
      return true;
    } catch (e) {
      setError(e instanceof Error ? e.message : "échec");
      return false;
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    void (async () => {
      const ok = await refresh();
      // 502 transitoire (restart backend) → re-poll sans laisser l'erreur collée
      if (!ok && !cancelled) {
        timer = setTimeout(() => {
          if (!cancelled) void refresh();
        }, 2500);
      }
    })();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [refresh, refreshKey]);

  async function onScan() {
    if (busy) return;
    setBusy(true);
    setMsg("Scan de l’inbox…");
    setError("");
    try {
      const res = await runMailTriage(DEFAULT_USER_ID, true);
      const text =
        res.reply ||
        (res.ok
          ? `Triage proposé (${res.classified ?? "?"} mails — ${res.promo ?? 0} pub / ${res.utile ?? 0} utile / ${res.incertain ?? 0} incertain).`
          : res.error || res.hint || "échec");
      if (!res.ok) {
        setError(text);
        setMsg("");
      } else {
        setMsg(text);
      }
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "échec");
      setMsg("");
    } finally {
      setBusy(false);
    }
  }

  async function onLearn() {
    if (busy) return;
    setBusy(true);
    setMsg("");
    try {
      const res = await learnMailTriage();
      if (!res.ok) {
        setError(res.error || "échec apprentissage");
      } else {
        setMsg(res.reply || "Poids enregistrés.");
        setError("");
      }
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "échec");
    } finally {
      setBusy(false);
    }
  }

  async function onGuess(id: string, guess: MailTriageGuess) {
    setBusy(true);
    try {
      await setMailTriageGuess(id, guess);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "échec");
    } finally {
      setBusy(false);
    }
  }

  async function onApply() {
    setBusy(true);
    setMsg("");
    try {
      const res = await applyMailTriage();
      if (!res.ok) {
        setError(res.error || res.hint || "échec application");
      } else {
        setMsg(res.reply || "Tri appliqué.");
        setError("");
      }
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "échec");
    } finally {
      setBusy(false);
    }
  }

  async function onReject() {
    setBusy(true);
    setMsg("");
    try {
      const res = await rejectMailTriage();
      setMsg(res.reply || "Tri rejeté.");
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "échec");
    } finally {
      setBusy(false);
    }
  }

  const counts = {
    promo: items.filter((i) => i.guess === "promo").length,
    utile: items.filter((i) => i.guess === "utile").length,
    incertain: items.filter((i) => i.guess === "incertain").length,
  };

  return (
    <div className="mail-follow">
      {error ? <p className="mail-follow-err">{error}</p> : null}

      <div className="mail-follow-triage-head">
        <p className="mail-follow-sub">
          {items.length
            ? `${items.length} mails — ${counts.promo} pub / ${counts.utile} utile / ${counts.incertain} incertain`
            : "Corrige les guesses, puis « Apprendre » (poids) ou « Valider » (Gmail)."}
        </p>
        <button
          type="button"
          className="mail-scan-btn"
          disabled={busy}
          onClick={() => void onScan()}
        >
          {busy ? "Scan…" : "Scanner"}
        </button>
      </div>
      {msg ? <p className="mail-follow-msg">{msg}</p> : null}

      {items.length === 0 ? (
        <div className="mail-follow-empty-block">
          <p className="mail-follow-empty">
            Aucun triage en attente. Clique « Scanner » pour proposer un tri
            pub / utiles sur l’inbox.
          </p>
        </div>
      ) : (
        <ul className="mail-follow-list mail-follow-triage">
          {items.map((item) => (
            <li key={item.id}>
              <span className="mail-follow-main">
                <strong>{item.subject || "(sans objet)"}</strong>
                <em>{item.from_addr}</em>
              </span>
              <span className={`mail-follow-guess guess-${item.guess}`}>
                {item.guess}
              </span>
              <span className="mail-follow-meta">
                {(item.reasons || []).slice(0, 2).join(" · ") || "—"}
              </span>
              <span className="mail-follow-actions">
                {GUESS_OPTS.map((g) => (
                  <button
                    key={g}
                    type="button"
                    disabled={busy || item.guess === g}
                    className={item.guess === g ? "is-active" : undefined}
                    onClick={() => void onGuess(item.id, g)}
                  >
                    {g}
                  </button>
                ))}
              </span>
            </li>
          ))}
        </ul>
      )}

      {items.length > 0 ? (
        <div className="mail-follow-actions mail-triage-validate">
          <button
            type="button"
            className="mail-triage-ok"
            disabled={busy}
            onClick={() => void onLearn()}
            title="Enregistre les poids graphe sans modifier Gmail"
          >
            Apprendre (sans archiver)
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => void onApply()}
            title="Archive les pubs + label utiles dans Gmail"
          >
            Valider dans Gmail
          </button>
          <button type="button" disabled={busy} onClick={() => void onReject()}>
            Rejeter
          </button>
        </div>
      ) : null}
    </div>
  );
}
