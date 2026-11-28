import { DEFAULT_USER_ID } from "../lib/identity";
export type InvoiceSummary = {
  id: string;
  invoice_number: string;
  client_name?: string;
  total_ttc?: number;
  media_uri?: string;
  status?: string;
};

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
