import type {
  Cart,
  ChatSessionSummary,
  Dish,
  GroupOrder,
  Order,
  OrderPreview,
  PreferencesResponse,
  RestaurantSummary,
  SuggestionsResponse,
  UserProfile,
} from "./types";

export const API_BASE = process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "";

const TOKEN_KEY = "twiggy_genie_token";

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (typeof window === "undefined") return;
  if (token) window.localStorage.setItem(TOKEN_KEY, token);
  else window.localStorage.removeItem(TOKEN_KEY);
}

async function apiFetch<T>(
  path: string,
  options: RequestInit = {},
  token?: string | null
): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string> | undefined),
  };
  const authToken = token ?? getStoredToken();
  if (authToken) {
    headers.Authorization = `Bearer ${authToken}`;
  }
  const resp = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (!resp.ok) {
    let errBody: unknown = null;
    try {
      errBody = await resp.json();
    } catch {
      errBody = await resp.text();
    }
    const err = new Error(
      typeof errBody === "object" && errBody !== null
        ? JSON.stringify(errBody)
        : String(errBody || resp.statusText)
    ) as Error & { status: number; detail?: unknown };
    err.status = resp.status;
    err.detail =
      typeof errBody === "object" && errBody !== null && "detail" in errBody
        ? (errBody as { detail: unknown }).detail
        : errBody;
    throw err;
  }
  return resp.json() as Promise<T>;
}

export const api = {
  health: () =>
    apiFetch<{ ok: boolean; llm_configured: boolean; model: string; mcp_endpoint: string }>("/api/health"),

  signup: (payload: {
    email: string;
    password: string;
    name: string;
    city: string;
    address?: string;
    diet: string;
    allergens: string[];
    default_budget: number;
  }) =>
    apiFetch<{ token: string; user: UserProfile }>("/api/auth/signup", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  login: (email: string, password: string) =>
    apiFetch<{ token: string; user: UserProfile }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),

  me: (token?: string) => apiFetch<UserProfile>("/api/auth/me", {}, token),

  updateProfile: (payload: Partial<UserProfile>) =>
    apiFetch<UserProfile>("/api/profile", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  createEvalToken: (payload: { diet: string; allergens: string[]; city: string; budget: number; name?: string }) =>
    apiFetch<{ token: string; user_id: string; profile: UserProfile }>("/api/eval/token", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  searchRestaurants: (params: Record<string, string | number | boolean | undefined>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "" && v !== false) qs.set(k, String(v));
    });
    return apiFetch<{
      ok: boolean;
      city: string;
      count: number;
      restaurants: RestaurantSummary[];
      blocked_note?: string | null;
    }>(`/api/restaurants?${qs.toString()}`);
  },

  getMenu: (restaurantId: string, params: Record<string, string | number | boolean | undefined> = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "" && v !== false) qs.set(k, String(v));
    });
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return apiFetch<{
      ok: boolean;
      restaurant: RestaurantSummary;
      dishes: Dish[];
      message?: string | null;
    }>(`/api/restaurants/${restaurantId}/menu${suffix}`);
  },

  suggestions: () => apiFetch<SuggestionsResponse>("/api/suggestions"),

  getCart: () => apiFetch<Cart>("/api/cart"),

  addToCart: (dish_id: string, quantity = 1, clear_existing = false) =>
    apiFetch<Cart>("/api/cart/items", {
      method: "POST",
      body: JSON.stringify({ dish_id, quantity, clear_existing }),
    }),

  updateCartItem: (dish_id: string, quantity: number) =>
    apiFetch<Cart>(`/api/cart/items/${dish_id}`, {
      method: "PATCH",
      body: JSON.stringify({ quantity }),
    }),

  clearCart: () => apiFetch<Cart>("/api/cart", { method: "DELETE" }),

  previewOrder: () => apiFetch<OrderPreview>("/api/cart/preview", { method: "POST" }),

  placeOrder: (confirmation_id: string, confirm_high_value = false) =>
    apiFetch<Order>("/api/orders", {
      method: "POST",
      body: JSON.stringify({ confirmation_id, confirm_high_value }),
    }),

  listOrders: () => apiFetch<Order[]>("/api/orders"),

  getOrder: (orderId: string) => apiFetch<Order>(`/api/orders/${orderId}`),

  cancelOrder: (orderId: string) =>
    apiFetch<Order>(`/api/orders/${orderId}/cancel`, { method: "POST" }),

  preferences: () => apiFetch<PreferencesResponse>("/api/orders/preferences"),

  chatSessions: () => apiFetch<ChatSessionSummary[]>("/api/chat/sessions"),

  chatSession: (sessionId: string) =>
    apiFetch<{
      id: string;
      title: string;
      messages: Array<{
        id: number;
        role: "user" | "assistant";
        content: string;
        tool_calls: Array<Record<string, unknown>>;
        meta: Record<string, unknown>;
        created_at: string;
      }>;
    }>(`/api/chat/sessions/${sessionId}`),

  createGroupOrder: (restaurant_id: string, title: string) =>
    apiFetch<GroupOrder>("/api/group-orders", {
      method: "POST",
      body: JSON.stringify({ restaurant_id, title }),
    }),

  getGroupOrder: (code: string) => apiFetch<GroupOrder>(`/api/group-orders/${code}`),

  addGroupItem: (code: string, participant_name: string, dish_id: string, quantity = 1) =>
    apiFetch<GroupOrder>(`/api/group-orders/${code}/items`, {
      method: "POST",
      body: JSON.stringify({ participant_name, dish_id, quantity }),
    }),

  importGroupToCart: (code: string) =>
    apiFetch<{ ok: boolean; added: Array<Record<string, unknown>>; skipped: Array<Record<string, unknown>> }>(
      `/api/group-orders/${code}/import-to-cart`,
      { method: "POST" }
    ),
};

export interface StreamEvent {
  event: string;
  data: Record<string, unknown>;
}

export async function streamChatRequest(
  message: string,
  sessionId: string | null,
  onEvent: (evt: StreamEvent) => void,
  signal?: AbortSignal
): Promise<void> {
  const token = getStoredToken();
  const resp = await fetch(`${API_BASE}/api/chat/stream`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({ message, session_id: sessionId }),
    signal,
  });

  if (!resp.ok || !resp.body) {
    throw new Error(`Chat stream failed (${resp.status})`);
  }

  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const chunks = buffer.split("\n\n");
    buffer = chunks.pop() || "";

    for (const chunk of chunks) {
      const lines = chunk.split("\n");
      let eventName = "message";
      let dataLine = "";
      for (const line of lines) {
        if (line.startsWith("event:")) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataLine += line.slice(5).trim();
        }
      }
      if (!dataLine) continue;
      try {
        onEvent({ event: eventName, data: JSON.parse(dataLine) });
      } catch {
        // Ignore malformed SSE frames
      }
    }
  }
}

export function subscribeOrderStream(
  orderId: string,
  onUpdate: (order: Order) => void
): () => void {
  const token = getStoredToken();
  if (!token || typeof window === "undefined") return () => {};
  const controller = new AbortController();
  const url = `${API_BASE}/api/orders/${orderId}/stream`;

  (async () => {
    try {
      const res = await fetch(url, {
        headers: { Authorization: `Bearer ${token}` },
        signal: controller.signal,
      });
      if (!res.ok || !res.body) return;
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const chunks = buffer.split("\n\n");
        buffer = chunks.pop() || "";
        for (const chunk of chunks) {
          let eventName = "message";
          let dataLine = "";
          for (const line of chunk.split("\n")) {
            if (line.startsWith("event:")) eventName = line.slice(6).trim();
            else if (line.startsWith("data:")) dataLine += line.slice(5).trim();
          }
          if (eventName !== "order_update" || !dataLine) continue;
          try {
            const parsed = JSON.parse(dataLine) as Order;
            onUpdate(parsed);
            if (parsed.status === "DELIVERED" || parsed.status === "CANCELLED") {
              controller.abort();
              return;
            }
          } catch {
            // ignore malformed frame
          }
        }
      }
    } catch {
      // ignore abort/network close
    }
  })();

  return () => controller.abort();
}

export function parseApiErrorMessage(err: unknown): string {
  if (err && typeof err === "object" && "detail" in err) {
    const d = (err as { detail: unknown }).detail;
    if (typeof d === "string") return d;
    if (d && typeof d === "object" && "message" in d) {
      return String((d as { message: unknown }).message);
    }
  }
  if (err instanceof Error) return err.message;
  return "Something went wrong. Please try again.";
}
