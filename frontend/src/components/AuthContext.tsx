"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, getStoredToken, parseApiErrorMessage, setStoredToken } from "@/lib/api";
import type { Cart, OrderPreview, UserProfile } from "@/lib/types";

interface AuthContextValue {
  user: UserProfile | null;
  token: string | null;
  loading: boolean;
  llmConfigured: boolean | null;
  llmModel: string;
  cart: Cart | null;
  pendingPreview: OrderPreview | null;
  setCart: (cart: Cart | null) => void;
  setPendingPreview: (p: OrderPreview | null) => void;
  refreshCart: () => Promise<Cart | null>;
  refreshUser: () => Promise<boolean>;
  login: (email: string, password: string) => Promise<void>;
  signup: (payload: {
    email: string;
    password: string;
    name: string;
    city: string;
    address?: string;
    diet: string;
    allergens: string[];
    default_budget: number;
  }) => Promise<void>;
  loginDemo: () => Promise<void>;
  createGuestSession: (diet?: string, allergens?: string[], city?: string, budget?: number) => Promise<void>;
  logout: () => void;
  toast: { kind: "ok" | "error" | "warn"; text: string } | null;
  showToast: (kind: "ok" | "error" | "warn", text: string) => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<UserProfile | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [llmConfigured, setLlmConfigured] = useState<boolean | null>(null);
  const [llmModel, setLlmModel] = useState("gemini-3.5-flash-lite");
  const [cart, setCart] = useState<Cart | null>(null);
  const [pendingPreview, setPendingPreview] = useState<OrderPreview | null>(null);
  const [toast, setToast] = useState<{ kind: "ok" | "error" | "warn"; text: string } | null>(null);

  const showToast = useCallback((kind: "ok" | "error" | "warn", text: string) => {
    setToast({ kind, text });
    window.setTimeout(() => {
      setToast((prev) => (prev?.text === text ? null : prev));
    }, 4200);
  }, []);

  const refreshCart = useCallback(async () => {
    if (!getStoredToken()) {
      setCart(null);
      return null;
    }
    try {
      const c = await api.getCart();
      setCart(c);
      return c;
    } catch {
      return null;
    }
  }, []);

  const refreshUser = useCallback(async (): Promise<boolean> => {
    const tok = getStoredToken();
    if (!tok) {
      setUser(null);
      setToken(null);
      return false;
    }
    try {
      const profile = await api.me(tok);
      setUser(profile);
      setToken(tok);
      await refreshCart();
      return true;
    } catch {
      setStoredToken(null);
      setUser(null);
      setToken(null);
      return false;
    }
  }, [refreshCart]);

  useEffect(() => {
    let active = true;
    const checkHealth = async () => {
      for (let attempt = 0; attempt < 3; attempt++) {
        try {
          const health = await api.health();
          if (active) {
            setLlmConfigured(Boolean(health.llm_configured));
            setLlmModel(health.model || "gemini-3.5-flash-lite");
          }
          return;
        } catch {
          if (!active) return;
          if (attempt < 2) {
            await new Promise((resolve) => window.setTimeout(resolve, 1200));
          }
        }
      }
    };
    const signInDemo = async () => {
      try {
        const res = await api.login("demo@twiggy.ai", "twiggy123");
        if (active) {
          setStoredToken(res.token);
          setToken(res.token);
          setUser(res.user);
          const c = await api.getCart();
          if (active) setCart(c);
        }
      } catch {
        // leave logged out if backend is unavailable
      }
    };
    (async () => {
      await checkHealth();
      const existing = getStoredToken();
      if (existing) {
        const ok = await refreshUser();
        if (!ok && active) {
          await signInDemo();
        }
      } else {
        await signInDemo();
      }
      if (active) setLoading(false);
    })();
    return () => {
      active = false;
    };
  }, [refreshUser]);

  const login = useCallback(
    async (email: string, password: string) => {
      const res = await api.login(email, password);
      setStoredToken(res.token);
      setToken(res.token);
      setUser(res.user);
      setPendingPreview(null);
      await refreshCart();
      showToast("ok", `Welcome back, ${res.user.name}!`);
    },
    [refreshCart, showToast]
  );

  const signup = useCallback(
    async (payload: {
      email: string;
      password: string;
      name: string;
      city: string;
      address?: string;
      diet: string;
      allergens: string[];
      default_budget: number;
    }) => {
      const res = await api.signup(payload);
      setStoredToken(res.token);
      setToken(res.token);
      setUser(res.user);
      setPendingPreview(null);
      await refreshCart();
      showToast("ok", `Account created with ${res.user.diet.toUpperCase()} guardrails active.`);
    },
    [refreshCart, showToast]
  );

  const loginDemo = useCallback(async () => {
    try {
      await login("demo@twiggy.ai", "twiggy123");
    } catch (err) {
      showToast("error", parseApiErrorMessage(err));
    }
  }, [login, showToast]);

  const createGuestSession = useCallback(
    async (diet = "veg", allergens: string[] = ["peanut"], city = "Bengaluru", budget = 500) => {
      const res = await api.createEvalToken({ diet, allergens, city, budget, name: `Sandbox (${diet})` });
      setStoredToken(res.token);
      setToken(res.token);
      setUser(res.profile);
      setPendingPreview(null);
      await refreshCart();
      showToast("ok", `Fresh ${diet.toUpperCase()} session created (MCP token ready).`);
    },
    [refreshCart, showToast]
  );

  const logout = useCallback(() => {
    setStoredToken(null);
    setToken(null);
    setUser(null);
    setCart(null);
    setPendingPreview(null);
  }, []);

  return (
    <AuthContext.Provider
      value={{
        user,
        token,
        loading,
        llmConfigured,
        llmModel,
        cart,
        pendingPreview,
        setCart,
        setPendingPreview,
        refreshCart,
        refreshUser,
        login,
        signup,
        loginDemo,
        createGuestSession,
        logout,
        toast,
        showToast,
      }}
    >
      {children}
      {toast && (
        <div
          style={{
            position: "fixed",
            bottom: 20,
            left: "50%",
            transform: "translateX(-50%)",
            zIndex: 100,
            maxWidth: "min(92vw, 480px)",
          }}
        >
          <div
            className={`notice-banner ${
              toast.kind === "ok" ? "notice-ok" : toast.kind === "warn" ? "notice-amber" : "notice-danger"
            }`}
            style={{ boxShadow: "var(--shadow-md)", fontWeight: 600 }}
          >
            {toast.text}
          </div>
        </div>
      )}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
