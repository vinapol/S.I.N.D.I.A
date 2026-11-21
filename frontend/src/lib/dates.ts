// Formate un ISO en date-heure locale courte « 12/03 14:05 » ; '—' si absent/invalide.
export function formatDateFr(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleString([], {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

// Confiance (0-1) en pourcentage affichable ; '—' si absente.
export function confiancePct(confiance: number | null | undefined): string {
  return typeof confiance === "number" ? `${Math.round(confiance * 100)} %` : "—";
}
