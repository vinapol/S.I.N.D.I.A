// Formate un ISO en heure locale « HH:MM:SS » ; '—' si absent/invalide.
export function heure(iso: string | null): string {
  if (!iso) return '—';
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? '—'
    : d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

// Formate un ISO en date-heure locale courte « 12/03 14:05 » ; '—' si absent/invalide.
export function dateFR(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleString([], {
    day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit',
  });
}

// Confiance (0-1) en pourcentage affichable ; '—' si absente.
export function confiancePct(confiance: number | null | undefined): string {
  return typeof confiance === 'number' ? `${Math.round(confiance * 100)} %` : '—';
}
