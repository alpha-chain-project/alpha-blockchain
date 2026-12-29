// devices.js — paired ALPHA Node Agents (PC/Mac monitoring + control)
// Agent list stays on the phone. Tokens are secrets — never leave device.
import AsyncStorage from "@react-native-async-storage/async-storage";

const KEY = "alpha_agents";

export async function loadAgents() {
  try {
    const raw = await AsyncStorage.getItem(KEY);
    const list = raw ? JSON.parse(raw) : [];
    return Array.isArray(list) ? list : [];
  } catch (e) { return []; }
}

async function save(list) {
  await AsyncStorage.setItem(KEY, JSON.stringify(list));
}

export async function addAgent(name, baseUrl, token) {
  const list = await loadAgents();
  const id = "a" + Date.now().toString(36);
  const agent = {
    id, name: name || baseUrl, baseUrl: baseUrl.replace(/\/+$/, ""), token,
    addedAt: Date.now(),
  };
  list.push(agent);
  await save(list);
  return agent;
}

export async function removeAgent(id) {
  const list = (await loadAgents()).filter((a) => a.id !== id);
  await save(list);
}

async function req(agent, path, opts) {
  const ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
  const timer = ctrl ? setTimeout(() => ctrl.abort(), 15000) : null;
  let r;
  try {
    r = await fetch(agent.baseUrl + path, {
      ...opts,
      signal: ctrl ? ctrl.signal : undefined,
      headers: {
        "Authorization": "Bearer " + agent.token,
        "Content-Type": "application/json",
        ...(opts && opts.headers ? opts.headers : {}),
      },
    });
  } catch (e) {
    throw new Error(e && e.name === "AbortError" ? "agent sync timed out" : (e.message || "agent unreachable"));
  } finally {
    if (timer) clearTimeout(timer);
  }
  const text = await r.text();
  let j;
  try { j = JSON.parse(text); } catch (e) { throw new Error("bad response"); }
  if (!r.ok) throw new Error(j.error || ("http " + r.status));
  return j;
}

export function parsePairPayload(raw) {
  const text = String(raw || "").trim();
  if (!text) throw new Error("empty QR");
  if (text.startsWith("{")) {
    const j = JSON.parse(text);
    if (!j.url || !j.code) throw new Error("QR is not an ALPHA agent code");
    return { name: j.name || "", url: String(j.url).replace(/\/+$/, ""), code: String(j.code) };
  }
  if (text.startsWith("alpha-agent://") || text.startsWith("alphawallet://")) {
    const q = text.split("?")[1] || "";
    const p = {};
    q.split("&").forEach((part) => {
      const [k, v] = part.split("=");
      if (k) p[decodeURIComponent(k)] = decodeURIComponent(v || "");
    });
    if (!p.url || !p.code) throw new Error("QR is not an ALPHA agent code");
    return { name: p.name || "", url: String(p.url).replace(/\/+$/, ""), code: p.code };
  }
  throw new Error("QR is not an ALPHA agent code");
}

async function fetchJson(url, opts, timeoutMs) {
  const ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
  const timer = ctrl ? setTimeout(() => ctrl.abort(), timeoutMs) : null;
  let r;
  try {
    r = await fetch(url, { ...opts, signal: ctrl ? ctrl.signal : undefined });
  } catch (e) {
    throw new Error(e && e.name === "AbortError" ? "agent timed out" : (e.message || "agent unreachable"));
  } finally {
    if (timer) clearTimeout(timer);
  }
  const text = await r.text();
  let j;
  try { j = JSON.parse(text); } catch (e) { throw new Error("bad response from agent"); }
  if (!r.ok) throw new Error(j.error || ("http " + r.status));
  return j;
}

export async function probeAgent(baseUrl) {
  return fetchJson(baseUrl.replace(/\/+$/, "") + "/api/agent/info", { method: "GET" }, 8000);
}

export async function pairWithCode(baseUrl, code) {
  const url = baseUrl.replace(/\/+$/, "") + "/api/agent/pair-code";
  const ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
  const timer = ctrl ? setTimeout(() => ctrl.abort(), 20000) : null;
  let r;
  try {
    r = await fetch(url, {
      method: "POST",
      signal: ctrl ? ctrl.signal : undefined,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code: String(code || "").trim() }),
    });
  } catch (e) {
    throw new Error(e && e.name === "AbortError" ? "pairing timed out" : (e.message || "agent unreachable"));
  } finally {
    if (timer) clearTimeout(timer);
  }
  const text = await r.text();
  let j;
  try { j = JSON.parse(text); } catch (e) { throw new Error("bad response"); }
  if (!r.ok) throw new Error(j.error || ("http " + r.status));
  if (!j.token) throw new Error("pair failed");
  return j;
}

export const agentApi = {
  info:   (a)        => req(a, "/api/agent/info"),
  status: (a)        => req(a, "/api/agent/status"),
  control:(a, module, action) =>
    req(a, "/api/agent/control", {
      method: "POST",
      body: JSON.stringify({ module, action }),
    }),
};
