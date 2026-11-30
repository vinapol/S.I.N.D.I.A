import { useCallback, useEffect, useState } from "react";
import {
  announceBriefing,
  ensureDailyPack,
  fetchDailyStatus,
  fetchDigestStatus,
  runDigest,
  type DailyStatus,
  type DigestRun,
} from "../../api/assist";

type Props = {
  refreshKey?: number;
};

function asLines(
  items:
    | Array<string | { id?: string; title?: string; goal?: string; status?: string }>
    | undefined,
): string[] {
  if (!items?.length) return [];
  return items.map((g) => {
    if (typeof g === "string") return g;
    const label = g.title || g.goal || g.id || "—";
    return g.status ? `${label} · ${g.status}` : label;
  });
}

function formatRun(run: DigestRun | null | undefined): string {
  if (!run) return "";
  const kind =
    run.kind === "evening" ? "soir" : run.kind === "morning" ? "matin" : run.kind || "";
  const when = run.at
    ? new Date(run.at).toLocaleString("fr-FR", {
        dateStyle: "short",
        timeStyle: "short",
      })
    : run.day || "";
  const bits = [kind && `Dernière run · ${kind}`, when].filter(Boolean);
  if (run.ok === false) bits.push("échec");
  return bits.join(" — ");
}

function pickReply(res: DailyStatus): string {
  if (res.reply) return res.reply;
  if (res.text) return res.text;
  if (res.data?.text) return res.data.text;
  if (typeof res.briefing === "string") return res.briefing;
  if (res.briefing && typeof res.briefing === "object") {
    return res.briefing.reply || res.briefing.text || "";
  }
  if (res.last?.text) return res.last.text;
  const bits: string[] = [];
  if (res.day) bits.push(`Jour ${res.day}`);
  if (typeof res.open === "number") bits.push(`${res.open} plan(s) ouverts`);
  if (res.self_improve) bits.push(`Self-improve : ${res.self_improve}`);
  if (res.ensured === false) bits.push("Pack pas encore seedé aujourd’hui.");
  return bits.join("\n");
}

export function DailyDigestPanel({ refreshKey = 0 }: Props) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reply, setReply] = useState("");
  const [goals, setGoals] = useState<string[]>([]);
  const [plans, setPlans] = useState<string[]>([]);
  const [lastRun, setLastRun] = useState<DigestRun | null>(null);

  const apply = useCallback((res: DailyStatus) => {
    setReply(pickReply(res));
    setGoals(asLines(res.goals || res.data?.goals || res.open_goals));
    setPlans(asLines(res.plans || res.data?.plans));
    if (res.last) setLastRun(res.last);
    else if (res.last_evening || res.last_morning) {
      const a = res.last_evening?.at || "";
      const b = res.last_morning?.at || "";
      setLastRun(a >= b ? res.last_evening || null : res.last_morning || null);
    }
    if (res.error) setError(res.error);
  }, []);

  const load = useCallback(async () => {
    setBusy(true);
    setError(null);
    try {
      const [daily, dig] = await Promise.all([
        fetchDailyStatus(),
        fetchDigestStatus().catch(() => null),
      ]);
      apply(daily);
      if (dig) {
        setLastRun(dig.last || dig.last_evening || dig.last_morning || null);
        if (dig.last?.text && !daily.reply) {
          setReply((prev) => prev || dig.last?.text || "");
        }
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Erreur digest");
    } finally {
      setBusy(false);
    }
  }, [apply]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  async function onEnsure() {
    setBusy(true);
    setError(null);
    try {
      apply(await ensureDailyPack());
    } catch (e) {
      setError(e instanceof Error ? e.message : "Échec pack jour");
    } finally {
      setBusy(false);
    }
  }

  async function onBriefing() {
    setBusy(true);
    setError(null);
    try {
      const res = await announceBriefing();
      if (res.reply) setReply(res.reply);
      if (res.error) setError(res.error);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Échec briefing");
    } finally {
      setBusy(false);
    }
  }

  async function onDigest(kind: "morning" | "evening") {
    setBusy(true);
    setError(null);
    try {
      apply(await runDigest(kind));
    } catch (e) {
      setError(
        e instanceof Error
          ? e.message
          : kind === "morning"
            ? "Échec digest matin"
            : "Échec digest soir",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="daily-digest">
      <header className="daily-digest-head">
        <div>
          <strong>Digest du jour</strong>
          <p>Pack quotidien, objectifs et briefing S.I.N.D.I.A.</p>
          {lastRun ? (
            <p className="daily-digest-last">{formatRun(lastRun)}</p>
          ) : null}
        </div>
        <div className="daily-digest-actions">
          <button
            type="button"
            className="bubble-code-btn"
            disabled={busy}
            onClick={() => void load()}
          >
            Actualiser
          </button>
          <button
            type="button"
            className="bubble-code-btn"
            disabled={busy}
            onClick={() => void onEnsure()}
          >
            Pack jour
          </button>
          <button
            type="button"
            className="bubble-code-btn"
            disabled={busy}
            onClick={() => void onBriefing()}
          >
            Briefing
          </button>
          <button
            type="button"
            className="bubble-code-btn bubble-code-btn-send"
            disabled={busy}
            onClick={() => void onDigest("morning")}
          >
            Matin
          </button>
          <button
            type="button"
            className="bubble-code-btn bubble-code-btn-send"
            disabled={busy}
            onClick={() => void onDigest("evening")}
          >
            Soir
          </button>
        </div>
      </header>
      {error ? <p className="daily-digest-error">{error}</p> : null}
      {reply ? (
        <pre className="daily-digest-reply">{reply}</pre>
      ) : busy ? (
        <p className="daily-digest-empty">Chargement…</p>
      ) : (
        <p className="daily-digest-empty">
          Aucun digest — lance « Matin », « Soir » ou « Pack jour ».
        </p>
      )}
      {goals.length > 0 ? (
        <section className="daily-digest-section">
          <h3>Objectifs</h3>
          <ul>
            {goals.map((g, i) => (
              <li key={`${i}-${g.slice(0, 24)}`}>{g}</li>
            ))}
          </ul>
        </section>
      ) : null}
      {plans.length > 0 ? (
        <section className="daily-digest-section">
          <h3>Plans</h3>
          <ul>
            {plans.map((p, i) => (
              <li key={`${i}-${p.slice(0, 24)}`}>{p}</li>
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  );
}
