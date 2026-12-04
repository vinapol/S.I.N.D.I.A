import { useEffect, useState } from "react";

/** Abonnement `matchMedia` — SSR-safe (false tant que `window` absent). */
export function useMediaQuery(query: string): boolean {
  const [matches, setMatches] = useState(() => {
    if (typeof window === "undefined") return false;
    return window.matchMedia(query).matches;
  });

  useEffect(() => {
    const mql = window.matchMedia(query);
    const onChange = () => setMatches(mql.matches);
    onChange();
    mql.addEventListener("change", onChange);
    return () => mql.removeEventListener("change", onChange);
  }, [query]);

  return matches;
}

/** Shell téléphone : une seule colonne utile (≤720px). */
export function useIsMobileShell(): boolean {
  return useMediaQuery("(max-width: 720px)");
}
