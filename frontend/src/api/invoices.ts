import { DEFAULT_USER_ID } from "../lib/identity";
export type InvoiceSummary = {
  id: string;
  invoice_number: string;
  client_name?: string;
  total_ttc?: number;
  media_uri?: string;
  status?: string;
};

export type Prestation = {
  id: string;
  label: string;
  tjm?: number;
};

const PRESTATION_KEY = "sindia.invoice.prestation";

export async function listInvoices(userId = DEFAULT_USER_ID) {
  const q = new URLSearchParams({ user_id: userId });
  const res = await fetch(`/invoices?${q}`, { credentials: "include" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json() as Promise<{
    ok: boolean;
    data?: InvoiceSummary[];
    count?: number;
    error?: string;
  }>;
}

export async function listPrestations(userId = DEFAULT_USER_ID) {
  const q = new URLSearchParams({ user_id: userId });
  const res = await fetch(`/prestations?${q}`, { credentials: "include" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json() as Promise<{
    ok: boolean;
    data?: Prestation[];
    count?: number;
    source?: string;
    error?: string;
  }>;
}

export function loadPreferredPrestation(): string {
  try {
    return localStorage.getItem(PRESTATION_KEY) || "";
  } catch {
    return "";
  }
}

export function savePreferredPrestation(id: string) {
  try {
    if (id) localStorage.setItem(PRESTATION_KEY, id);
    else localStorage.removeItem(PRESTATION_KEY);
  } catch {
    /* ignore */
  }
}

/** Si message facture sans prestation, injecte `prestation: id`. */
export function withInvoicePrestation(text: string, prestationId: string): string {
  const t = (text || "").trim();
  const pid = (prestationId || "").trim();
  if (!t || !pid) return t;
  if (/\bprestation\s*[:=]/i.test(t)) return t;
  if (!/\b(?:facture|invoice|facturer)\b/i.test(t)) return t;
  if (
    !/\b(?:g[eé]n[eè]r|cr[eé]e|[eé]met|nouvelle|brouillon|pour)\b/i.test(t) &&
    !/\bfacture\s+pour\b/i.test(t)
  ) {
    return t;
  }
  return `${t} prestation: ${pid}`;
}
