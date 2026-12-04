import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type MouseEvent,
} from "react";
import {
  previewDocument,
  type DocumentDetail,
  type PptxSlidePreview,
} from "../../api/documents";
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

function PptxPreview({
  doc,
  fileSrc,
  large = false,
}: {
  doc: DocumentDetail;
  fileSrc: string;
  large?: boolean;
}) {
  const [slides, setSlides] = useState<PptxSlidePreview[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [current, setCurrent] = useState(0);
  const stageRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    setCurrent(0);
    previewDocument(doc.id)
      .then((res) => {
        if (cancelled) return;
        if (!res.ok || !res.slides?.length) {
          setError(res.error || "Aperçu slides indisponible");
          setSlides(null);
        } else {
          setSlides(res.slides);
        }
      })
      .catch((e) => {
        if (!cancelled) {
          setError(e instanceof Error ? e.message : "Échec aperçu");
          setSlides(null);
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [doc.id]);

  const total = slides?.length ?? 0;
  const go = useCallback(
    (dir: -1 | 1) => {
      if (!total) return;
      setCurrent((i) => (i + dir + total) % total);
    },
    [total],
  );

  useEffect(() => {
    const el = stageRef.current;
    if (!el) return;
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (e.key === "ArrowRight" || e.key === "PageDown") {
        e.preventDefault();
        go(1);
      } else if (e.key === "ArrowLeft" || e.key === "PageUp") {
        e.preventDefault();
        go(-1);
      } else if (e.key === "Home") {
        e.preventDefault();
        setCurrent(0);
      } else if (e.key === "End" && total) {
        e.preventDefault();
        setCurrent(total - 1);
      }
    };
    el.addEventListener("keydown", onKey);
    return () => el.removeEventListener("keydown", onKey);
  }, [go, total]);

  const slide = slides?.[current] ?? null;
  // Diapo de titre : 1re slide avec peu de texte (sous-titre seul)
  const isTitle =
    slide != null &&
    current === 0 &&
    (slide.bullets?.length ?? 0) <= 1;

  return (
    <div
      className={`doc-pptx-preview${large ? " doc-pptx-preview--large" : ""}`}
    >
      <div className="doc-pptx-toolbar">
        <span className="doc-pptx-label">Diaporama</span>
        <div className="doc-pptx-toolbar-actions">
          {slides ? (
            <span className="doc-pptx-counter">
              {current + 1} / {slides.length}
            </span>
          ) : null}
          <DownloadLink
            fileSrc={fileSrc}
            filename={doc.filename}
            label="Télécharger .pptx"
          />
        </div>
      </div>
      {loading ? <p className="doc-pptx-status">Chargement des diapos…</p> : null}
      {error ? (
        <div className="doc-fallback doc-fallback-pptx">
          <p className="doc-fallback-title">Aperçu limité</p>
          <p>{error}</p>
          <DownloadLink
            fileSrc={fileSrc}
            filename={doc.filename}
            label="Télécharger la présentation"
          />
        </div>
      ) : null}
      {slides && slide ? (
        <>
          <div
            className="doc-pptx-stage-wrap"
            ref={stageRef}
            tabIndex={0}
            role="region"
            aria-label="Aperçu diaporama"
          >
            <button
              type="button"
              className="doc-pptx-nav doc-pptx-nav--prev"
              aria-label="Diapo précédente"
              onClick={() => go(-1)}
              disabled={total <= 1}
            >
              ‹
            </button>
            <article
              className={`doc-pptx-stage${isTitle ? " doc-pptx-stage--title" : ""}${
                current % 2 === 1 ? " doc-pptx-stage--alt" : ""
              }`}
              aria-live="polite"
            >
              <div className="doc-pptx-stage-accent" aria-hidden />
              <div className="doc-pptx-stage-panel" aria-hidden />
              <div className="doc-pptx-stage-body">
                {isTitle ? (
                  <>
                    <p className="doc-pptx-kicker">Présentation</p>
                    <h2 className="doc-pptx-stage-title">{slide.title}</h2>
                    <p className="doc-pptx-stage-meta">
                      {slide.bullets?.[0]?.trim() || "SINDIA"}
                    </p>
                  </>
                ) : (
                  <>
                    <header className="doc-pptx-stage-header">
                      <span className="doc-pptx-idx">{slide.index}</span>
                      <h2 className="doc-pptx-stage-title">{slide.title}</h2>
                    </header>
                    {slide.bullets?.length ? (
                      <ul className="doc-pptx-stage-bullets">
                        {slide.bullets.map((b, i) => (
                          <li key={`${slide.index}-${i}`}>
                            <span className="doc-pptx-bullet-mark" aria-hidden />
                            <span>{b}</span>
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p className="doc-pptx-empty">Diapo sans contenu</p>
                    )}
                  </>
                )}
              </div>
            </article>
            <button
              type="button"
              className="doc-pptx-nav doc-pptx-nav--next"
              aria-label="Diapo suivante"
              onClick={() => go(1)}
              disabled={total <= 1}
            >
              ›
            </button>
          </div>
          <div className="doc-pptx-dots" role="tablist" aria-label="Diapos">
            {slides.map((s, i) => (
              <button
                key={s.index}
                type="button"
                role="tab"
                aria-selected={i === current}
                aria-label={`Diapo ${i + 1}`}
                className={`doc-pptx-dot${i === current ? " is-active" : ""}`}
                onClick={() => setCurrent(i)}
              />
            ))}
          </div>
          <div className="doc-pptx-thumbs" aria-hidden={false}>
            {slides.map((s, i) => (
              <button
                key={`thumb-${s.index}`}
                type="button"
                className={`doc-pptx-thumb${i === current ? " is-active" : ""}${
                  i === 0 && !s.bullets?.length ? " doc-pptx-thumb--title" : ""
                }`}
                onClick={() => setCurrent(i)}
                title={s.title}
              >
                <span className="doc-pptx-thumb-idx">{s.index}</span>
                <span className="doc-pptx-thumb-title">{s.title}</span>
              </button>
            ))}
          </div>
        </>
      ) : null}
    </div>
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
      return <PptxPreview doc={doc} fileSrc={fileSrc} large={large} />;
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
