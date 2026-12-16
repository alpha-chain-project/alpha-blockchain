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
  const r = await fetch(agent.baseUrl + path, {
    ...opts,
    headers: {
      "Authorization": "Bearer " + agent.token,
      "Content-Type": "application/json",
      ...(opts && opts.headers ? opts.headers : {}),
    },
  });
  const text = await r.text();
  let j;
  try { j = JSON.parse(text); } catch (e) { throw new Error("bad response"); }
  if (!r.ok) throw new Error(j.error || ("http " + r.status));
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
