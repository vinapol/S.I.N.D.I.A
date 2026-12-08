import { useState } from "react";

/** Onglet IDE — aperçu statique du dist/, pas de serveur de dev. */
export function IdePanel() {
  const [slug, setSlug] = useState("");
  const [error, setError] = useState("");

  function openPreview() {
    const safe = slug.trim().toLowerCase();
    if (!/^[a-z0-9][a-z0-9_-]{0,62}$/.test(safe)) {
      setError("slug invalide");
      return;
    }
    setError("");
    // Même origine : le cookie de session part avec la navigation.
    // La réponse CSP `sandbox` (sans allow-same-origin) isole ensuite la page.
    const url = `/ide/preview/${encodeURIComponent(safe)}/`;
    window.open(url, "_blank", "noopener,noreferrer");
  }

  return (
    <div>
      <p className="sys-section-title">IDE</p>
      <p style={{ color: "var(--text-dim)", fontSize: 13 }}>
        Build statique servi en lecture seule. Aucun serveur de dev exposé.
      </p>
      <div className="sys-row">
        <input
          aria-label="Slug workspace"
          value={slug}
          placeholder="slug du workspace"
          onChange={(e) => setSlug(e.target.value)}
          style={{
            flex: 1,
            font: "inherit",
            fontSize: 13,
            padding: "6px 8px",
            borderRadius: 6,
            border: "1px solid var(--line)",
            background: "transparent",
            color: "var(--text)",
          }}
        />
        <button
          type="button"
          onClick={openPreview}
          style={{
            font: "inherit",
            fontSize: 13,
            padding: "6px 10px",
            borderRadius: 6,
            border: "1px solid var(--line)",
            background: "transparent",
            color: "var(--text)",
            cursor: "pointer",
          }}
        >
          Aperçu
        </button>
      </div>
      {error ? (
        <p style={{ color: "var(--danger)", fontSize: 12 }}>{error}</p>
      ) : null}
    </div>
  );
}
