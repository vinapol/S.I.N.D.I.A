import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { DocumentDetail, DocumentSummary } from "../api/documents";
import { documentFileUrl } from "../api/documents";
import type { Fact } from "../api/memoryTypes";
import { sendMailDraft } from "../api/mail";
import { DocModal } from "../components/DocPreview/DocModal";
import { DocPreview } from "../components/DocPreview/DocPreview";
import { MailFollowPanel } from "../components/MailFollowPanel/MailFollowPanel";
import { MemoryGraph3D } from "../components/MemoryView/MemoryGraph3D";
import { WorldPlansPanel } from "../components/WorldPlansPanel/WorldPlansPanel";
import {
  channelTone,
  useChannelAlerts,
} from "../hooks/useChannelAlerts";
import type { useMemory } from "../hooks/useMemory";
import { formatBytes } from "../utils/format";
import { formatDateFr } from "../lib/dates";
import type { ChannelAlert } from "../api/perception";
import type { WorkspaceArtifact } from "../utils/fences";
import {
  artifactFromChannelAlert,
  replyPromptForArtifact,
} from "../utils/fences";
import {
  buildMemoryItems,
  buildRelationItems,
  TYPE_LABELS,
  type MemType,
  type RelationListItem,
} from "./memoryItems";
import "../components/ChannelAlertDot/ChannelAlertDot.css";

type WsView = "memoire" | "relation" | "document" | "workspace" | "suivi";
type SuiviPage = "relances" | "plans";

type Mem = ReturnType<typeof useMemory>;

type Props = {
  documents: DocumentSummary[];
  mem: Mem;
  artifacts: WorkspaceArtifact[];
  previewDoc: DocumentDetail | null;
  docBusy: boolean;
  docError: string | null;
  onOpenDoc: (d: DocumentSummary) => void;
  onClosePreview: () => void;
  /** Ajoute un artefact externe (mail/Slack) au Workspace. */
  onAddArtifact?: (art: WorkspaceArtifact) => void;
  /** Préremplit le composer chat pour répondre avec S.I.N.D.I.A. */
  onAskSindia?: (prompt: string) => void;
  /** Focus un artefact (ex. brouillon mail depuis le chat). */
  focusArtifactId?: string | null;
  focusNonce?: number;
  /** Après envoi mail : injecte l’échange dans le chat. */
  onMailExchange?: (ex: { userText: string; reply: string }) => void;
};

const MEM_FILTERS: { type: MemType | "all"; label: string }[] = [
  { type: "all", label: "Tous" },
  { type: "texte", label: "Texte" },
];

const ART_FILTERS: { type: string; label: string }[] = [
  { type: "all", label: "Tous" },
  { type: "code", label: "Code" },
  { type: "texte", label: "Texte" },
  { type: "document", label: "Docs" },
  { type: "mail", label: "Mails" },
];

function FactViewer({ fact }: { fact: Fact }) {
  const typeHint = (fact.tags || []).join(", ");
  return (
    <div className="doc-block">
      <h2>Fait mémoire</h2>
      <p style={{ whiteSpace: "pre-wrap" }}>{fact.content}</p>
      {typeHint ? (
        <p style={{ fontSize: 12, color: "var(--text-dim)" }}>
          Tags : {typeHint}
        </p>
      ) : null}
      {fact.source || fact.provenance ? (
        <p style={{ fontSize: 12, color: "var(--text-dim)" }}>
          Source : {fact.source || fact.provenance}
        </p>
      ) : null}
    </div>
  );
}

function RelationListPage({
  items,
  selectedId,
  onSelect,
}: {
  items: RelationListItem[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}) {
  if (items.length === 0) {
    return <p className="ws-empty-list">Aucune relation pour l’instant.</p>;
  }
  return (
    <div className="rel-page-list no-scrollbar">
      {items.map((rel) => (
        <button
          key={rel.id}
          type="button"
          className="item-btn"
          aria-current={selectedId === rel.id}
          onClick={() => onSelect(rel.id)}
        >
          <span className="item-icon">REL</span>
          <span className="item-meta">
            <span className="item-title od-clamp-2">{rel.title}</span>
            <span className="item-sub od-truncate">{rel.sub}</span>
          </span>
        </button>
      ))}
      {items.find((r) => r.id === selectedId) ? (
        <article className="rel-card">
          <h3>{items.find((r) => r.id === selectedId)?.title}</h3>
          <p>{items.find((r) => r.id === selectedId)?.desc}</p>
          <div className="rel-tags">
            {(items.find((r) => r.id === selectedId)?.tags || []).map((t) => (
              <span key={t} className="tag">
                {t}
              </span>
            ))}
          </div>
        </article>
      ) : null}
    </div>
  );
}

function RelationGraphPage({ mem }: { mem: Mem }) {
  return (
    <div className="rel-page-graph">
      <MemoryGraph3D mem={mem} />
    </div>
  );
}

function ArtifactViewer({
  art,
  onAskSindia,
  onMailExchange,
  onMailSent,
}: {
  art: WorkspaceArtifact;
  onAskSindia?: (prompt: string) => void;
  onMailExchange?: (ex: { userText: string; reply: string }) => void;
  onMailSent?: () => void;
}) {
  const isInbox =
    art.source === "alert-mail" ||
    art.lang === "mail-in" ||
    art.source === "alert-slack";
  const isOutboundMail = art.kind === "mail" && !isInbox;
  const [text, setText] = useState(art.body);
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  const areaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    setText(art.body);
    setStatus("");
    setSent(false);
  }, [art.id, art.body]);

  useLayoutEffect(() => {
    if (!isOutboundMail) return;
    const el = areaRef.current;
    if (!el) return;
    el.style.height = "0px";
    el.style.height = `${Math.max(el.scrollHeight, 160)}px`;
  }, [isOutboundMail, text]);

  const badge =
    art.source === "alert-mail" || art.lang === "mail-in"
      ? "Mail reçu"
      : art.kind === "mail"
        ? "Brouillon"
        : art.source === "alert-slack"
          ? "Slack"
          : art.kind === "code"
            ? "Code"
            : art.kind === "texte"
              ? "Texte"
              : "Document";

  async function onCopy() {
    try {
      await navigator.clipboard.writeText(text);
      setStatus("Copié");
    } catch {
      setStatus("Copie impossible");
    }
  }

  async function onSend() {
    if (busy || sent) return;
    setBusy(true);
    setStatus("Envoi…");
    try {
      const res = await sendMailDraft(text);
      const reply = res.reply || res.error || "Envoi terminé.";
      setStatus(res.ok ? "Envoyé" : res.error || "Échec");
      if (res.ok) {
        setSent(true);
        onMailExchange?.({ userText: "Envoyer", reply });
        onMailSent?.();
      } else {
        onMailExchange?.({ userText: "Envoyer", reply });
      }
    } catch (e) {
      setStatus(e instanceof Error ? e.message : "Échec envoi");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="bubble-code ws-artifact-pane">
      <div className="bubble-code-bar">
        <span className="bubble-code-dots" aria-hidden="true">
          <i />
          <i />
          <i />
        </span>
        <span className="bubble-code-lang">
          {art.lang || badge} · {badge}
        </span>
        {status ? <span className="bubble-code-status">{status}</span> : null}
        {isInbox && onAskSindia ? (
          <button
            type="button"
            className="bubble-code-btn ws-reply-btn"
            onClick={() => onAskSindia(replyPromptForArtifact(art))}
          >
            Répondre avec S.I.N.D.I.A.
          </button>
        ) : null}
        {isOutboundMail ? (
          <span className="bubble-code-actions ws-mail-actions">
            <button
              type="button"
              className="bubble-code-btn"
              onClick={() => void onCopy()}
            >
              Copier
            </button>
            <button
              type="button"
              className="bubble-code-btn bubble-code-btn-send"
              disabled={busy || sent}
              onClick={() => void onSend()}
            >
              {sent ? "Envoyé" : "Envoyer"}
            </button>
          </span>
        ) : null}
      </div>
      {isOutboundMail ? (
        <textarea
          ref={areaRef}
          className="bubble-code-edit bubble-doc-edit bubble-doc-mail ws-mail-edit"
          value={text}
          onChange={(e) => setText(e.target.value)}
          spellCheck
          rows={8}
          readOnly={sent}
        />
      ) : (
        <pre className="bubble-code-edit bubble-doc-readonly">{art.body}</pre>
      )}
    </div>
  );
}

const NAV: {
  id: WsView;
  label: string;
  icon: "mem" | "rel" | "doc" | "ws" | "suivi";
}[] = [
  { id: "memoire", label: "Mémoire", icon: "mem" },
  { id: "relation", label: "Relation", icon: "rel" },
  { id: "document", label: "Document", icon: "doc" },
  { id: "workspace", label: "Workspace", icon: "ws" },
  { id: "suivi", label: "Suivi", icon: "suivi" },
];

function NavIcon({
  kind,
}: {
  kind: "mem" | "rel" | "doc" | "ws" | "suivi";
}) {
  if (kind === "mem") {
    return (
      <svg
        className="od-icon"
        style={{ ["--od-icon-size" as string]: "15px" }}
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.75"
        aria-hidden="true"
      >
        <path d="M4 7a3 3 0 0 1 3-3h10a3 3 0 0 1 3 3v2H4V7Zm0 4h16v6a3 3 0 0 1-3 3H7a3 3 0 0 1-3-3v-6Z" />
      </svg>
    );
  }
  if (kind === "rel") {
    return (
      <svg
        className="od-icon"
        style={{ ["--od-icon-size" as string]: "15px" }}
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.75"
        aria-hidden="true"
      >
        <circle cx="6" cy="12" r="2.5" />
        <circle cx="18" cy="6" r="2.5" />
        <circle cx="18" cy="18" r="2.5" />
        <path d="M8.2 11.2 15.5 7.2M8.2 12.8l7.3 4" />
      </svg>
    );
  }
  if (kind === "doc") {
    return (
      <svg
        className="od-icon"
        style={{ ["--od-icon-size" as string]: "15px" }}
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.75"
        aria-hidden="true"
      >
        <path d="M7 3.5h7l4 4V20a1.5 1.5 0 0 1-1.5 1.5h-9.5A1.5 1.5 0 0 1 5.5 20V5A1.5 1.5 0 0 1 7 3.5Z" />
        <path d="M14 3.5V8h4.5" />
      </svg>
    );
  }
  if (kind === "suivi") {
    return (
      <svg
        className="od-icon"
        style={{ ["--od-icon-size" as string]: "15px" }}
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.75"
        aria-hidden="true"
      >
        <rect x="4" y="5" width="16" height="15" rx="2" />
        <path d="M8 3v4M16 3v4M4 10h16" />
        <path d="M9 14h2M13 14h2M9 17h2" />
      </svg>
    );
  }
  return (
    <svg
      className="od-icon"
      style={{ ["--od-icon-size" as string]: "15px" }}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      aria-hidden="true"
    >
      <rect x="3.5" y="4.5" width="7" height="7" rx="1.5" />
      <rect x="13.5" y="4.5" width="7" height="7" rx="1.5" />
      <rect x="3.5" y="12.5" width="7" height="7" rx="1.5" />
      <rect x="13.5" y="12.5" width="7" height="7" rx="1.5" />
    </svg>
  );
}

export function WorkspacePanel(p: Props) {
  const [wsView, setWsView] = useState<WsView>("memoire");
  const [typeFilter, setTypeFilter] = useState<MemType | "all">("all");
  const [artFilter, setArtFilter] = useState("all");
  const [selectedFactId, setSelectedFactId] = useState<string | null>(null);
  const [selectedRelId, setSelectedRelId] = useState<string | null>(null);
  const [selectedDocId, setSelectedDocId] = useState<string | null>(null);
  const [selectedArtId, setSelectedArtId] = useState<string | null>(null);
  const [relPage, setRelPage] = useState<"list" | "graph">("list");
  const [suiviPage, setSuiviPage] = useState<SuiviPage>("relances");
  const [docModalOpen, setDocModalOpen] = useState(false);
  const [docListExpanded, setDocListExpanded] = useState(false);
  const [artListExpanded, setArtListExpanded] = useState(false);
  const [pinnedArt, setPinnedArt] = useState<WorkspaceArtifact | null>(null);
  const [suiviRefreshKey, setSuiviRefreshKey] = useState(0);
  const alerts = useChannelAlerts();
  const alertTone = alerts.tone;

  const docSelected = Boolean(selectedDocId || p.previewDoc);
  const docRailSlim =
    wsView === "document" && docSelected && !docListExpanded;
  const artSelected = Boolean(selectedArtId || pinnedArt);
  const artRailSlim =
    wsView === "workspace" && artSelected && !artListExpanded;
  const slimRail = docRailSlim || artRailSlim;

  useEffect(() => {
    if (!p.focusNonce || !p.focusArtifactId) return;
    const art =
      p.artifacts.find((a) => a.id === p.focusArtifactId) ||
      (pinnedArt && pinnedArt.id === p.focusArtifactId ? pinnedArt : null);
    if (!art) return;
    setSelectedArtId(art.id);
    setArtFilter(art.kind === "mail" ? "mail" : "all");
    setArtListExpanded(false);
    setWsView("workspace");
  }, [p.focusNonce, p.focusArtifactId, p.artifacts, pinnedArt]);

  function openChannelAlert(alert: ChannelAlert) {
    const art = artifactFromChannelAlert(alert);
    if (!art) return;
    setPinnedArt(art);
    p.onAddArtifact?.(art);
    setSelectedArtId(art.id);
    setArtFilter(art.kind === "mail" ? "mail" : "all");
    setArtListExpanded(false);
    setWsView("workspace");
    alerts.setOpen(false);
    void alerts.handleAckOne(alert.id);
    p.onAskSindia?.(replyPromptForArtifact(art));
  }

  const factItems = useMemo(() => {
    const all = buildMemoryItems([], p.mem.facts);
    return all.filter((i) => typeFilter === "all" || i.type === typeFilter);
  }, [p.mem.facts, typeFilter]);

  const relationItems = useMemo(
    () =>
      buildRelationItems({
        pairs: p.mem.pairs,
        decls: p.mem.decls,
        subsets: p.mem.subsets,
        instances: p.mem.instances,
        setOps: p.mem.setOps,
      }),
    [p.mem.pairs, p.mem.decls, p.mem.subsets, p.mem.instances, p.mem.setOps],
  );

  const filteredArts = useMemo(() => {
    const base = p.artifacts.filter(
      (a) => artFilter === "all" || a.kind === artFilter,
    );
    if (
      pinnedArt &&
      (artFilter === "all" || pinnedArt.kind === artFilter) &&
      !base.some((a) => a.id === pinnedArt.id)
    ) {
      return [pinnedArt, ...base];
    }
    return base;
  }, [p.artifacts, artFilter, pinnedArt]);

  const selectedFact =
    factItems.find((i) => i.id === selectedFactId) || null;
  const selectedRel =
    relationItems.find((r) => r.id === selectedRelId) ||
    relationItems[0] ||
    null;
  const selectedArt =
    filteredArts.find((a) => a.id === selectedArtId) ||
    (pinnedArt && pinnedArt.id === selectedArtId ? pinnedArt : null) ||
    filteredArts[0] ||
    null;

  const listTitle =
    wsView === "memoire"
      ? "Faits"
      : wsView === "relation"
        ? "Relations"
        : wsView === "document"
          ? "Documents"
          : wsView === "suivi"
            ? "Suivi"
            : "Artefacts";

  const viewerPath =
    wsView === "memoire"
      ? selectedFact?.path || "Sélectionnez un fait"
      : wsView === "relation"
        ? selectedRel?.path || "Graphe de relations"
        : wsView === "document"
          ? p.previewDoc
            ? `docs/${p.previewDoc.filename || p.previewDoc.id}`
            : "Sélectionnez un document"
          : wsView === "suivi"
            ? suiviPage === "relances"
              ? "suivi / relances mail"
              : "suivi / planification"
            : selectedArt
              ? `workspace/${selectedArt.lang}/${selectedArt.id.slice(0, 8)}`
              : "Sélectionnez un artefact";

  const viewerBadge =
    wsView === "memoire"
      ? selectedFact
        ? TYPE_LABELS[selectedFact.type]
        : null
      : wsView === "relation"
        ? "Relation"
        : wsView === "document"
          ? p.previewDoc
            ? "Document"
            : null
          : wsView === "suivi"
            ? suiviPage === "relances"
              ? "Relances"
              : "Plans"
            : selectedArt
              ? selectedArt.kind === "mail"
                ? "Mail"
                : selectedArt.kind === "code"
                  ? "Code"
                  : "Texte"
              : null;

  return (
    <aside className="panel workspace" aria-label="Workspace">
      <header
        className={`ws-brand${alertTone ? ` alert-${alertTone}` : ""}`}
        data-alert-tone={alertTone || undefined}
      >
        <div className="ws-brand-alert">
          <button
            type="button"
            className={`logo-mark logo-mark-btn${alertTone ? ` alert-${alertTone}` : ""}${alerts.unacked > 0 ? " has-alerts" : ""}`}
            aria-label={
              alerts.unacked > 0
                ? `${alerts.unacked} alerte(s) externe(s)`
                : "Alertes externes"
            }
            aria-expanded={alerts.open}
            title={
              alerts.unacked > 0
                ? `${alerts.unacked} alerte(s) — cliquer pour ouvrir`
                : "Alertes mail / Slack"
            }
            onClick={() => alerts.setOpen((o) => !o)}
          >
            {alerts.unacked > 0 ? (
              <span className="logo-alert-badge">
                {alerts.unacked > 9 ? "9+" : alerts.unacked}
              </span>
            ) : null}
          </button>

          {alerts.open ? (
            <div
              className={`channel-alert-panel brand-alert-panel${alertTone ? ` tone-${alertTone}` : ""}`}
            >
              <div className="channel-alert-panel-head">
                <strong>Extérieur</strong>
                <button
                  type="button"
                  className="channel-alert-link"
                  disabled={alerts.busy || alerts.unacked === 0}
                  onClick={() => void alerts.handleAckAll()}
                >
                  Tout acquitter
                </button>
              </div>
              {alerts.unacked === 0 ? (
                <p className="channel-alert-empty">Aucune alerte en attente.</p>
              ) : (
                <ul className="channel-alert-list">
                  {alerts.alerts.map((a) => {
                    const itemTone = channelTone(a.channel);
                    const canOpen = Boolean(artifactFromChannelAlert(a));
                    return (
                      <li key={a.id} className={`tone-${itemTone}`}>
                        <div className="channel-alert-item-top">
                          <span
                            className={`channel-alert-chan tone-${itemTone}`}
                          >
                            {a.channel}
                          </span>
                          <button
                            type="button"
                            className="channel-alert-link"
                            disabled={alerts.busy}
                            onClick={() => void alerts.handleAckOne(a.id)}
                          >
                            OK
                          </button>
                        </div>
                        {canOpen ? (
                          <button
                            type="button"
                            className="channel-alert-open"
                            onClick={() => openChannelAlert(a)}
                          >
                            <span className="channel-alert-title">
                              {a.title}
                            </span>
                            <span className="channel-alert-body">{a.body}</span>
                            <span className="channel-alert-cta">
                              Ouvrir dans Workspace →
                            </span>
                          </button>
                        ) : (
                          <>
                            <div className="channel-alert-title">{a.title}</div>
                            <div className="channel-alert-body">{a.body}</div>
                          </>
                        )}
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          ) : null}
        </div>
        <div className="brand-text">
          <div className="brand-name">S.I.N.D.I.A.</div>
          <div className="brand-sub">Symbolique · déterministe</div>
        </div>
      </header>

      <nav className="ws-nav" aria-label="Navigation workspace">
        <div className="segmented ws-nav-segmented">
          {NAV.map((n) => (
            <button
              key={n.id}
              type="button"
              className="ws-nav-btn"
              aria-pressed={wsView === n.id}
              onClick={() => setWsView(n.id)}
            >
              <NavIcon kind={n.icon} />
              {n.label}
            </button>
          ))}
        </div>
      </nav>

      <div
        className={`ws-body${
          wsView === "relation" || wsView === "suivi" || slimRail
            ? " ws-body-relation"
            : ""
        }`}
      >
        {wsView === "relation" ? (
          <nav className="rel-side-nav" aria-label="Pages Relation">
            <button
              type="button"
              className="rel-side-btn"
              aria-pressed={relPage === "list"}
              title="Liste"
              aria-label="Liste des relations"
              onClick={() => setRelPage("list")}
            >
              <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
                <path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01" />
              </svg>
              <span>Liste</span>
            </button>
            <button
              type="button"
              className="rel-side-btn"
              aria-pressed={relPage === "graph"}
              title="Graphe"
              aria-label="Graphe 3D"
              onClick={() => setRelPage("graph")}
            >
              <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
                <circle cx="6" cy="12" r="2.5" />
                <circle cx="18" cy="6" r="2.5" />
                <circle cx="18" cy="18" r="2.5" />
                <path d="M8.2 11.2 15.5 7.2M8.2 12.8l7.3 4" />
              </svg>
              <span>Graphe</span>
            </button>
          </nav>
        ) : null}

        {wsView === "suivi" ? (
          <nav className="rel-side-nav" aria-label="Pages Suivi">
            <button
              type="button"
              className="rel-side-btn"
              aria-pressed={suiviPage === "relances"}
              title="Relances"
              aria-label="Relances mail"
              onClick={() => setSuiviPage("relances")}
            >
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
                <path d="M4 6.5A2.5 2.5 0 0 1 6.5 4h11A2.5 2.5 0 0 1 20 6.5v11a2.5 2.5 0 0 1-2.5 2.5h-11A2.5 2.5 0 0 1 4 17.5v-11Z" />
                <path d="m5 8 7 5 7-5" />
              </svg>
              <span>Relances</span>
            </button>
            <button
              type="button"
              className="rel-side-btn"
              aria-pressed={suiviPage === "plans"}
              title="Plans"
              aria-label="Planification"
              onClick={() => setSuiviPage("plans")}
            >
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
                <rect x="4" y="5" width="16" height="15" rx="2" />
                <path d="M8 3v4M16 3v4M4 10h16" />
              </svg>
              <span>Plans</span>
            </button>
          </nav>
        ) : null}

        {wsView === "document" && docRailSlim ? (
          <nav className="rel-side-nav doc-side-nav" aria-label="Documents">
            <button
              type="button"
              className="rel-side-btn"
              title="Élargir la liste"
              aria-label="Élargir la liste des documents"
              onClick={() => setDocListExpanded(true)}
            >
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
                <path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01" />
              </svg>
              <span>Liste</span>
            </button>
            {p.documents.map((doc) => {
              const active =
                selectedDocId === doc.id || p.previewDoc?.id === doc.id;
              return (
                <button
                  key={doc.id}
                  type="button"
                  className="rel-side-btn"
                  aria-pressed={active}
                  title={doc.title || doc.filename}
                  aria-label={doc.title || doc.filename}
                  onClick={() => {
                    setSelectedDocId(doc.id);
                    setDocListExpanded(false);
                    void p.onOpenDoc(doc);
                  }}
                >
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
                    <path d="M7 3.5h7l4 4V20a1.5 1.5 0 0 1-1.5 1.5h-9.5A1.5 1.5 0 0 1 5.5 20V5A1.5 1.5 0 0 1 7 3.5Z" />
                    <path d="M14 3.5V8h4.5" />
                  </svg>
                  <span>Doc</span>
                </button>
              );
            })}
          </nav>
        ) : null}

        {wsView === "workspace" && artRailSlim ? (
          <nav className="rel-side-nav doc-side-nav" aria-label="Artefacts">
            <button
              type="button"
              className="rel-side-btn"
              title="Élargir la liste"
              aria-label="Élargir la liste des artefacts"
              onClick={() => setArtListExpanded(true)}
            >
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
                <path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01" />
              </svg>
              <span>Liste</span>
            </button>
            {filteredArts.map((art) => (
              <button
                key={art.id}
                type="button"
                className="rel-side-btn"
                aria-pressed={(selectedArtId || selectedArt?.id) === art.id}
                title={art.title}
                aria-label={art.title}
                onClick={() => {
                  setSelectedArtId(art.id);
                  setArtListExpanded(false);
                }}
              >
                <span className="rel-side-short">{art.short.slice(0, 3)}</span>
              </button>
            ))}
          </nav>
        ) : null}

        {wsView !== "relation" && wsView !== "suivi" && !slimRail ? (
        <div className="ws-list-pane no-scrollbar">
          <div className="ws-list-head">
            <span className="ws-list-title">{listTitle}</span>
            {(wsView === "document" && docSelected) ||
            (wsView === "workspace" && artSelected) ? (
              <button
                type="button"
                className="ws-list-collapse"
                title="Réduire la liste"
                aria-label="Réduire la liste"
                onClick={() => {
                  if (wsView === "document") setDocListExpanded(false);
                  else setArtListExpanded(false);
                }}
              >
                ‹
              </button>
            ) : null}
          </div>

          {wsView === "memoire" ? (
            <div
              className="type-filter"
              role="toolbar"
              aria-label="Filtrer les faits"
            >
              {MEM_FILTERS.map((f) => (
                <button
                  key={f.type}
                  type="button"
                  className="chip"
                  aria-pressed={typeFilter === f.type}
                  onClick={() => setTypeFilter(f.type)}
                >
                  {f.label}
                </button>
              ))}
            </div>
          ) : null}

          {wsView === "workspace" ? (
            <div
              className="type-filter"
              role="toolbar"
              aria-label="Filtrer les artefacts"
            >
              {ART_FILTERS.map((f) => (
                <button
                  key={f.type}
                  type="button"
                  className="chip"
                  aria-pressed={artFilter === f.type}
                  onClick={() => setArtFilter(f.type)}
                >
                  {f.label}
                </button>
              ))}
            </div>
          ) : null}

          <div className="item-list" role="listbox" aria-label={listTitle}>
            {wsView === "memoire" ? (
              factItems.length === 0 ? (
                <p className="ws-empty-list">Aucun fait pour ce filtre.</p>
              ) : (
                factItems.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    className="item-btn"
                    role="option"
                    aria-current={selectedFactId === item.id}
                    onClick={() => {
                      setSelectedFactId(item.id);
                      p.onClosePreview();
                    }}
                  >
                    <span className="item-icon">{item.short}</span>
                    <span className="item-meta">
                      <span className="item-title od-clamp-2">{item.title}</span>
                      <span className="item-sub od-truncate">{item.sub}</span>
                    </span>
                  </button>
                ))
              )
            ) : null}

            {wsView === "document" ? (
              p.documents.length === 0 ? (
                <p className="ws-empty-list">Aucun document importé.</p>
              ) : (
                p.documents.map((doc) => (
                  <button
                    key={doc.id}
                    type="button"
                    className="item-btn"
                    role="option"
                    aria-current={
                      selectedDocId === doc.id || p.previewDoc?.id === doc.id
                    }
                    onClick={() => {
                      setSelectedDocId(doc.id);
                      setDocListExpanded(false);
                      setDocModalOpen(true);
                      void p.onOpenDoc(doc);
                    }}
                  >
                    <span className="item-icon">DOC</span>
                    <span className="item-meta">
                      <span className="item-title od-clamp-2">
                        {doc.title || doc.filename}
                      </span>
                      <span className="item-sub od-truncate">
                        {[formatBytes(doc.byte_size), formatDateFr(doc.created_at)]
                          .filter(Boolean)
                          .join(" · ")}
                      </span>
                    </span>
                  </button>
                ))
              )
            ) : null}

            {wsView === "workspace" ? (
              filteredArts.length === 0 ? (
                <p className="ws-empty-list">
                  Aucun artefact chat pour l’instant. Les blocs code / mail /
                  texte des réponses apparaîtront ici.
                </p>
              ) : (
                filteredArts.map((art) => (
                  <button
                    key={art.id}
                    type="button"
                    className="item-btn"
                    role="option"
                    aria-current={(selectedArtId || selectedArt?.id) === art.id}
                    onClick={() => {
                      setSelectedArtId(art.id);
                      setArtListExpanded(false);
                    }}
                  >
                    <span className="item-icon">{art.short}</span>
                    <span className="item-meta">
                      <span className="item-title od-clamp-2">{art.title}</span>
                      <span className="item-sub od-truncate">
                        {art.lang} · {art.kind}
                      </span>
                    </span>
                  </button>
                ))
              )
            ) : null}
          </div>
        </div>
        ) : null}

        <section className="ws-viewer no-scrollbar" aria-label="Visualiseur">
          <div className="viewer-bar">
            <span className="viewer-path od-truncate">
              {wsView === "relation"
                ? relPage === "list"
                  ? "relations / liste"
                  : "relations / graphe 3D"
                : viewerPath}
            </span>
            {wsView === "document" && p.previewDoc ? (
              <button
                type="button"
                className="viewer-badge viewer-expand"
                onClick={() => setDocModalOpen(true)}
              >
                Agrandir
              </button>
            ) : wsView === "relation" ? (
              <span className="viewer-badge">
                {relPage === "list" ? "Liste" : "Graphe"}
              </span>
            ) : wsView === "suivi" ? (
              <span className="viewer-badge">
                {suiviPage === "relances" ? "Relances" : "Plans"}
              </span>
            ) : viewerBadge ? (
              <span className="viewer-badge">{viewerBadge}</span>
            ) : null}
          </div>
          <div className="viewer-content no-scrollbar">
            {wsView === "memoire" ? (
              selectedFact?.fact ? (
                <FactViewer fact={selectedFact.fact} />
              ) : (
                <div className="viewer-empty">
                  <strong>Aucun fait ouvert</strong>
                  <span>Choisissez un élément dans la liste Mémoire.</span>
                </div>
              )
            ) : null}

            {wsView === "relation" ? (
              relPage === "list" ? (
                <RelationListPage
                  items={relationItems}
                  selectedId={selectedRelId || selectedRel?.id || null}
                  onSelect={setSelectedRelId}
                />
              ) : (
                <RelationGraphPage mem={p.mem} />
              )
            ) : null}

            {wsView === "document" ? (
              p.previewDoc ? (
                <DocPreview
                  doc={p.previewDoc}
                  fileSrc={documentFileUrl(p.previewDoc.id)}
                  onExpand={() => setDocModalOpen(true)}
                />
              ) : p.docBusy ? (
                <div className="viewer-empty">
                  <strong>Chargement…</strong>
                </div>
              ) : p.docError ? (
                <div className="viewer-empty">
                  <strong>Erreur</strong>
                  <span>{p.docError}</span>
                </div>
              ) : (
                <div className="viewer-empty">
                  <strong>Aucun document ouvert</strong>
                  <span>Importez ou sélectionnez un fichier.</span>
                </div>
              )
            ) : null}

            {wsView === "workspace" ? (
              selectedArt ? (
                <ArtifactViewer
                  art={selectedArt}
                  onAskSindia={p.onAskSindia}
                  onMailExchange={p.onMailExchange}
                  onMailSent={() => {
                    setSuiviPage("relances");
                    setSuiviRefreshKey((k) => k + 1);
                    setWsView("suivi");
                  }}
                />
              ) : (
                <div className="viewer-empty">
                  <strong>Aucun artefact</strong>
                  <span>
                    Les fenêtres générées dans le chat (code, mail, texte)
                    s’affichent ici.
                  </span>
                </div>
              )
            ) : null}

            {wsView === "suivi" ? (
              <div className="suivi-embed no-scrollbar">
                {suiviPage === "relances" ? (
                  <MailFollowPanel refreshKey={suiviRefreshKey} />
                ) : (
                  <WorldPlansPanel />
                )}
              </div>
            ) : null}
          </div>
        </section>
      </div>

      {docModalOpen && p.previewDoc ? (
        <DocModal
          doc={p.previewDoc}
          fileSrc={documentFileUrl(p.previewDoc.id)}
          onClose={() => setDocModalOpen(false)}
        />
      ) : null}
    </aside>
  );
}
