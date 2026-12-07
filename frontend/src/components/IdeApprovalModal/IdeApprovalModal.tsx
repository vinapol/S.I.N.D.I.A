import { useCallback, useEffect, useState } from "react";
import {
  decideIdeApproval,
  listIdeApprovals,
  type IdeApproval,
  type IdeApprovalBadge,
} from "../../api/ide";
import "./IdeApprovalModal.css";

type Props = { userId: string };

const BADGE_LABEL: Record<string, string> = {
  github_workflows: ".github",
  "prefix:.github": ".github",
  makefile: "Makefile",
  makefile_or_hooks: "Makefile / hooks",
  scripts: "scripts",
  "prefix:scripts": "scripts",
  hooks: "hooks",
  "prefix:.git/hooks": "hooks",
  "prefix:hooks": "hooks",
  symlink: "symlink",
  exec_bit: "exécutable",
};

const FULL_TEXT_KEYS = new Set([
  "content",
  "diff",
  "unified_diff",
  "patch",
  "stdin",
]);

const PRIORITY_KEYS = [
  "path",
  "paths",
  "argv",
  "cwd",
  "stdin",
  "env",
  "content",
  "diff",
  "unified_diff",
  "patch",
  "content_hash",
  "packages",
  "manager",
  "url",
  "op",
  "message",
  "args",
  "extra_args",
  "bundle",
  "commit",
  "copy_to",
  "staged",
  "timeout_s",
  "publish",
  "ports",
  "host_port",
  "expose",
  "port",
  "image",
  "ide_image",
  "sensitive",
];

function badgeLabel(reason: string): string {
  if (BADGE_LABEL[reason]) return BADGE_LABEL[reason];
  if (reason.startsWith("prefix:")) {
    const p = reason.slice("prefix:".length);
    if (p.includes("github")) return ".github";
    if (p.includes("scripts")) return "scripts";
    if (p.includes("hooks")) return "hooks";
    return p;
  }
  return reason;
}

function uniqueBadges(badges: IdeApprovalBadge[]): IdeApprovalBadge[] {
  const seen = new Set<string>();
  const out: IdeApprovalBadge[] = [];
  for (const b of badges) {
    const label = badgeLabel(b.reason);
    const key = `${label}|${b.path}`;
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(b);
  }
  return out;
}

function formatArgValue(key: string, value: unknown): string {
  if (FULL_TEXT_KEYS.has(key) && typeof value === "string") {
    return value;
  }
  if (typeof value === "string") return value;
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

/** Tous les champs d'args — rien n'est tronqué (scroll CSS). */
function fullArgEntries(
  approval: IdeApproval,
): { key: string; value: string; scroll: boolean }[] {
  const a = approval.args || {};
  const entries: { key: string; value: string; scroll: boolean }[] = [];
  const seen = new Set<string>();
  if (approval.slug) {
    entries.push({ key: "slug", value: approval.slug, scroll: false });
    seen.add("slug");
  }
  for (const key of PRIORITY_KEYS) {
    if (!(key in a)) continue;
    const raw = a[key];
    if (raw === null || raw === undefined || raw === "" || raw === false) continue;
    if (Array.isArray(raw) && raw.length === 0) continue;
    if (typeof raw === "object" && !Array.isArray(raw) && Object.keys(raw).length === 0) {
      continue;
    }
    entries.push({
      key,
      value: formatArgValue(key, raw),
      scroll: FULL_TEXT_KEYS.has(key),
    });
    seen.add(key);
  }
  for (const key of Object.keys(a).sort()) {
    if (seen.has(key)) continue;
    const raw = a[key];
    if (raw === null || raw === undefined || raw === "") continue;
    entries.push({
      key,
      value: formatArgValue(key, raw),
      scroll: FULL_TEXT_KEYS.has(key),
    });
  }
  return entries;
}

/** Popup bloquant : une opération IDE attend une décision humaine. */
export function IdeApprovalModal({ userId }: Props) {
  const [items, setItems] = useState<IdeApproval[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [report, setReport] = useState<Record<string, unknown> | null>(null);

  const refresh = useCallback(async () => {
    try {
      const rows = await listIdeApprovals(userId);
      setItems(rows);
      setError("");
    } catch {
      /* backend absent : pas de fausse alerte */
    }
  }, [userId]);

  useEffect(() => {
    void refresh();
    const id = window.setInterval(() => void refresh(), 4000);
    return () => window.clearInterval(id);
  }, [refresh]);

  const current = items[0];

  async function onDecide(accept: boolean) {
    if (!current) return;
    setBusy(true);
    try {
      const body = await decideIdeApproval(current.id, accept, userId);
      if (accept && body.result) setReport(body.result);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "échec");
    } finally {
      setBusy(false);
    }
  }

  if (report) {
    const status = String(report.status ?? (report.ok ? "ok" : "error"));
    const stdout = typeof report.stdout === "string" ? report.stdout : "";
    const stderr = typeof report.stderr === "string" ? report.stderr : "";
    const err = typeof report.error === "string" ? report.error : "";
    return (
      <div className="ide-hitl-backdrop" role="presentation">
        <div
          className="ide-hitl-dialog"
          role="alertdialog"
          aria-label="Résultat IDE"
        >
          <p className="ide-hitl-kicker">Résultat IDE</p>
          <h2>{status === "ok" ? "Exécuté" : status}</h2>
          <p className="ide-hitl-lead">
            Sortie encadrée (données non fiables).
          </p>
          {stdout ? <pre className="ide-hitl-pre ide-hitl-pre-tall">{stdout}</pre> : null}
          {stderr ? <pre className="ide-hitl-pre ide-hitl-pre-tall">{stderr}</pre> : null}
          {err ? <p className="ide-hitl-error">{err}</p> : null}
          <div className="ide-hitl-actions">
            <button
              type="button"
              className="ide-hitl-accept"
              onClick={() => setReport(null)}
            >
              Fermer
            </button>
          </div>
        </div>
      </div>
    );
  }

  if (!current) return null;

  const badges = uniqueBadges(current.badges || []);
  const details = fullArgEntries(current);

  return (
    <div className="ide-hitl-backdrop" role="presentation">
      <div
        className="ide-hitl-dialog"
        role="alertdialog"
        aria-labelledby="ide-approval-title"
        aria-modal="true"
      >
        <p className="ide-hitl-kicker">
          Approbation IDE
          {items.length > 1 ? ` · 1 / ${items.length}` : ""}
        </p>
        <h2 id="ide-approval-title">{current.op}</h2>
        <p className="ide-hitl-lead">
          Rien n&apos;est lancé tant que vous n&apos;avez pas approuvé. Tous les
          arguments sont affichés ci-dessous (scroll si long).
        </p>
        {badges.length > 0 ? (
          <div className="ide-hitl-badges" aria-label="Alertes">
            {badges.map((b, i) => (
              <span
                key={`${b.path}-${b.reason}-${i}`}
                className="ide-hitl-badge"
                title={b.path || undefined}
              >
                {badgeLabel(b.reason)}
                {b.path ? ` · ${b.path}` : ""}
              </span>
            ))}
          </div>
        ) : null}
        <section>
          <h3>Résumé</h3>
          <pre className="ide-hitl-pre ide-hitl-pre-tall">
            {current.summary || current.op}
          </pre>
        </section>
        {details.length > 0 ? (
          <section>
            <h3>Arguments complets</h3>
            <div className="ide-hitl-args">
              {details.map((d) => (
                <div key={d.key} className="ide-hitl-arg">
                  <div className="ide-hitl-arg-key">{d.key}</div>
                  <pre
                    className={
                      d.scroll
                        ? "ide-hitl-pre ide-hitl-pre-tall"
                        : "ide-hitl-pre"
                    }
                  >
                    {d.value}
                  </pre>
                </div>
              ))}
            </div>
          </section>
        ) : null}
        {current.expires_at ? (
          <p className="ide-hitl-muted">Expire : {current.expires_at}</p>
        ) : null}
        {error ? <p className="ide-hitl-error">{error}</p> : null}
        <div className="ide-hitl-actions">
          <button
            type="button"
            className="ide-hitl-reject"
            disabled={busy}
            onClick={() => void onDecide(false)}
          >
            Refuser
          </button>
          <button
            type="button"
            className="ide-hitl-accept"
            disabled={busy}
            onClick={() => void onDecide(true)}
          >
            Approuver
          </button>
        </div>
      </div>
    </div>
  );
}
