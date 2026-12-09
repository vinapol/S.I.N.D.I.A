import {
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
} from "react";
import type { DocumentDetail, DocumentSummary } from "../api/documents";
import { documentFileUrl } from "../api/documents";
import {
  listInvoices,
  type InvoiceSummary,
} from "../api/invoices";
import { sendMailDraft } from "../api/mail";
import { DocModal } from "../components/DocPreview/DocModal";
import { DocPreview } from "../components/DocPreview/DocPreview";
import { CodeurSuiviPanel } from "../components/CodeurSuiviPanel/CodeurSuiviPanel";
import { MailFollowPanel } from "../components/MailFollowPanel/MailFollowPanel";
import { MailTriagePanel } from "../components/MailTriagePanel/MailTriagePanel";
import { ToolRequestsPanel } from "../components/ToolRequestsPanel/ToolRequestsPanel";
import { MemoryGraph3D } from "../components/MemoryView/MemoryGraph3D";
import { RelationsCandidates } from "../components/MemoryView/RelationsCandidates";
import { WorldPlansPanel } from "../components/WorldPlansPanel/WorldPlansPanel";
import {
  HitlPlanCard,
  parseHitlPlanPayload,
} from "../components/HitlPlanCard/HitlPlanCard";
import { DailyDigestPanel } from "../components/DailyDigestPanel/DailyDigestPanel";
import { StructuredTemplatesPanel } from "../components/StructuredTemplatesPanel/StructuredTemplatesPanel";
import {
  channelTone,
  useChannelAlerts,
} from "../hooks/useChannelAlerts";
import type { ProjectKind } from "../api/exploration";
import type { useMemory } from "../hooks/useMemory";
import type { useProjects } from "../hooks/useProjects";
import { formatBytes } from "../utils/format";
import { markdownToPreviewHtml } from "../utils/docRender";
import { formatDateFr } from "../lib/dates";
import type { ChannelAlert } from "../api/perception";
import { isStructuredSourceXml } from "../utils/docKind";
import type { WorkspaceArtifact } from "../utils/fences";
import {
  artifactContentKey,
  artifactFromChannelAlert,
  isHitlPlanLang,
  isInvoiceLang,
  parseInvoiceFence,
  replyPromptForArtifact,
} from "../utils/fences";
import { PdfCanvas } from "../components/DocPreview/PdfCanvas";
import {
  buildRelationItems,
  type RelationListItem,
} from "./memoryItems";
import "../components/ChannelAlertDot/ChannelAlertDot.css";

type WsView =
  | "relation"
  | "document"
  | "workspace"
  | "suivi"
  | "projet";
type SuiviPage = "relances" | "tri" | "plans" | "outils" | "codeur" | "jour";
type RelPage = "list" | "validate" | "graph";

type Mem = ReturnType<typeof useMemory>;
type ProjectsHook = ReturnType<typeof useProjects>;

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
  /** Retire un artefact du Workspace (brouillon / code / alerte). */
  onRemoveArtifact?: (id: string) => void;
  /** Enregistre une édition d'artefact (resync chat + historique). */
  onSaveArtifact?: (
    art: WorkspaceArtifact,
    nextBody: string,
  ) => Promise<boolean> | boolean;
  /** Supprime un document importé. */
  onRemoveDoc?: (id: string) => void;
  /** Préremplit le composer chat pour répondre avec S.I.N.D.I.A. */
  onAskSindia?: (prompt: string) => void;
  /** Attache un document workspace au chat (joint: id) pour en discuter. */
  onDiscussDoc?: (doc: DocumentSummary) => void;
  /** Attache un artefact Workspace au chat pour en discuter. */
  onDiscussArtifact?: (art: WorkspaceArtifact) => void;
  /** Focus un artefact (ex. brouillon mail depuis le chat). */
  focusArtifactId?: string | null;
  focusNonce?: number;
  /** Ouvre Suivi → Tri mail (ex. après « trie mes mails »). */
  focusSuiviTriNonce?: number;
  /** Ouvre Suivi → Planification (pastille Plan en cours). */
  focusSuiviPlansNonce?: number;
  /** Après envoi mail : injecte l’échange dans le chat. */
  onMailExchange?: (ex: { userText: string; reply: string }) => void;
  projects?: ProjectsHook;
  scopeLabel?: string;
  /** Ouvre la page Atelier Pièces 3D (plein écran). */
  onOpenPartsPage?: () => void;
  /** Ouvre la page Éditeur Code (plein écran). */
  onOpenCodePage?: () => void;
};

const ART_FILTERS: { type: string; label: string }[] = [
  { type: "all", label: "Tous" },
  { type: "code", label: "Code" },
  { type: "texte", label: "Texte" },
  { type: "document", label: "Docs" },
  { type: "mail", label: "Mails" },
];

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
  const selected = items.find((r) => r.id === selectedId);
  const withPoids = items.filter((r) => typeof r.poids === "number").length;
  return (
    <div className="rel-page-list no-scrollbar">
      {withPoids > 0 ? (
        <p className="ws-empty-list" style={{ marginBottom: "0.75rem" }}>
          {withPoids} appartenances ∈ avec poids (triées du plus fort au plus
          faible) — ex. linkedin ∈ promo.
        </p>
      ) : null}
      {items.map((rel) => (
        <button
          key={rel.id}
          type="button"
          className="item-btn"
          aria-current={selectedId === rel.id}
          onClick={() => onSelect(rel.id)}
        >
          <span className="item-icon">
            {typeof rel.poids === "number" ? `×${rel.poids.toFixed(1)}` : "REL"}
          </span>
          <span className="item-meta">
            <span className="item-title od-clamp-2">{rel.title}</span>
            <span className="item-sub od-truncate">{rel.sub}</span>
          </span>
        </button>
      ))}
      {selected ? (
        <article className="rel-card">
          <h3>{selected.title}</h3>
          <p>{selected.desc}</p>
          {typeof selected.poids === "number" ? (
            <p>
              <strong>Poids :</strong> ×{selected.poids.toFixed(2)}
            </p>
          ) : null}
          <div className="rel-tags">
            {(selected.tags || []).map((t) => (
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
  onRemove,
  onSave,
}: {
  art: WorkspaceArtifact;
  onAskSindia?: (prompt: string) => void;
  onMailExchange?: (ex: { userText: string; reply: string }) => void;
  onMailSent?: () => void;
  onRemove?: () => void;
  onSave?: (art: WorkspaceArtifact, nextBody: string) => Promise<boolean> | boolean;
}) {
  const isInbox =
    art.source === "alert-mail" ||
    art.lang === "mail-in" ||
    art.source === "alert-slack";
  const isOutboundMail = art.kind === "mail" && !isInbox;
  const hitlPlan = isHitlPlanLang(art.lang)
    ? parseHitlPlanPayload(art.body)
    : null;
  const editable =
    !isInbox && !isInvoiceLang(art.lang) && !hitlPlan;
  const [text, setText] = useState(art.body);
  const [previewHtml, setPreviewHtml] = useState(false);
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  const areaRef = useRef<HTMLTextAreaElement>(null);
  const dirty = text !== art.body;

  useEffect(() => {
    setText(art.body);
    setStatus("");
    setSent(false);
    setPreviewHtml(false);
  }, [art.id, art.body]);

  useLayoutEffect(() => {
    if (!editable) return;
    const el = areaRef.current;
    if (!el) return;
    el.style.height = "0px";
    el.style.height = `${Math.max(el.scrollHeight, 160)}px`;
  }, [editable, text]);

  const invoiceMeta = isInvoiceLang(art.lang)
    ? parseInvoiceFence(art.body)
    : null;
  const invoiceMedia = invoiceMeta?.media || null;
  const badge =
    art.source === "alert-mail" || art.lang === "mail-in"
      ? "Mail reçu"
      : hitlPlan
        ? "Plan"
        : art.kind === "mail"
          ? "Brouillon"
          : art.source === "alert-slack"
            ? "Slack"
            : invoiceMedia
              ? "Facture"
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

  async function onSaveClick() {
    if (!onSave || !dirty || busy) return;
    setBusy(true);
    setStatus("Enregistrement…");
    try {
      const ok = await onSave(art, text);
      setStatus(ok ? "Enregistré" : "Échec enregistrement");
    } catch (e) {
      setStatus(e instanceof Error ? e.message : "Échec");
    } finally {
      setBusy(false);
    }
  }

  const canPreview =
    art.lang === "html" ||
    art.lang === "md" ||
    art.lang === "markdown" ||
    /\.html?$/i.test(art.title) ||
    /\.md$/i.test(art.title);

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
        <span className="bubble-code-actions ws-mail-actions">
          {canPreview ? (
            <button
              type="button"
              className="bubble-code-btn"
              onClick={() => setPreviewHtml((v) => !v)}
            >
              {previewHtml ? "Éditer" : "Aperçu"}
            </button>
          ) : null}
          {editable && onSave ? (
            <button
              type="button"
              className="bubble-code-btn bubble-code-btn-send"
              disabled={!dirty || busy || sent}
              onClick={() => void onSaveClick()}
            >
              Enregistrer
            </button>
          ) : null}
          {isOutboundMail ? (
            <>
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
            </>
          ) : hitlPlan ? null : (
            <button
              type="button"
              className="bubble-code-btn"
              onClick={() => void onCopy()}
            >
              Copier
            </button>
          )}
          {onRemove ? (
            <button
              type="button"
              className="bubble-code-btn ws-art-del-btn"
              title="Supprimer du Workspace"
              aria-label="Supprimer du Workspace"
              onClick={onRemove}
            >
              Supprimer
            </button>
          ) : null}
        </span>
      </div>
      {hitlPlan ? (
        <div className="ws-hitl-plan">
          <HitlPlanCard
            payload={hitlPlan}
            onDone={() => {
              setStatus("Décision enregistrée");
            }}
          />
        </div>
      ) : invoiceMedia ? (
        <div className="ws-invoice-preview">
          <div className="ws-invoice-meta">
            <a href={invoiceMedia} target="_blank" rel="noreferrer">
              Ouvrir le PDF
            </a>
            {invoiceMeta?.prestation ? (
              <span className="ws-invoice-prestation">
                Prestation : {invoiceMeta.prestation}
              </span>
            ) : null}
          </div>
          <PdfCanvas fileSrc={invoiceMedia} title={art.title} />
        </div>
      ) : previewHtml && canPreview ? (
        art.lang === "html" || /\.html?$/i.test(art.title) ? (
          <iframe
            className="ws-html-preview"
            title={art.title}
            sandbox=""
            srcDoc={text}
          />
        ) : (
          <div
            className="ws-md-preview"
            dangerouslySetInnerHTML={{
              __html: markdownToPreviewHtml(text || "(vide)"),
            }}
          />
        )
      ) : editable ? (
        <textarea
          ref={areaRef}
          className="bubble-code-edit bubble-doc-edit bubble-doc-mail ws-mail-edit"
          value={text}
          onChange={(e) => setText(e.target.value)}
          spellCheck={art.kind !== "code"}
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
  icon: "rel" | "doc" | "ws" | "suivi" | "projet";
}[] = [
  { id: "relation", label: "Relation", icon: "rel" },
  { id: "document", label: "Docs", icon: "doc" },
  { id: "workspace", label: "Workspace", icon: "ws" },
  { id: "suivi", label: "Suivi", icon: "suivi" },
  { id: "projet", label: "Projet", icon: "projet" },
];

function isInvoiceDocName(doc: { filename?: string; title?: string }): boolean {
  return /\b(?:FAC|AVOIR|BR)-\d{6}-/i.test(
    `${doc.filename || ""} ${doc.title || ""}`,
  );
}

function ProjectsPage({ projects }: { projects: ProjectsHook }) {
  const [name, setName] = useState("");
  const [kind, setKind] = useState<ProjectKind>("pro");
  const [description, setDescription] = useState("");
  const [rootPath, setRootPath] = useState("");
  const [stack, setStack] = useState("fullstack");

  async function onCreate(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    const out = await projects.addProject({
      name: name.trim(),
      kind,
      description: description.trim() || undefined,
      // Code : racine optionnelle (sinon dossier + document auto). Pro : jamais de chemin.
      root_path:
        kind === "code" && rootPath.trim() ? rootPath.trim() : undefined,
      stack: kind === "code" ? stack : undefined,
      activate: true,
    });
    if (out?.ok) {
      setName("");
      setDescription("");
      setRootPath("");
      setKind("pro");
    }
  }

  return (
    <div className="projet-page no-scrollbar">
      <div className="projet-toolbar">
        <button
          type="button"
          className="chip"
          aria-pressed={!projects.activeId}
          disabled={projects.busy}
          onClick={() => void projects.selectProject(null)}
        >
          Hors projet
        </button>
        {projects.active ? (
          <span className="projet-active-pill">
            Actif · {projects.active.name}
          </span>
        ) : (
          <span className="projet-active-pill dim">Historique de base</span>
        )}
      </div>

      {projects.error ? (
        <p className="ws-empty-list">{projects.error}</p>
      ) : null}

      <div className="projet-split">
        <section className="projet-col projet-col-list" aria-label="Liste des projets">
          <h3 className="projet-col-title">Projets</h3>
          {projects.projects.length === 0 ? (
            <p className="ws-empty-list">Aucun projet pour l’instant.</p>
          ) : (
            <ul className="projet-list">
              {projects.projects.map((pr) => (
                <li
                  key={pr.id}
                  className={`projet-card${pr.id === projects.activeId ? " is-active" : ""}`}
                >
                  <div className="projet-card-main">
                    <span className={`projet-kind kind-${pr.kind || "code"}`}>
                      {(pr.kind || "code") === "pro" ? "Pro" : "Code"}
                    </span>
                    <strong>{pr.name}</strong>
                    {pr.description ? (
                      <span className="projet-desc">{pr.description}</span>
                    ) : null}
                    {pr.root_path ? (
                      <span className="projet-path od-truncate">{pr.root_path}</span>
                    ) : null}
                  </div>
                  <div className="projet-card-actions">
                    {pr.id === projects.activeId ? (
                      <button
                        type="button"
                        className="bubble-code-btn"
                        disabled={projects.busy}
                        onClick={() => void projects.selectProject(null)}
                      >
                        Désélectionner
                      </button>
                    ) : (
                      <button
                        type="button"
                        className="bubble-code-btn bubble-code-btn-send"
                        disabled={projects.busy}
                        onClick={() => void projects.selectProject(pr.id)}
                      >
                        Activer
                      </button>
                    )}
                    <button
                      type="button"
                      className="bubble-code-btn ws-art-del-btn"
                      disabled={projects.busy}
                      onClick={() => void projects.removeProject(pr.id)}
                    >
                      Suppr.
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="projet-col projet-col-create" aria-label="Création de projet">
          <form className="projet-create" onSubmit={(e) => void onCreate(e)}>
            <h3>Nouveau projet</h3>
            <label>
              Nom
              <input
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="projet.demo, Client X…"
                required
              />
            </label>
            <label>
              Type
              <select
                value={kind}
                onChange={(e) => setKind(e.target.value as ProjectKind)}
              >
                <option value="pro">Pro (métier)</option>
                <option value="code">Code (repo)</option>
              </select>
            </label>
            <label>
              Description
              <input
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Optionnel"
              />
            </label>
            {kind === "code" ? (
              <>
                <label>
                  Racine (optionnel)
                  <input
                    value={rootPath}
                    onChange={(e) => setRootPath(e.target.value)}
                    placeholder="Vide = dossier + document créés automatiquement"
                  />
                </label>
                <p className="projet-hint">
                  Sans chemin :{" "}
                  <code>~/Documents/sindia-projects/…</code> + un document de
                  démarrage (seul contenu affiché dans l’éditeur).
                </p>
                <label>
                  Stack
                  <select
                    value={stack}
                    onChange={(e) => setStack(e.target.value)}
                  >
                    <option value="fullstack">fullstack</option>
                    <option value="python">python</option>
                    <option value="react">react</option>
                  </select>
                </label>
              </>
            ) : (
              <p className="projet-hint">
                Projet pro : pas de chemin disque — suivi métier uniquement.
              </p>
            )}
            <button
              type="submit"
              className="bubble-code-btn bubble-code-btn-send"
              disabled={projects.busy || !name.trim()}
            >
              Créer et activer
            </button>
          </form>
        </section>
      </div>
    </div>
  );
}

function NavIcon({
  kind,
}: {
  kind: "rel" | "doc" | "ws" | "suivi" | "projet";
}) {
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
  if (kind === "projet") {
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
        <path d="M4 8.5A2.5 2.5 0 0 1 6.5 6H10l2 2h5.5A2.5 2.5 0 0 1 20 10.5v7A2.5 2.5 0 0 1 17.5 20h-11A2.5 2.5 0 0 1 4 17.5v-9Z" />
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
  const [wsView, setWsView] = useState<WsView>("workspace");
  const [artFilter, setArtFilter] = useState("all");
  const [selectedRelId, setSelectedRelId] = useState<string | null>(null);
  const [selectedDocId, setSelectedDocId] = useState<string | null>(null);
  const [selectedArtId, setSelectedArtId] = useState<string | null>(null);
  const [relPage, setRelPage] = useState<RelPage>("list");
  const [suiviPage, setSuiviPage] = useState<SuiviPage>("relances");
  const [docModalOpen, setDocModalOpen] = useState(false);
  const isCodeProject = (p.projects?.active?.kind || "") === "code";
  const [docListExpanded, setDocListExpanded] = useState(false);
  const [artListExpanded, setArtListExpanded] = useState(false);
  const [pinnedArt, setPinnedArt] = useState<WorkspaceArtifact | null>(null);
  const [suiviRefreshKey, setSuiviRefreshKey] = useState(0);
  const [invoices, setInvoices] = useState<InvoiceSummary[]>([]);
  const [invoicePreview, setInvoicePreview] = useState<InvoiceSummary | null>(
    null,
  );
  const alerts = useChannelAlerts();
  const alertTone = alerts.tone;

  useEffect(() => {
    if (wsView !== "document") return;
    let cancelled = false;
    void (async () => {
      try {
        const res = await listInvoices();
        if (!cancelled && res.ok && res.data) setInvoices(res.data);
      } catch {
        if (!cancelled) setInvoices([]);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [wsView]);

  /**
   * Bibliothèque Docs : hors factures (FAC/AVOIR → section dédiée).
   * Préfère .md/.html : masque .source.xml s’il existe un frère non-XML.
   */
  const visibleDocs = useMemo(() => {
    const docs = p.documents.filter((d) => !isInvoiceDocName(d));
    const hasRenderable = docs.some((d) => !isStructuredSourceXml(d));
    if (!hasRenderable) return docs;
    return docs.filter((d) => !isStructuredSourceXml(d));
  }, [p.documents]);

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
    if (!art) {
      // Artefact masqué / supprimé : ne pas le ressusciter
      if (selectedArtId === p.focusArtifactId) setSelectedArtId(null);
      if (pinnedArt?.id === p.focusArtifactId) setPinnedArt(null);
      return;
    }
    setSelectedArtId(art.id);
    setArtFilter(art.kind === "mail" ? "mail" : "all");
    setArtListExpanded(false);
    setWsView("workspace");
  }, [p.focusNonce, p.focusArtifactId, p.artifacts, pinnedArt, selectedArtId]);

  // Si l’artefact sélectionné disparaît de la liste (suppression), vider la sélection
  useEffect(() => {
    if (!selectedArtId) return;
    const stillThere =
      p.artifacts.some((a) => a.id === selectedArtId) ||
      pinnedArt?.id === selectedArtId;
    if (!stillThere) {
      setSelectedArtId(null);
      if (pinnedArt && !p.artifacts.some((a) => a.id === pinnedArt.id)) {
        setPinnedArt(null);
      }
    }
  }, [p.artifacts, selectedArtId, pinnedArt]);

  useEffect(() => {
    if (!p.focusSuiviTriNonce) return;
    setSuiviPage("tri");
    setSuiviRefreshKey((k) => k + 1);
    setWsView("suivi");
  }, [p.focusSuiviTriNonce]);

  useEffect(() => {
    if (!p.focusSuiviPlansNonce) return;
    setSuiviPage("plans");
    setSuiviRefreshKey((k) => k + 1);
    setWsView("suivi");
  }, [p.focusSuiviPlansNonce]);

  function openChannelAlert(alert: ChannelAlert) {
    const chan = (alert.channel || "").toLowerCase();
    if (chan === "codeur") {
      const url =
        (alert.ref || "").trim() ||
        (alert.body.match(/https?:\/\/\S+/) || [])[0] ||
        "";
      if (url.startsWith("http")) {
        window.open(url, "_blank", "noopener,noreferrer");
      }
      setSuiviPage("codeur");
      setSuiviRefreshKey((k) => k + 1);
      setWsView("suivi");
      alerts.setOpen(false);
      void alerts.handleAckOne(alert.id);
      return;
    }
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

  const relationItems = useMemo(
    () =>
      buildRelationItems({
        pairs: p.mem.pairs,
        decls: p.mem.decls,
        subsets: p.mem.subsets,
        instances: p.mem.instances,
        setOps: p.mem.setOps,
        composes: p.mem.composes,
      }),
    [
      p.mem.pairs,
      p.mem.decls,
      p.mem.subsets,
      p.mem.instances,
      p.mem.setOps,
      p.mem.composes,
    ],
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
    wsView === "relation"
      ? "Relations"
      : wsView === "document"
        ? "Bibliothèque"
        : wsView === "projet"
          ? "Projets"
          : wsView === "suivi"
            ? "Suivi"
            : p.scopeLabel
              ? `Artefacts · ${p.scopeLabel}`
              : "Artefacts (hors projet)";

  const viewerPath =
    wsView === "relation"
      ? selectedRel?.path || "Graphe de relations"
      : wsView === "document"
        ? invoicePreview
          ? `factures/${invoicePreview.invoice_number}`
          : p.previewDoc
            ? `docs/${p.previewDoc.filename || p.previewDoc.id}`
            : "Sélectionnez un document"
        : wsView === "projet"
          ? p.scopeLabel
            ? `projet / ${p.scopeLabel}`
            : "projet / hors projet"
          : wsView === "suivi"
            ? suiviPage === "relances"
              ? "suivi / relances mail"
              : suiviPage === "tri"
                ? "suivi / tri mail"
                : suiviPage === "outils"
                  ? "suivi / demandes outils"
                  : suiviPage === "codeur"
                    ? "suivi / codeur texer"
                    : suiviPage === "jour"
                      ? "suivi / digest jour"
                      : "suivi / planification"
            : selectedArt
              ? `workspace/${selectedArt.lang}/${selectedArt.id.slice(0, 8)}`
              : p.scopeLabel
                ? `Workspace · ${p.scopeLabel}`
                : "Sélectionnez un artefact du projet";

  const viewerBadge =
    wsView === "relation"
      ? "Relation"
      : wsView === "document"
        ? p.previewDoc
          ? "Document"
          : null
        : wsView === "projet"
          ? p.projects?.active
            ? p.projects.active.kind === "pro"
              ? "Pro"
              : "Code"
            : "Base"
          : wsView === "suivi"
            ? suiviPage === "relances"
              ? "Relances"
              : suiviPage === "tri"
                ? "Tri mail"
                : suiviPage === "outils"
                  ? "Outils"
                  : suiviPage === "codeur"
                    ? "Codeur"
                    : suiviPage === "jour"
                      ? "Jour"
                      : "Plans"
            : selectedArt
              ? selectedArt.kind === "mail"
                ? "Mail"
                : selectedArt.kind === "code"
                  ? "Code"
                  : isInvoiceLang(selectedArt.lang)
                    ? "Facture"
                    : selectedArt.kind === "document"
                      ? "Document"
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
              <span className="logo-alert-badge" aria-hidden="true" />
            ) : null}
          </button>

          {alerts.open ? (
            <div
              className={`channel-alert-panel brand-alert-panel${alertTone ? ` tone-${alertTone}` : ""}`}
            >
              <div className="channel-alert-panel-head">
                <strong>Extérieur</strong>
                <span className="channel-alert-head-actions">
                  {alerts.notifyPermission !== "granted" &&
                  alerts.notifyPermission !== "unsupported" ? (
                    <button
                      type="button"
                      className="channel-alert-link"
                      title="Notifications même hors onglet (navigateur ouvert)"
                      onClick={() => void alerts.enableDesktopNotify()}
                    >
                      Activer notifs
                    </button>
                  ) : null}
                  <button
                    type="button"
                    className="channel-alert-link"
                    disabled={alerts.busy || alerts.unacked === 0}
                    onClick={() => void alerts.handleAckAll()}
                  >
                    Tout acquitter
                  </button>
                </span>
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
        <div className="ws-code-actions">
          {p.onOpenPartsPage ? (
            <button
              type="button"
              className="ws-code-launch"
              title="Ouvrir l’atelier Pièces 3D (CAD / scan)"
              onClick={() => p.onOpenPartsPage?.()}
            >
              <svg
                width="16"
                height="16"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.75"
                aria-hidden="true"
              >
                <path d="M12 3 20 7.5v9L12 21 4 16.5v-9L12 3Z" />
                <path d="M12 12 20 7.5M12 12v9M12 12 4 7.5" />
              </svg>
              Atelier 3D
            </button>
          ) : null}
          {isCodeProject && p.onOpenCodePage ? (
            <button
              type="button"
              className="ws-code-launch"
              title="Ouvrir la page Éditeur Code (+ console Python)"
              onClick={() => p.onOpenCodePage?.()}
            >
              <svg
                width="16"
                height="16"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.75"
                aria-hidden="true"
              >
                <path d="M8 8 4.5 12 8 16" />
                <path d="M16 8 19.5 12 16 16" />
                <path d="M13 6 11 18" />
              </svg>
              Éditeur
            </button>
          ) : null}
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
              onClick={() => {
                setInvoicePreview(null);
                setWsView(n.id);
              }}
            >
              <NavIcon kind={n.icon} />
              {n.label}
            </button>
          ))}
        </div>
      </nav>

      <div
        className={`ws-body${
          wsView === "projet"
            ? " ws-body-projet"
            : wsView === "relation" || wsView === "suivi" || slimRail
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
              aria-pressed={relPage === "validate"}
              title="À valider"
              aria-label="Relations à valider"
              onClick={() => setRelPage("validate")}
            >
              <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
                <path d="M9 11.5 11 13.5 15.5 9" />
                <rect x="4" y="4" width="16" height="16" rx="2" />
              </svg>
              <span>À valider</span>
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
              aria-pressed={suiviPage === "tri"}
              title="Tri mail"
              aria-label="Tri mail pub / utile"
              onClick={() => setSuiviPage("tri")}
            >
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
                <path d="M4 6h16M7 12h10M10 18h4" />
              </svg>
              <span>Tri mail</span>
            </button>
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
              aria-pressed={suiviPage === "codeur"}
              title="Codeur / Texer"
              aria-label="Suivi Codeur Texer"
              onClick={() => setSuiviPage("codeur")}
            >
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
                <path d="M8 7h8M8 12h5M8 17h8" />
                <rect x="4" y="4" width="16" height="16" rx="2" />
              </svg>
              <span>Codeur</span>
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
            <button
              type="button"
              className="rel-side-btn"
              aria-pressed={suiviPage === "jour"}
              title="Digest du jour"
              aria-label="Digest du jour"
              onClick={() => setSuiviPage("jour")}
            >
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
                <circle cx="12" cy="12" r="8" />
                <path d="M12 8v4l2.5 1.5" />
              </svg>
              <span>Jour</span>
            </button>
            <button
              type="button"
              className="rel-side-btn"
              aria-pressed={suiviPage === "outils"}
              title="Demandes d'outils"
              aria-label="Demandes d'outils"
              onClick={() => setSuiviPage("outils")}
            >
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
                <path d="M14.7 6.3a4 4 0 0 1 0 5.7l-1.4 1.4-5.7-5.7 1.4-1.4a4 4 0 0 1 5.7 0Z" />
                <path d="m12 12-7.5 7.5" />
                <path d="m16 8 2-2 2 2-2 2" />
              </svg>
              <span>Outils</span>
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
            {visibleDocs.map((doc) => {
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
                    setInvoicePreview(null);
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
            {invoices.map((inv) => (
              <button
                key={inv.id || inv.invoice_number}
                type="button"
                className="rel-side-btn"
                aria-pressed={
                  invoicePreview?.invoice_number === inv.invoice_number
                }
                title={inv.invoice_number}
                aria-label={inv.invoice_number}
                onClick={() => {
                  p.onClosePreview();
                  setSelectedDocId(null);
                  setInvoicePreview(inv);
                  setDocListExpanded(false);
                }}
              >
                <span className="rel-side-short">FAC</span>
              </button>
            ))}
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

        {wsView !== "relation" &&
        wsView !== "suivi" &&
        wsView !== "projet" &&
        !slimRail ? (
        <div className="ws-list-pane no-scrollbar">
          <div className="ws-list-head">
            <span className="ws-list-title">
              {listTitle}
              {wsView === "workspace" && p.scopeLabel ? (
                <span className="ws-scope-chip">{p.scopeLabel}</span>
              ) : null}
            </span>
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
            {wsView === "document" ? (
              <>
                <p className="ws-empty-list" style={{ marginBottom: "0.5rem" }}>
                  Docs = bibliothèque. Workspace = artefacts du projet actif.
                </p>
                {visibleDocs.length === 0 ? (
                  <p className="ws-empty-list">
                    Aucun document importé (hors factures).
                  </p>
                ) : (
                  visibleDocs.map((doc) => (
                    <div
                      key={doc.id}
                      className="item-row"
                      role="option"
                      aria-current={
                        selectedDocId === doc.id || p.previewDoc?.id === doc.id
                          ? "true"
                          : undefined
                      }
                    >
                      <button
                        type="button"
                        className="item-btn"
                        aria-current={
                          selectedDocId === doc.id ||
                          p.previewDoc?.id === doc.id
                        }
                        onClick={() => {
                          setInvoicePreview(null);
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
                            {[
                              formatBytes(doc.byte_size),
                              formatDateFr(doc.created_at),
                            ]
                              .filter(Boolean)
                              .join(" · ")}
                          </span>
                        </span>
                      </button>
                      {p.onDiscussDoc ? (
                        <button
                          type="button"
                          className="item-del"
                          title="Discuter de ce document dans le chat"
                          aria-label={`Discuter ${doc.title || doc.filename}`}
                          onClick={(e) => {
                            e.stopPropagation();
                            p.onDiscussDoc?.(doc);
                          }}
                        >
                          ✎
                        </button>
                      ) : null}
                      {p.onRemoveDoc ? (
                        <button
                          type="button"
                          className="item-del"
                          title="Supprimer le document"
                          aria-label={`Supprimer ${doc.title || doc.filename}`}
                          onClick={(e) => {
                            e.stopPropagation();
                            p.onRemoveDoc?.(doc.id);
                            if (selectedDocId === doc.id) {
                              setSelectedDocId(null);
                              setDocModalOpen(false);
                            }
                          }}
                        >
                          ×
                        </button>
                      ) : null}
                    </div>
                  ))
                )}
                <p
                  className="ws-empty-list"
                  style={{ marginTop: "1rem", marginBottom: "0.35rem" }}
                >
                  Factures ({invoices.length})
                </p>
                {invoices.length === 0 ? (
                  <p className="ws-empty-list">Aucune facture enregistrée.</p>
                ) : (
                  invoices.map((inv) => (
                    <div
                      key={inv.id || inv.invoice_number}
                      className="item-row"
                      role="option"
                      aria-current={
                        invoicePreview?.invoice_number === inv.invoice_number
                          ? "true"
                          : undefined
                      }
                    >
                      <button
                        type="button"
                        className="item-btn"
                        aria-current={
                          invoicePreview?.invoice_number === inv.invoice_number
                        }
                        onClick={() => {
                          p.onClosePreview();
                          setSelectedDocId(null);
                          setInvoicePreview(inv);
                          setDocListExpanded(false);
                        }}
                      >
                        <span className="item-icon">FAC</span>
                        <span className="item-meta">
                          <span className="item-title od-clamp-2">
                            {inv.invoice_number}
                            {inv.client_name ? ` — ${inv.client_name}` : ""}
                          </span>
                          <span className="item-sub od-truncate">
                            {[inv.status, inv.media_uri ? "PDF" : null]
                              .filter(Boolean)
                              .join(" · ")}
                          </span>
                        </span>
                      </button>
                    </div>
                  ))
                )}
              </>
            ) : null}

            {wsView === "workspace" ? (
              filteredArts.length === 0 ? (
                <p className="ws-empty-list">
                  Aucun artefact pour{" "}
                  {p.scopeLabel ? (
                    <strong>{p.scopeLabel}</strong>
                  ) : (
                    "ce projet"
                  )}
                  . Exports tableur, code et mails du chat s’affichent ici
                  (spécifique au projet — pas la bibliothèque Docs).
                </p>
              ) : (
                filteredArts.map((art) => (
                  <div
                    key={art.id}
                    className="item-row"
                    role="option"
                    aria-current={
                      (selectedArtId || selectedArt?.id) === art.id
                        ? "true"
                        : undefined
                    }
                  >
                    <button
                      type="button"
                      className="item-btn"
                      aria-current={
                        (selectedArtId || selectedArt?.id) === art.id
                      }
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
                    {p.onDiscussArtifact ? (
                      <button
                        type="button"
                        className="item-del item-discuss"
                        title="Discuter de cet artefact dans le chat"
                        aria-label={`Discuter ${art.title}`}
                        onClick={(e) => {
                          e.stopPropagation();
                          p.onDiscussArtifact?.(art);
                        }}
                      >
                        Discuter
                      </button>
                    ) : null}
                    {p.onRemoveArtifact ? (
                      <button
                        type="button"
                        className="item-del"
                        title="Supprimer du Workspace"
                        aria-label={`Supprimer ${art.title}`}
                        onClick={(e) => {
                          e.stopPropagation();
                          p.onRemoveArtifact?.(art.id);
                          if (selectedArtId === art.id) setSelectedArtId(null);
                          if (pinnedArt?.id === art.id) setPinnedArt(null);
                        }}
                      >
                        ×
                      </button>
                    ) : null}
                  </div>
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
                  : relPage === "validate"
                    ? "relations / à valider"
                    : "relations / graphe 3D"
                : viewerPath}
            </span>
            {wsView === "document" && p.previewDoc ? (
              <>
                {p.onDiscussDoc ? (
                  <button
                    type="button"
                    className="viewer-badge viewer-expand"
                    title="Discuter de ce document dans le chat"
                    onClick={() => {
                      if (!p.previewDoc) return;
                      p.onDiscussDoc?.({
                        id: p.previewDoc.id,
                        title: p.previewDoc.title,
                        filename: p.previewDoc.filename,
                      });
                    }}
                  >
                    Discuter
                  </button>
                ) : null}
                <button
                  type="button"
                  className="viewer-badge viewer-expand"
                  onClick={() => setDocModalOpen(true)}
                >
                  Agrandir
                </button>
              </>
            ) : wsView === "workspace" && selectedArt ? (
              p.onDiscussArtifact ? (
                <button
                  type="button"
                  className="viewer-badge viewer-expand"
                  title="Discuter de cet artefact dans le chat"
                  onClick={() => p.onDiscussArtifact?.(selectedArt)}
                >
                  Discuter
                </button>
              ) : null
            ) : wsView === "relation" ? (
              <span className="viewer-badge">
                {relPage === "list"
                  ? "Liste"
                  : relPage === "validate"
                    ? "À valider"
                    : "Graphe"}
              </span>
            ) : wsView === "suivi" ? (
              <span className="viewer-badge">
                {suiviPage === "relances"
                  ? "Relances"
                  : suiviPage === "tri"
                    ? "Tri mail"
                    : suiviPage === "codeur"
                      ? "Codeur"
                      : suiviPage === "outils"
                        ? "Outils"
                        : suiviPage === "jour"
                          ? "Jour"
                          : "Plans"}
              </span>
            ) : wsView === "projet" ? (
              <span className="viewer-badge">{viewerBadge || "Projet"}</span>
            ) : viewerBadge ? (
              <span className="viewer-badge">{viewerBadge}</span>
            ) : null}
          </div>
          <div className="viewer-content no-scrollbar">
            {wsView === "projet" ? (
              p.projects ? (
                <ProjectsPage projects={p.projects} />
              ) : (
                <div className="viewer-empty">
                  <strong>Projets indisponibles</strong>
                  <span>Rechargez l’application.</span>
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
              ) : relPage === "validate" ? (
                <div className="suivi-embed no-scrollbar">
                  <RelationsCandidates mem={p.mem} />
                </div>
              ) : (
                <RelationGraphPage mem={p.mem} />
              )
            ) : null}

            {wsView === "document" ? (
              invoicePreview ? (
                <div className="ws-invoice-preview">
                  <div className="ws-invoice-meta">
                    <strong>{invoicePreview.invoice_number}</strong>
                    {invoicePreview.media_uri ? (
                      <a
                        href={invoicePreview.media_uri}
                        target="_blank"
                        rel="noreferrer"
                      >
                        Ouvrir le PDF
                      </a>
                    ) : null}
                  </div>
                  {invoicePreview.media_uri ? (
                    <PdfCanvas
                      fileSrc={invoicePreview.media_uri}
                      title={invoicePreview.invoice_number}
                    />
                  ) : (
                    <div className="viewer-empty">
                      <strong>PDF indisponible</strong>
                      <span>Pas de media_uri pour cette facture.</span>
                    </div>
                  )}
                </div>
              ) : p.previewDoc ? (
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
                <StructuredTemplatesPanel onAskSindia={p.onAskSindia} />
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
                  onSave={
                    p.onSaveArtifact
                      ? async (art, nextBody) => {
                          const ok = await p.onSaveArtifact?.(art, nextBody);
                          if (ok) {
                            const newId = artifactContentKey(
                              art.lang || "text",
                              nextBody,
                            );
                            setSelectedArtId(newId);
                            if (pinnedArt?.id === art.id) {
                              setPinnedArt({
                                ...art,
                                id: newId,
                                body: nextBody,
                              });
                            }
                          }
                          return Boolean(ok);
                        }
                      : undefined
                  }
                  onRemove={
                    p.onRemoveArtifact
                      ? () => {
                          p.onRemoveArtifact?.(selectedArt.id);
                          setSelectedArtId(null);
                          if (pinnedArt?.id === selectedArt.id) {
                            setPinnedArt(null);
                          }
                        }
                      : undefined
                  }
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
                ) : suiviPage === "tri" ? (
                  <MailTriagePanel refreshKey={suiviRefreshKey} />
                ) : suiviPage === "codeur" ? (
                  <CodeurSuiviPanel refreshKey={suiviRefreshKey} />
                ) : suiviPage === "outils" ? (
                  <ToolRequestsPanel />
                ) : suiviPage === "jour" ? (
                  <DailyDigestPanel refreshKey={suiviRefreshKey} />
                ) : (
                  <WorldPlansPanel
                    onOpenPanel={(panel) => {
                      if (panel === "suivi_tri") {
                        setSuiviPage("tri");
                        setSuiviRefreshKey((k) => k + 1);
                        setWsView("suivi");
                      } else if (panel === "suivi_codeur") {
                        setSuiviPage("codeur");
                        setSuiviRefreshKey((k) => k + 1);
                        setWsView("suivi");
                      } else if (panel === "suivi_relances") {
                        setSuiviPage("relances");
                        setSuiviRefreshKey((k) => k + 1);
                        setWsView("suivi");
                      } else if (panel === "relation_validate") {
                        setRelPage("validate");
                        setWsView("relation");
                      }
                    }}
                  />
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
