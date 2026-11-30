import { useEffect, useState } from "react";
import { fetchStructuredTemplates } from "../../api/assist";

type Props = {
  onAskSindia?: (prompt: string) => void;
};

/** Types pour lesquels la recherche web apporte vraiment de la valeur. */
const RESEARCH_DOC_TYPES = new Set(["brief", "report", "presentation"]);

function createPrompt(type: string, label: string): string {
  return `Crée un document structuré de type « ${type} » (${label}) avec un titre clair et des sections complètes.`;
}

function researchPrompt(type: string, label: string): string {
  return (
    `research_and_document : recherche sur le web puis crée un document structuré ` +
    `de type « ${type} » (${label}) avec sources citées.\nSujet : `
  );
}

export function StructuredTemplatesPanel({ onAskSindia }: Props) {
  const [types, setTypes] = useState<string[]>([]);
  const [catalog, setCatalog] = useState<
    Record<string, { label: string; required_sections: string[] }>
  >({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setBusy(true);
    void fetchStructuredTemplates()
      .then((res) => {
        if (cancelled) return;
        if (res.error) setError(res.error);
        setTypes(res.types || Object.keys(res.catalog || {}));
        setCatalog(res.catalog || {});
      })
      .catch((e) => {
        if (!cancelled) {
          setError(e instanceof Error ? e.message : "Erreur templates");
        }
      })
      .finally(() => {
        if (!cancelled) setBusy(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <div className="structured-templates">
      <header className="structured-templates-head">
        <strong>Documents structurés</strong>
        <p>
          Demande à S.I.N.D.I.A. de générer un XML → Markdown / HTML. Les types
          marqués « recherche web » peuvent enchaîner search → sources →
          document.
        </p>
      </header>
      {error ? <p className="daily-digest-error">{error}</p> : null}
      {busy && !types.length ? (
        <p className="daily-digest-empty">Chargement des modèles…</p>
      ) : (
        <ul className="structured-templates-list">
          {types.map((t) => {
            const meta = catalog[t];
            const label = meta?.label || t;
            const withResearch = RESEARCH_DOC_TYPES.has(t);
            return (
              <li key={t}>
                <div
                  className={
                    withResearch
                      ? "structured-templates-item structured-templates-item-research"
                      : "structured-templates-item"
                  }
                >
                  <div>
                    <strong>{label}</strong>
                    <span className="structured-templates-type">{t}</span>
                    {meta?.required_sections?.length ? (
                      <span className="structured-templates-secs">
                        {meta.required_sections.join(" · ")}
                      </span>
                    ) : null}
                    {withResearch ? (
                      <span className="structured-templates-research-badge">
                        Recherche web
                      </span>
                    ) : null}
                  </div>
                  {onAskSindia ? (
                    <div className="structured-templates-actions">
                      <button
                        type="button"
                        className="bubble-code-btn bubble-code-btn-send"
                        onClick={() => onAskSindia(createPrompt(t, label))}
                      >
                        Créer
                      </button>
                      {withResearch ? (
                        <button
                          type="button"
                          className="bubble-code-btn"
                          title="Préremplit le chat avec research_and_document"
                          onClick={() => onAskSindia(researchPrompt(t, label))}
                        >
                          Créer avec recherche
                        </button>
                      ) : null}
                    </div>
                  ) : null}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
