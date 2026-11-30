import type { KeyboardEvent, MouseEvent } from "react";
import type { DocumentDetail } from "../../api/documents";
import {
  isDocx,
  isHtml,
  isImage,
  isMarkdown,
  isPdf,
  isPptx,
  isStructuredSourceXml,
  isXml,
} from "../../utils/docKind";
import {
  markdownToPreviewHtml,
  structuredXmlToPreviewHtml,
} from "../../utils/docRender";
import { PdfCanvas } from "./PdfCanvas";
import "./DocPreview.css";

type Props = {
  doc: DocumentDetail;
  fileSrc: string;
  /** Mode grand (modal) */
  large?: boolean;
  /** Clic sur l’aperçu → agrandir */
  onExpand?: () => void;
};

function DownloadLink({
  fileSrc,
  filename,
  label,
}: {
  fileSrc: string;
  filename?: string;
  label: string;
}) {
  return (
    <a
      href={fileSrc}
      download={filename || true}
      target="_blank"
      rel="noreferrer"
      className="doc-fallback-link"
    >
      {label}
    </a>
  );
}

export function DocPreview({ doc, fileSrc, large = false, onExpand }: Props) {
  const text = doc.text || "";

  const body = (() => {
    if (isPdf(doc)) {
      return <PdfCanvas fileSrc={fileSrc} title={doc.title || doc.filename} />;
    }
    if (isImage(doc)) {
      return (
        <div className="doc-image-wrap">
          <img src={fileSrc} alt={doc.title} />
        </div>
      );
    }
    // Avant HTML/XML : les MIME Open XML contiennent « xml » et ne sont pas prévisualisables.
    if (isPptx(doc)) {
      return (
        <div className="doc-fallback doc-fallback-pptx">
          <p className="doc-fallback-title">Présentation PowerPoint</p>
          <p>
            Aperçu natif non disponible pour les fichiers{" "}
            <code>.pptx</code> / <code>.ppt</code>. Téléchargez le fichier pour
            l’ouvrir dans PowerPoint ou un lecteur compatible.
          </p>
          <DownloadLink
            fileSrc={fileSrc}
            filename={doc.filename}
            label="Télécharger la présentation"
          />
        </div>
      );
    }
    if (isDocx(doc)) {
      return (
        <div className="doc-fallback doc-fallback-docx">
          <p className="doc-fallback-title">Document Word</p>
          <p>
            Aperçu natif non disponible pour les fichiers{" "}
            <code>.docx</code> / <code>.doc</code>. Téléchargez le fichier pour
            l’ouvrir dans Word ou un lecteur compatible.
          </p>
          <DownloadLink
            fileSrc={fileSrc}
            filename={doc.filename}
            label="Télécharger le document"
          />
        </div>
      );
    }
    if (isHtml(doc)) {
      return (
        <iframe
          className="doc-frame doc-html-frame"
          title={doc.title || doc.filename}
          sandbox=""
          srcDoc={text || "<p>(vide)</p>"}
        />
      );
    }
    if (isMarkdown(doc)) {
      return (
        <div
          className="doc-rich"
          dangerouslySetInnerHTML={{
            __html: markdownToPreviewHtml(text || "(vide)"),
          }}
        />
      );
    }
    if (isXml(doc)) {
      return (
        <div className="doc-rich-wrap">
          {isStructuredSourceXml(doc) ? (
            <p className="doc-rich-note">
              Source XML — aperçu structuré. Préfère le fichier{" "}
              <code>.md</code> / <code>.html</code> s’il est dans la liste.
            </p>
          ) : null}
          <div
            className="doc-rich"
            dangerouslySetInnerHTML={{
              __html: structuredXmlToPreviewHtml(text || ""),
            }}
          />
        </div>
      );
    }
    if (text) {
      return <pre className="doc-text">{text}</pre>;
    }
    return (
      <div className="doc-fallback">
        <p>Aperçu natif non disponible pour ce type.</p>
        <DownloadLink
          fileSrc={fileSrc}
          filename={doc.filename}
          label="Télécharger / ouvrir le fichier original"
        />
      </div>
    );
  })();

  if (large || !onExpand) {
    return (
      <div className={`doc-preview-root${large ? " is-large" : ""}`}>{body}</div>
    );
  }

  function handleClick(e: MouseEvent<HTMLDivElement>) {
    const t = e.target as HTMLElement;
    if (t.closest("a, button, input, textarea")) return;
    onExpand?.();
  }

  function onKey(e: KeyboardEvent<HTMLDivElement>) {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      onExpand?.();
    }
  }

  return (
    <div
      className="doc-preview-root doc-preview-hit"
      role="button"
      tabIndex={0}
      title="Afficher en grand"
      aria-label="Afficher le document en grand"
      onClick={handleClick}
      onKeyDown={onKey}
    >
      {body}
      <span className="doc-preview-hint">Cliquer pour agrandir</span>
    </div>
  );
}
