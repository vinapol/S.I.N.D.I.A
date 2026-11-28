import { useEffect, useRef, useState } from "react";
import * as pdfjs from "pdfjs-dist";
import pdfWorkerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";

pdfjs.GlobalWorkerOptions.workerSrc = pdfWorkerUrl;

type Props = {
  fileSrc: string;
  title?: string;
};

async function loadPdfBytes(fileSrc: string): Promise<Uint8Array> {
  const res = await fetch(fileSrc, { credentials: "include" });
  if (res.status === 401) {
    throw new Error("non authentifié — reconnecte-toi");
  }
  if (!res.ok) {
    throw new Error(`HTTP ${res.status}`);
  }
  const buf = await res.arrayBuffer();
  const data = new Uint8Array(buf.slice(0));
  const head = new TextDecoder("latin1").decode(data.slice(0, 5));
  if (head !== "%PDF-") {
    throw new Error("Réponse non-PDF (en-tête invalide)");
  }
  const tail = new TextDecoder("latin1").decode(data.slice(-64));
  if (!tail.includes("%%EOF") && !tail.includes("startxref")) {
    throw new Error(
      "PDF incomplet ou corrompu sur le disque (pas de %%EOF) — réimportez le fichier",
    );
  }
  return data;
}

export function PdfCanvas({ fileSrc, title }: Props) {
  const hostRef = useRef<HTMLDivElement>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(true);
  const [pages, setPages] = useState(0);

  useEffect(() => {
    let cancelled = false;
    let loadingTask: pdfjs.PDFDocumentLoadingTask | null = null;

    async function render() {
      setBusy(true);
      setError(null);
      setPages(0);
      const host = hostRef.current;
      if (!host) return;
      host.replaceChildren();

      try {
        const data = await loadPdfBytes(fileSrc);
        if (cancelled) return;

        loadingTask = pdfjs.getDocument({ data });
        const pdf = await loadingTask.promise;
        if (cancelled) {
          await pdf.destroy();
          return;
        }
        setPages(pdf.numPages);

        const maxW = Math.max(280, host.clientWidth || 640);

        for (let n = 1; n <= pdf.numPages; n += 1) {
          if (cancelled) break;
          const page = await pdf.getPage(n);
          const base = page.getViewport({ scale: 1 });
          const scale = Math.min(2, maxW / base.width);
          const viewport = page.getViewport({ scale });

          const canvas = document.createElement("canvas");
          canvas.className = "pdf-page";
          canvas.width = Math.floor(viewport.width);
          canvas.height = Math.floor(viewport.height);
          canvas.setAttribute("aria-label", `Page ${n}`);

          const ctx = canvas.getContext("2d");
          if (!ctx) throw new Error("Canvas 2D indisponible");

          host.appendChild(canvas);
          await page.render({ canvasContext: ctx, viewport }).promise;
          page.cleanup();
        }

        await pdf.destroy();
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : String(err));
        }
      } finally {
        if (!cancelled) setBusy(false);
      }
    }

    void render();
    return () => {
      cancelled = true;
      void loadingTask?.destroy();
    };
  }, [fileSrc]);

  return (
    <div className="doc-pdf-wrap">
      <div className="pdf-toolbar">
        <span className="pdf-toolbar-title od-truncate">
          {title || "PDF"}
          {pages > 0 ? ` · ${pages} p.` : ""}
        </span>
        <a href={fileSrc} target="_blank" rel="noreferrer" className="pdf-open">
          Ouvrir
        </a>
      </div>
      {busy ? <p className="pdf-status">Chargement du PDF…</p> : null}
      {error ? (
        <div className="doc-fallback">
          <p>Impossible d’afficher le PDF ({error}).</p>
          <a href={fileSrc} target="_blank" rel="noreferrer">
            Ouvrir dans un onglet
          </a>
        </div>
      ) : null}
      <div
        ref={hostRef}
        className="pdf-pages no-scrollbar"
        aria-busy={busy}
        aria-label="Pages PDF"
      />
    </div>
  );
}
