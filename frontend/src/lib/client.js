import { supabase } from "./supabase";

// Single authed fetch wrapper. Every data/API call to the backend goes through
// here. Supabase is used only to obtain the session token — never for data.
//
// VITE_API_URL points at the backend origin in prod (frontend and backend are
// separate deployments); left unset it defaults to a relative path, which
// works for local dev via the Vite proxy in vite.config.js.
const API_BASE = import.meta.env.VITE_API_URL || "";

async function authHeaders() {
  const { data } = await supabase.auth.getSession();
  return {
    "Content-Type": "application/json",
    Authorization: `Bearer ${data.session?.access_token}`,
  };
}

export async function apiGet(path) {
  const res = await fetch(`${API_BASE}/api${path}`, { headers: await authHeaders() });
  return handle(res);
}

export async function apiSend(path, method, body) {
  const res = await fetch(`${API_BASE}/api${path}`, {
    method,
    headers: await authHeaders(),
    body: body ? JSON.stringify(body) : undefined,
  });
  return handle(res);
}

async function handle(res) {
  if (!res.ok) {
    const detail = await res.json().catch(() => ({}));
    throw new Error(detail.detail || `Request failed (${res.status})`);
  }
  return res.json();
}
