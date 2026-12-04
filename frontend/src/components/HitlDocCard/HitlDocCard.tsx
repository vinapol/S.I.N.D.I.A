import { useMemo, useState } from "react";
import { decideWorldPlan } from "../../api/plans";
import { markdownToPreviewHtml } from "../../utils/docRender";
import "./HitlDocCard.css";

export type HitlDocPayload = {
  plan_id: string;
  title?: string;
  formats?: string;
  doc_type?: string;
  preview_md?: string;
};

type Props = {
  payload: HitlDocPayload;
  onDone?: () => void;
};

export function parseHitlDocPayload(body: string): HitlDocPayload | null {
  try {
    const data = JSON.parse(body) as HitlDocPayload;
    if (!data?.plan_id) return null;
    return data;
  } catch {
    return null;
  }
}

export function HitlDocCard({ payload, onDone }: Props) {
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [editing, setEditing] = useState(false);
  const [md, setMd] = useState(payload.preview_md || "");
  const [done, setDone] = useState(false);

  const previewHtml = useMemo(
    () => markdownToPreviewHtml(md || "_Aperçu vide_"),
    [md],
  );

  async function decide(accept: boolean) {
    setBusy(true);
    setStatus("");
    try {
      const res = await decideWorldPlan(payload.plan_id, accept);
      if (!accept) {
        setStatus("Plan rejeté.");
        setDone(true);
      } else if (!res.ok) {
        setStatus(res.error || res.hint || "Échec approbation");
      } else {
        setStatus("Document approuvé et enregistré.");
        setDone(true);
        onDone?.();
      }
    } catch (e) {
      setStatus(e instanceof Error ? e.message : "échec");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={`hitl-doc-card${done ? " is-done" : ""}`}>
      <header className="hitl-doc-head">
        <span className="hitl-doc-badge">HITL doc</span>
        <h3 className="hitl-doc-title">
          {payload.title || "Document structuré"}
        </h3>
        <p className="hitl-doc-meta">
          {[payload.doc_type, payload.formats].filter(Boolean).join(" · ") ||
            "à valider"}
        </p>
      </header>
      <div className="hitl-doc-preview">
        {editing ? (
          <textarea
            className="hitl-doc-edit"
            value={md}
            onChange={(e) => setMd(e.target.value)}
            rows={12}
            spellCheck
          />
        ) : (
          <div
            className="hitl-doc-md"
            dangerouslySetInnerHTML={{ __html: previewHtml }}
          />
        )}
      </div>
      {status ? <p className="hitl-doc-status">{status}</p> : null}
      {!done ? (
        <div className="hitl-doc-actions">
          <button
            type="button"
            className="hitl-doc-btn hitl-doc-btn--ok"
            disabled={busy}
            onClick={() => void decide(true)}
          >
            Approuver
          </button>
          <button
            type="button"
            className="hitl-doc-btn"
            disabled={busy}
            onClick={() => setEditing((v) => !v)}
          >
            {editing ? "Aperçu" : "Modifier"}
          </button>
          <button
            type="button"
            className="hitl-doc-btn hitl-doc-btn--no"
            disabled={busy}
            onClick={() => void decide(false)}
          >
            Rejeter
          </button>
        </div>
      ) : null}
      {editing ? (
        <p className="hitl-doc-hint">
          L’édition locale sert à relire ; l’approbation enregistre le XML du
          plan (pas ce brouillon MD). Pour changer le contenu, rejette puis
          reformule.
        </p>
      ) : null}
    </div>
  );
}
