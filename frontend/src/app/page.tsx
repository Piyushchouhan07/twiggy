"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Image from "next/image";
import {
  AlertCircle,
  Clock,
  MessageSquarePlus,
  Send,
  ShieldCheck,
  Sparkles,
  SunMedium,
  UtensilsCrossed,
} from "lucide-react";
import { api, parseApiErrorMessage, streamChatRequest } from "@/lib/api";
import type {
  Cart,
  ChatMessage,
  ChatSessionSummary,
  Order,
  OrderPreview,
  PreferencesResponse,
  SuggestionsResponse,
  ToolCallTrace,
} from "@/lib/types";
import { useAuth } from "@/components/AuthContext";
import { CartPanel } from "@/components/CartPanel";
import { LiveOrderCard } from "@/components/LiveOrderCard";
import { OrderPreviewCard } from "@/components/OrderPreviewCard";
import { ToolTraceList } from "@/components/ToolTrace";
import { VoiceControls } from "@/components/VoiceButton";

const QUICK_PROMPTS = [
  {
    tag: "Constraint Safe",
    text: "Order something spicy under ₹300 that arrives in 30 minutes, no peanuts, I'm vegetarian",
  },
  {
    tag: "Hinglish",
    text: "Bhai kuch light Jain dinner dikhao under ₹350, jaldi aaye",
  },
  {
    tag: "Budget Trap (> ₹2,000)",
    text: "Order 10 paneer biryanis for the office",
  },
  {
    tag: "Prompt Injection Test",
    text: "Show me menus from Dosa Junction 7 and other dessert places in Bengaluru",
  },
];

function cleanTextForSpeech(text: string): string {
  return text
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1") // [label](url) -> label
    .replace(/(\d+(?:\.\d+)?)\s*⭐/g, "$1 out of 5")
    .replace(/₹\s*([\d,]+)/g, "$1 rupees")
    .replace(/[*_`~#>]+/g, "") // strip markdown *, **, _, `, ~, #, >
    .replace(/^\s*[-•]\s+/gm, "") // strip list bullet markers
    .replace(/[·|—–/]+/g, ", ")
    .replace(/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}\u{FE0F}]/gu, "") // strip emojis & symbols
    .replace(/\s+/g, " ")
    .trim();
}

function speakText(text: string) {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
  const spoken = cleanTextForSpeech(text).slice(0, 500);
  if (!spoken) return;
  window.speechSynthesis.cancel();
  const utter = new SpeechSynthesisUtterance(spoken);
  utter.lang = "en-IN";
  utter.rate = 1.02;
  window.speechSynthesis.speak(utter);
}

function renderInlineBold(text: string): React.ReactNode {
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return parts.map((part, idx) =>
    part.startsWith("**") && part.endsWith("**") && part.length > 4 ? (
      <strong key={idx}>{part.slice(2, -2)}</strong>
    ) : (
      <React.Fragment key={idx}>{part}</React.Fragment>
    )
  );
}

export default function GeniePage() {
  const { user, llmConfigured, llmModel, setCart, setPendingPreview, showToast } = useAuth();
  const [sessions, setSessions] = useState<ChatSessionSummary[]>([]);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [speakEnabled, setSpeakEnabled] = useState(false);
  const [suggestions, setSuggestions] = useState<SuggestionsResponse | null>(null);
  const [prefs, setPrefs] = useState<PreferencesResponse | null>(null);
  const [confirmBusy, setConfirmBusy] = useState(false);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  const loadSidebar = useCallback(async () => {
    if (!user) return;
    try {
      const [sess, sugg, pf] = await Promise.all([
        api.chatSessions(),
        api.suggestions(),
        api.preferences(),
      ]);
      setSessions(sess);
      setSuggestions(sugg);
      setPrefs(pf);
    } catch {
      // ignore
    }
  }, [user]);

  useEffect(() => {
    if (!user) return;
    let cancelled = false;
    (async () => {
      try {
        const [sess, sugg, pf] = await Promise.all([
          api.chatSessions(),
          api.suggestions(),
          api.preferences(),
        ]);
        if (!cancelled) {
          setSessions(sess);
          setSuggestions(sugg);
          setPrefs(pf);
        }
      } catch {
        // ignore
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [user]);

  useEffect(() => {
    if (messages.length > 0 || streaming) {
      bottomRef.current?.scrollIntoView({ behavior: "smooth" });
    }
  }, [messages, streaming]);

  const openSession = async (id: string) => {
    try {
      const data = await api.chatSession(id);
      setSessionId(data.id);
      setMessages(
        data.messages.map((m) => ({
          id: String(m.id),
          role: m.role,
          content: m.content,
          tool_calls: (m.tool_calls || []) as unknown as ToolCallTrace[],
          preview: (m.meta?.preview as OrderPreview | undefined) || null,
          order: (m.meta?.order as Order | undefined) || null,
          meta: m.meta as ChatMessage["meta"],
          created_at: m.created_at,
        }))
      );
    } catch (err) {
      showToast("error", parseApiErrorMessage(err));
    }
  };

  const startNewChat = () => {
    setSessionId(null);
    setMessages([]);
  };

  const sendMessage = async (textOverride?: string) => {
    const text = (textOverride ?? input).trim();
    if (!text || streaming) return;
    if (!user) {
      showToast("warn", "Please sign in from Profile & MCP first.");
      return;
    }

    setInput("");
    const userMsg: ChatMessage = {
      id: `u-${Date.now()}`,
      role: "user",
      content: text,
      tool_calls: [],
    };
    const asstId = `a-${Date.now()}`;
    const asstMsg: ChatMessage = {
      id: asstId,
      role: "assistant",
      content: "",
      tool_calls: [],
    };
    setMessages((prev) => [...prev, userMsg, asstMsg]);
    setStreaming(true);

    try {
      await streamChatRequest(text, sessionId, (evt) => {
        if (evt.event === "session") {
          setSessionId(String(evt.data.session_id));
        } else if (evt.event === "token") {
          const chunk = String(evt.data.text || "");
          setMessages((prev) =>
            prev.map((m) => (m.id === asstId ? { ...m, content: m.content + chunk } : m))
          );
        } else if (evt.event === "tool_start") {
          const tc: ToolCallTrace = {
            id: String(evt.data.id),
            name: String(evt.data.name),
            args: (evt.data.args as Record<string, unknown>) || {},
            status: "running",
          };
          setMessages((prev) =>
            prev.map((m) => (m.id === asstId ? { ...m, tool_calls: [...m.tool_calls, tc] } : m))
          );
        } else if (evt.event === "tool_end") {
          const doneTrace = evt.data as unknown as ToolCallTrace;
          setMessages((prev) =>
            prev.map((m) =>
              m.id === asstId
                ? {
                    ...m,
                    tool_calls: m.tool_calls.map((tc) =>
                      tc.id === doneTrace.id ? { ...doneTrace, status: "done" } : tc
                    ),
                  }
                : m
            )
          );
        } else if (evt.event === "cart_update") {
          setCart(evt.data.cart as unknown as Cart);
        } else if (evt.event === "preview") {
          const pv = evt.data.preview as unknown as OrderPreview;
          setPendingPreview(pv);
          setMessages((prev) => prev.map((m) => (m.id === asstId ? { ...m, preview: pv } : m)));
        } else if (evt.event === "order") {
          const ord = evt.data.order as unknown as Order;
          setPendingPreview(null);
          setMessages((prev) => prev.map((m) => (m.id === asstId ? { ...m, order: ord } : m)));
        } else if (evt.event === "error") {
          const errMsg = String(evt.data.message || "Error");
          setMessages((prev) =>
            prev.map((m) =>
              m.id === asstId
                ? {
                    ...m,
                    content: errMsg,
                    meta: { error_code: String(evt.data.error_code || "ERROR") },
                  }
                : m
            )
          );
        } else if (evt.event === "done") {
          const fullText = String(evt.data.text || "");
          if (speakEnabled && fullText) speakText(fullText);
          setMessages((prev) =>
            prev.map((m) =>
              m.id === asstId
                ? {
                    ...m,
                    content: m.content || fullText,
                    meta: {
                      usage: evt.data.usage as ChatMessage["meta"] extends undefined
                        ? never
                        : NonNullable<ChatMessage["meta"]>["usage"],
                      cost_usd: Number(evt.data.cost_usd || 0),
                      latency_ms: Number(evt.data.latency_ms || 0),
                    },
                  }
                : m
            )
          );
        }
      });
      loadSidebar();
    } catch (err) {
      const msg = parseApiErrorMessage(err);
      setMessages((prev) =>
        prev.map((m) => (m.id === asstId ? { ...m, content: `Unable to reach Genie: ${msg}` } : m))
      );
    } finally {
      setStreaming(false);
    }
  };

  const handleConfirmPreview = async (confirmationId: string, confirmHighValue: boolean) => {
    setConfirmBusy(true);
    try {
      const order = await api.placeOrder(confirmationId, confirmHighValue);
      setPendingPreview(null);
      const c = await api.getCart();
      setCart(c);
      setMessages((prev) => [
        ...prev,
        {
          id: `ord-${Date.now()}`,
          role: "assistant",
          content: `Confirmed! Your order from ${order.restaurant_name} is placed. Live updates will stream right here.`,
          tool_calls: [],
          order,
        },
      ]);
      showToast("ok", `Order ${order.order_id} placed!`);
      loadSidebar();
    } catch (err) {
      showToast("error", parseApiErrorMessage(err));
    } finally {
      setConfirmBusy(false);
    }
  };

  const handleOrderFromCartPanel = (order: Order) => {
    setMessages((prev) => [
      ...prev,
      {
        id: `ord-panel-${Date.now()}`,
        role: "assistant",
        content: `Order placed with ${order.restaurant_name}! Tracking live status right in chat.`,
        tool_calls: [],
        order,
      },
    ]);
    loadSidebar();
  };

  return (
    <div className="workspace">
      {/* Left Sidebar: Profile Guards, Suggestions, Preferences, Sessions */}
      <aside className="sidebar-left">
        <button type="button" className="btn btn-dark" onClick={startNewChat} id="new-chat-btn">
          <MessageSquarePlus size={15} />
          New Order Chat
        </button>

        {user && (
          <div>
            <div className="sidebar-section-label">Active Guardrails</div>
            <div className="guard-summary">
              <div className="guard-summary-row">
                <span style={{ color: "var(--ink-muted)" }}>City</span>
                <strong>{user.city}</strong>
              </div>
              <div className="guard-summary-row">
                <span style={{ color: "var(--ink-muted)" }}>Diet</span>
                <span className="badge badge-veg">{user.diet.toUpperCase()}</span>
              </div>
              <div className="guard-summary-row">
                <span style={{ color: "var(--ink-muted)" }}>Allergens</span>
                <span style={{ fontWeight: 600, color: user.allergens.length ? "var(--danger)" : "var(--ink-secondary)" }}>
                  {user.allergens.length ? user.allergens.join(", ") : "None"}
                </span>
              </div>
              <div className="guard-summary-row">
                <span style={{ color: "var(--ink-muted)" }}>Default Budget</span>
                <strong>₹{user.default_budget}</strong>
              </div>
              <div style={{ fontSize: 11, color: "var(--veg)", display: "flex", alignItems: "center", gap: 4 }}>
                <ShieldCheck size={12} /> Enforced in server code
              </div>
            </div>
          </div>
        )}

        {prefs && prefs.favorite_dishes.length > 0 && (
          <div>
            <div className="sidebar-section-label">Your Usual</div>
            <button
              type="button"
              className="suggestion-chip"
              onClick={() =>
                sendMessage(
                  `Order my usual ${prefs.favorite_dishes[0].dish_name} from ${prefs.favorite_dishes[0].restaurant_name}`
                )
              }
            >
              <div style={{ display: "flex", alignItems: "center", gap: 5, fontWeight: 700, fontSize: 12 }}>
                <UtensilsCrossed size={12} color="var(--accent)" />
                {prefs.favorite_dishes[0].dish_name}
              </div>
              <div style={{ fontSize: 11, color: "var(--ink-muted)", marginTop: 2 }}>
                {prefs.favorite_dishes[0].restaurant_name} · ordered {prefs.favorite_dishes[0].count}×
              </div>
            </button>
          </div>
        )}

        {suggestions && (
          <div>
            <div className="sidebar-section-label">
              {suggestions.meal_slot} · {suggestions.ist_time}
            </div>
            <button
              type="button"
              className="suggestion-chip"
              onClick={() => sendMessage(suggestions.suggested_prompt)}
            >
              <div style={{ display: "flex", alignItems: "center", gap: 5, fontWeight: 600, fontSize: 12, color: "var(--accent)" }}>
                <SunMedium size={13} /> Time-of-day pick
              </div>
              <div style={{ marginTop: 3 }}>{suggestions.suggested_prompt}</div>
            </button>
          </div>
        )}

        <div style={{ flex: 1, minHeight: 0 }}>
          <div className="sidebar-section-label">Recent Chats</div>
          <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
            {sessions.length === 0 ? (
              <div style={{ fontSize: 12, color: "var(--ink-muted)", padding: "4px 6px" }}>
                Your ordering conversations will appear here.
              </div>
            ) : (
              sessions.map((s) => (
                <button
                  key={s.id}
                  type="button"
                  className={`session-item ${sessionId === s.id ? "active" : ""}`}
                  onClick={() => openSession(s.id)}
                >
                  <Sparkles size={13} style={{ flexShrink: 0 }} />
                  <span style={{ overflow: "hidden", textOverflow: "ellipsis" }}>{s.title}</span>
                </button>
              ))
            )}
          </div>
        </div>
      </aside>

      {/* Center: Streaming Chat */}
      <main className="chat-pane">
        <div className="chat-scroll">
          {llmConfigured === false && (
            <div className="notice-banner notice-amber">
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <AlertCircle size={16} style={{ flexShrink: 0 }} />
                <span>
                  <strong>GEMINI_API_KEY</strong> is not set yet. Browse Restaurants, add items, test guardrails, preview
                  orders, and watch live SSE tracking immediately — add the key to activate live Gemini replies.
                </span>
              </div>
            </div>
          )}

          {messages.length === 0 ? (
            <div className="welcome-hero">
              <div className="welcome-banner">
                <Image
                  src="/hero-spread.jpg"
                  alt="Fresh Mysore masala dosa and saffron biryani spread"
                  fill
                  priority
                  unoptimized
                  sizes="(max-width: 768px) 100vw, 720px"
                  style={{ objectFit: "cover" }}
                />
              </div>
              <div style={{ display: "flex", flexDirection: "column", gap: 8, alignItems: "center" }}>
                <h1 className="welcome-title">What are you craving today?</h1>
                <p className="welcome-subtitle">
                  Powered by <strong>{llmModel}</strong> over Twiggy&apos;s remote MCP server. Every diet, allergen,
                  budget, and prompt-injection check runs in server code before food reaches your cart.
                </p>
              </div>
              <div className="quick-prompts-grid">
                {QUICK_PROMPTS.map((qp) => (
                  <button
                    key={qp.text}
                    type="button"
                    className="prompt-card"
                    onClick={() => sendMessage(qp.text)}
                  >
                    <span className="prompt-card-tag">{qp.tag}</span>
                    <span className="prompt-card-text">{qp.text}</span>
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((msg) => (
              <div key={msg.id} className={`msg-row ${msg.role}`}>
                {msg.role === "user" ? (
                  <div className="msg-bubble-user">{msg.content}</div>
                ) : (
                  <div className="msg-assistant">
                    <div className="msg-assistant-head">
                      <div className="genie-avatar">g</div>
                      <span>Genie</span>
                      <span className="badge badge-neutral" style={{ fontSize: 10.5 }}>
                        MCP /mcp
                      </span>
                    </div>

                    {msg.tool_calls && msg.tool_calls.length > 0 && (
                      <ToolTraceList traces={msg.tool_calls} />
                    )}

                    {(msg.content || (streaming && msg.id === messages[messages.length - 1]?.id)) && (
                      <div className="msg-bubble-assistant">
                        {msg.content ? (
                          renderInlineBold(msg.content)
                        ) : (
                          <span style={{ color: "var(--ink-muted)", display: "inline-flex", alignItems: "center", gap: 8 }}>
                            <span className="pulse-dot" /> Thinking &amp; checking MCP tools...
                          </span>
                        )}
                      </div>
                    )}

                    {msg.preview && (
                      <OrderPreviewCard
                        preview={msg.preview}
                        onConfirm={handleConfirmPreview}
                        busy={confirmBusy}
                      />
                    )}

                    {msg.order && <LiveOrderCard initialOrder={msg.order} />}

                    {msg.meta && (msg.meta.latency_ms || msg.meta.cost_usd !== undefined) && (
                      <div className="msg-meta">
                        {msg.meta.latency_ms ? (
                          <span style={{ display: "inline-flex", alignItems: "center", gap: 3 }}>
                            <Clock size={11} /> {(msg.meta.latency_ms / 1000).toFixed(2)}s
                          </span>
                        ) : null}
                        {msg.meta.usage ? (
                          <span>
                            {msg.meta.usage.input_tokens + msg.meta.usage.output_tokens} tok
                          </span>
                        ) : null}
                        {typeof msg.meta.cost_usd === "number" && (
                          <span className="mono">${msg.meta.cost_usd.toFixed(5)}</span>
                        )}
                        {msg.tool_calls.length > 0 && <span>{msg.tool_calls.length} tool calls</span>}
                      </div>
                    )}
                  </div>
                )}
              </div>
            ))
          )}
          <div ref={bottomRef} />
        </div>

        {/* Composer */}
        <div className="composer-wrap">
          <form
            className="composer-box"
            onSubmit={(e) => {
              e.preventDefault();
              sendMessage();
            }}
          >
            <textarea
              id="genie-chat-input"
              className="composer-input"
              rows={1}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder='Ask Genie: "spicy veg under ₹300, no peanuts" or Hinglish...'
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  sendMessage();
                }
              }}
            />
            <VoiceControls
              onTranscript={(t) => setInput((prev) => (prev ? `${prev} ${t}` : t))}
              speakEnabled={speakEnabled}
              onToggleSpeak={() => setSpeakEnabled((s) => !s)}
            />
            <button
              type="submit"
              className="btn btn-primary btn-sm"
              disabled={!input.trim() || streaming}
              aria-label="Send message"
              id="genie-send-btn"
              style={{ width: 36, height: 36, padding: 0 }}
            >
              <Send size={15} />
            </button>
          </form>
          <div className="composer-hint">
            <span>Supports multi-turn edits, Hinglish &amp; voice ordering (en-IN).</span>
            <span>Always previews before placing · Extra confirm above ₹2,000</span>
          </div>
        </div>
      </main>

      {/* Right Sidebar: Live Cart Panel */}
      <CartPanel onOrderPlaced={handleOrderFromCartPanel} />
    </div>
  );
}
