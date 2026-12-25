"use client";

import React, { useState } from "react";
import { Check, Copy, LogOut, Save, ShieldCheck, Terminal } from "lucide-react";
import { API_BASE, api, parseApiErrorMessage } from "@/lib/api";
import { useAuth } from "@/components/AuthContext";

const ALLERGENS = ["peanut", "dairy", "gluten", "soy", "egg", "shellfish", "tree_nut"];
const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
const DIETS = [
  { value: "veg", label: "Vegetarian" },
  { value: "jain", label: "Jain (veg + jain_friendly)" },
  { value: "eggetarian", label: "Eggetarian" },
  { value: "nonveg", label: "Non-Vegetarian" },
];

type ProfileDraft = {
  userId?: string;
  name?: string;
  city?: string;
  address?: string;
  diet?: string;
  allergens?: string[];
  default_budget?: number;
};

export default function ProfilePage() {
  const { user, token, login, signup, loginDemo, createGuestSession, logout, refreshUser, showToast } = useAuth();

  // Profile editor state (dirty overrides reset automatically when user.id changes)
  const [rawDraft, setRawDraft] = useState<ProfileDraft>({});
  const draft = rawDraft.userId === user?.id ? rawDraft : { userId: user?.id };
  const name = draft.name ?? user?.name ?? "";
  const city = draft.city ?? user?.city ?? "Bengaluru";
  const address = draft.address ?? user?.address ?? "";
  const diet = draft.diet ?? user?.diet ?? "veg";
  const allergens = draft.allergens ?? user?.allergens ?? [];
  const budget = draft.default_budget ?? user?.default_budget ?? 500;
  const setField = <K extends keyof Omit<ProfileDraft, "userId">>(key: K, value: ProfileDraft[K]) => {
    setRawDraft((prev) => ({
      ...(prev.userId === user?.id ? prev : {}),
      userId: user?.id,
      [key]: value,
    }));
  };
  const setName = (v: string) => setField("name", v);
  const setCity = (v: string) => setField("city", v);
  const setAddress = (v: string) => setField("address", v);
  const setDiet = (v: string) => setField("diet", v);
  const setBudget = (v: number) => setField("default_budget", v);
  const [saving, setSaving] = useState(false);

  // Auth form state
  const [mode, setMode] = useState<"login" | "signup">("login");
  const [authEmail, setAuthEmail] = useState("");
  const [authPassword, setAuthPassword] = useState("");
  const [authName, setAuthName] = useState("");
  const [authBusy, setAuthBusy] = useState(false);

  // Copy states
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  const toggleAllergen = (a: string) => {
    const next = allergens.includes(a) ? allergens.filter((x) => x !== a) : [...allergens, a];
    setField("allergens", next);
  };

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await api.updateProfile({ name, city, address, diet, allergens, default_budget: Number(budget) });
      setRawDraft({});
      await refreshUser();
      showToast("ok", "Guardrail profile updated in Postgres!");
    } catch (err) {
      showToast("error", parseApiErrorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  const handleAuth = async (e: React.FormEvent) => {
    e.preventDefault();
    setAuthBusy(true);
    try {
      if (mode === "login") {
        await login(authEmail, authPassword);
      } else {
        await signup({
          email: authEmail,
          password: authPassword,
          name: authName || "Foodie",
          city,
          diet,
          allergens,
          default_budget: Number(budget),
        });
      }
      setAuthEmail("");
      setAuthPassword("");
    } catch (err) {
      showToast("error", parseApiErrorMessage(err));
    } finally {
      setAuthBusy(false);
    }
  };

  const copyText = (key: string, text: string) => {
    navigator.clipboard?.writeText(text);
    setCopiedKey(key);
    window.setTimeout(() => setCopiedKey(null), 1800);
  };

  const origin =
    API_BASE ||
    (typeof window !== "undefined" ? window.location.origin : "http://localhost:8000");
  const mcpUrl = `${origin}/mcp`;
  const claudeConfig = JSON.stringify(
    {
      mcpServers: {
        "twiggy-genie": {
          url: mcpUrl,
          headers: {
            Authorization: `Bearer ${token || "<YOUR_TOKEN>"}`,
          },
        },
      },
    },
    null,
    2
  );
  const evalCurl = `curl -X POST ${origin}/api/eval/token \\
  -H "Content-Type: application/json" \\
  -d '{"diet": "${diet}", "allergens": ${JSON.stringify(allergens)}, "city": "${city}", "budget": ${budget}}'`;

  return (
    <div className="page-container">
      <div className="page-header">
        <div>
          <h1 className="page-title">Profile, Auth &amp; MCP Connection</h1>
          <p style={{ color: "var(--ink-secondary)", fontSize: 14.5 }}>
            Every cart, order, and MCP tool call is isolated per user and guarded against these exact preferences.
          </p>
        </div>
        {user && (
          <button type="button" className="btn btn-secondary btn-sm" onClick={logout}>
            <LogOut size={14} /> Sign out
          </button>
        )}
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(360px, 1fr))", gap: 20 }}>
        {/* Left: Profile OR Auth */}
        {user ? (
          <form className="rich-card" onSubmit={handleSaveProfile}>
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 700, fontSize: 16 }}>
                <ShieldCheck size={18} color="var(--veg)" />
                Guardrail Profile
              </div>
              <span className="badge badge-neutral">{user.email}</span>
            </div>

            <div className="form-grid">
              <div className="field">
                <label htmlFor="prof-name">Name</label>
                <input id="prof-name" className="input" value={name} onChange={(e) => setName(e.target.value)} />
              </div>
              <div className="field">
                <label htmlFor="prof-city">City</label>
                <select id="prof-city" className="select" value={city} onChange={(e) => setCity(e.target.value)}>
                  {CITIES.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="prof-diet">Diet</label>
                <select id="prof-diet" className="select" value={diet} onChange={(e) => setDiet(e.target.value)}>
                  {DIETS.map((d) => (
                    <option key={d.value} value={d.value}>
                      {d.label}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="prof-budget">Default Budget (₹)</label>
                <input
                  id="prof-budget"
                  className="input"
                  type="number"
                  min={50}
                  value={budget}
                  onChange={(e) => setBudget(Number(e.target.value))}
                />
              </div>
            </div>

            <div className="field">
              <label htmlFor="prof-addr">Delivery Address (locked during orders)</label>
              <input id="prof-addr" className="input" value={address} onChange={(e) => setAddress(e.target.value)} />
            </div>

            <div className="field">
              <label>Blocked Allergens</label>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                {ALLERGENS.map((a) => (
                  <button
                    key={a}
                    type="button"
                    className={`allergen-chip ${allergens.includes(a) ? "selected" : ""}`}
                    onClick={() => toggleAllergen(a)}
                  >
                    {allergens.includes(a) ? `✕ ${a}` : a}
                  </button>
                ))}
              </div>
            </div>

            <button type="submit" className="btn btn-primary" disabled={saving}>
              <Save size={15} /> {saving ? "Saving..." : "Save Profile Guardrails"}
            </button>

            <div style={{ borderTop: "1px solid var(--border)", paddingTop: 12, display: "flex", flexWrap: "wrap", gap: 8 }}>
              <span style={{ fontSize: 12, color: "var(--ink-muted)", width: "100%" }}>
                Quick-test isolated sandbox personas (via <code>POST /api/eval/token</code>):
              </span>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => createGuestSession("jain", ["gluten"], "Mumbai", 400)}
              >
                Jain · No Gluten
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => createGuestSession("nonveg", ["shellfish"], "Chennai", 600)}
              >
                Non-veg · No Shellfish
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => createGuestSession("veg", ["soy", "peanut"], "Hyderabad", 350)}
              >
                Veg · No Soy/Peanut
              </button>
            </div>
          </form>
        ) : (
          <form className="rich-card" onSubmit={handleAuth}>
            <div style={{ display: "flex", gap: 8 }}>
              <button
                type="button"
                className={`btn btn-sm ${mode === "login" ? "btn-dark" : "btn-secondary"}`}
                onClick={() => setMode("login")}
              >
                Log In
              </button>
              <button
                type="button"
                className={`btn btn-sm ${mode === "signup" ? "btn-dark" : "btn-secondary"}`}
                onClick={() => setMode("signup")}
              >
                Sign Up
              </button>
              <button type="button" className="btn btn-secondary btn-sm" onClick={loginDemo} style={{ marginLeft: "auto" }}>
                Use Demo Account
              </button>
            </div>

            {mode === "signup" && (
              <div className="field">
                <label>Name</label>
                <input className="input" value={authName} onChange={(e) => setAuthName(e.target.value)} required />
              </div>
            )}
            <div className="field">
              <label>Email</label>
              <input
                className="input"
                type="email"
                value={authEmail}
                onChange={(e) => setAuthEmail(e.target.value)}
                required
              />
            </div>
            <div className="field">
              <label>Password</label>
              <input
                className="input"
                type="password"
                minLength={6}
                value={authPassword}
                onChange={(e) => setAuthPassword(e.target.value)}
                required
              />
            </div>
            <button type="submit" className="btn btn-primary" disabled={authBusy}>
              {authBusy ? "Please wait..." : mode === "login" ? "Log In" : "Create Account"}
            </button>
          </form>
        )}

        {/* Right: Remote MCP Connection Studio */}
        <div className="rich-card">
          <div style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 700, fontSize: 16 }}>
            <Terminal size={18} color="var(--accent)" />
            Connect External MCP Clients
          </div>
          <p style={{ fontSize: 13, color: "var(--ink-secondary)" }}>
            Use this exact endpoint and Bearer token with <strong>Claude Desktop</strong>, <strong>Cursor</strong>, or{" "}
            <strong>MCP Inspector</strong> (Streamable HTTP transport).
          </p>

          <div className="field">
            <label>MCP Endpoint URL</label>
            <div style={{ display: "flex", gap: 8 }}>
              <input className="input mono" style={{ flex: 1, fontSize: 12 }} value={mcpUrl} readOnly />
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => copyText("url", mcpUrl)}>
                {copiedKey === "url" ? <Check size={14} /> : <Copy size={14} />}
              </button>
            </div>
          </div>

          <div className="field">
            <label>Your Bearer Token (per-user isolated)</label>
            <div style={{ display: "flex", gap: 8 }}>
              <input
                className="input mono"
                style={{ flex: 1, fontSize: 12 }}
                value={token || "Sign in to view token"}
                readOnly
              />
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                disabled={!token}
                onClick={() => token && copyText("tok", token)}
              >
                {copiedKey === "tok" ? <Check size={14} /> : <Copy size={14} />}
              </button>
            </div>
          </div>

          <div className="field">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <label>Claude Desktop / Cursor Config</label>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => copyText("cfg", claudeConfig)}
              >
                {copiedKey === "cfg" ? <Check size={12} /> : <Copy size={12} />} Copy JSON
              </button>
            </div>
            <pre className="tool-trace-pre">{claudeConfig}</pre>
          </div>

          <div className="field">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <label>Mint Fresh Eval Token</label>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => copyText("curl", evalCurl)}>
                {copiedKey === "curl" ? <Check size={12} /> : <Copy size={12} />} Copy curl
              </button>
            </div>
            <pre className="tool-trace-pre">{evalCurl}</pre>
          </div>
        </div>
      </div>
    </div>
  );
}
