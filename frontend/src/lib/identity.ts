/** Identité runtime — aucun profil personnel en dur. */
export const DEFAULT_USER_ID =
  (import.meta.env.VITE_DEFAULT_USER_ID as string | undefined)?.trim() ||
  "default";

/** Provenance projet optionnelle (filtre Mémoire) — ex. moise.pro en local. */
export const PROJECT_PROVENANCE =
  (import.meta.env.VITE_PROJECT_PROVENANCE as string | undefined)?.trim() || "";
