"use client";

import React, { useState } from "react";
import { Minus, Plus, ShieldCheck, ShoppingBag, Trash2 } from "lucide-react";
import { api, parseApiErrorMessage } from "@/lib/api";
import type { Order } from "@/lib/types";
import { useAuth } from "./AuthContext";
import { OrderPreviewCard } from "./OrderPreviewCard";

export function CartPanel({ onOrderPlaced }: { onOrderPlaced?: (order: Order) => void }) {
  const { user, cart, setCart, pendingPreview, setPendingPreview, showToast } = useAuth();
  const [busy, setBusy] = useState(false);

  const handleQty = async (dishId: string, nextQty: number) => {
    setBusy(true);
    try {
      const updated = await api.updateCartItem(dishId, nextQty);
      setCart(updated);
      setPendingPreview(null);
    } catch (err) {
      showToast("error", parseApiErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const handleClear = async () => {
    setBusy(true);
    try {
      const updated = await api.clearCart();
      setCart(updated);
      setPendingPreview(null);
    } catch (err) {
      showToast("error", parseApiErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const handlePreview = async () => {
    setBusy(true);
    try {
      const prev = await api.previewOrder();
      setPendingPreview(prev);
    } catch (err) {
      showToast("error", parseApiErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const handleConfirm = async (confirmationId: string, confirmHighValue: boolean) => {
    setBusy(true);
    try {
      const order = await api.placeOrder(confirmationId, confirmHighValue);
      setPendingPreview(null);
      const emptyCart = await api.getCart();
      setCart(emptyCart);
      showToast("ok", `Order placed with ${order.restaurant_name}! Live tracking started.`);
      onOrderPlaced?.(order);
    } catch (err) {
      showToast("error", parseApiErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const budgetPct = cart && user ? Math.min(100, Math.round((cart.total / Math.max(1, user.default_budget)) * 100)) : 0;

  return (
    <aside className="sidebar-right" aria-label="Live cart panel">
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <ShoppingBag size={17} color="var(--accent)" />
          <h2 style={{ fontSize: 15.5, fontWeight: 700 }}>Live Cart</h2>
          {cart && cart.item_count > 0 && <span className="badge badge-accent">{cart.item_count}</span>}
        </div>
        {cart && cart.items.length > 0 && (
          <button type="button" className="btn btn-ghost btn-sm" onClick={handleClear} disabled={busy}>
            <Trash2 size={13} /> Clear
          </button>
        )}
      </div>

      {user && (
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 8,
            padding: "8px 10px",
            borderRadius: 10,
            background: "var(--veg-soft)",
            color: "var(--veg)",
            fontSize: 12,
            fontWeight: 600,
          }}
        >
          <ShieldCheck size={15} style={{ flexShrink: 0 }} />
          <span>
            Guarded: {user.diet.toUpperCase()}
            {user.allergens.length > 0 ? ` · Blocks ${user.allergens.join(", ")}` : " · No allergen blocks"}
          </span>
        </div>
      )}

      {!cart || cart.items.length === 0 ? (
        <div
          style={{
            marginTop: 28,
            textAlign: "center",
            color: "var(--ink-muted)",
            fontSize: 13.5,
            padding: "0 12px",
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            gap: 10,
          }}
        >
          <div
            style={{
              width: 52,
              height: 52,
              borderRadius: 16,
              background: "var(--bg-linen)",
              display: "grid",
              placeItems: "center",
            }}
          >
            <ShoppingBag size={22} color="var(--ink-muted)" />
          </div>
          <div style={{ fontWeight: 600, color: "var(--ink-secondary)" }}>Your cart is empty</div>
          <p style={{ fontSize: 12.5 }}>
            Ask Genie for a craving or browse restaurants. Every item added passes code-level diet, allergen, and
            open-hours checks.
          </p>
        </div>
      ) : (
        <>
          <div style={{ fontSize: 12.5, color: "var(--ink-secondary)" }}>
            From <strong style={{ color: "var(--ink)" }}>{cart.restaurant_name}</strong>
            {cart.eta_minutes ? ` · ~${cart.eta_minutes} min` : ""}
            {cart.distance_km ? ` (${cart.distance_km} km)` : ""}
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            {cart.items.map((item) => (
              <div key={item.dish_id} className="cart-item-card">
                <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                  <div style={{ display: "flex", gap: 7, alignItems: "flex-start" }}>
                    <span
                      className={
                        item.veg_type === "veg" ? "dot-veg" : item.veg_type === "egg" ? "dot-egg" : "dot-nonveg"
                      }
                      style={{ marginTop: 5 }}
                    />
                    <div>
                      <div style={{ fontWeight: 600, fontSize: 13 }}>{item.dish_name}</div>
                      <div style={{ fontSize: 11, color: "var(--ink-muted)" }}>
                        Spice {item.spice_level}/5 · {item.prep_minutes}m prep
                        {item.jain_friendly ? " · Jain" : ""}
                      </div>
                    </div>
                  </div>
                  <div style={{ fontWeight: 700, fontSize: 13 }}>₹{item.line_total}</div>
                </div>
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
                  <span style={{ fontSize: 11.5, color: "var(--ink-muted)" }}>₹{item.unit_price} each</span>
                  <div className="qty-stepper">
                    <button
                      type="button"
                      aria-label={`Decrease ${item.dish_name}`}
                      disabled={busy}
                      onClick={() => handleQty(item.dish_id, item.quantity - 1)}
                    >
                      <Minus size={12} />
                    </button>
                    <span>{item.quantity}</span>
                    <button
                      type="button"
                      aria-label={`Increase ${item.dish_name}`}
                      disabled={busy}
                      onClick={() => handleQty(item.dish_id, item.quantity + 1)}
                    >
                      <Plus size={12} />
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>

          {user && (
            <div style={{ display: "flex", flexDirection: "column", gap: 5 }}>
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: 11.5, color: "var(--ink-muted)" }}>
                <span>Default budget</span>
                <span style={{ fontWeight: 600, color: cart.exceeds_budget ? "var(--jain)" : "var(--veg)" }}>
                  ₹{cart.total} / ₹{user.default_budget}
                </span>
              </div>
              <div style={{ height: 6, background: "var(--bg-linen)", borderRadius: 99, overflow: "hidden" }}>
                <div
                  style={{
                    height: "100%",
                    width: `${budgetPct}%`,
                    background: cart.requires_high_value_confirm
                      ? "var(--danger)"
                      : cart.exceeds_budget
                        ? "var(--jain)"
                        : "var(--veg)",
                    transition: "width 0.25s ease",
                  }}
                />
              </div>
            </div>
          )}

          <div style={{ display: "flex", flexDirection: "column", gap: 5, paddingTop: 10, borderTop: "1px solid var(--border)" }}>
            <div className="bill-row">
              <span>Subtotal</span>
              <span>₹{cart.subtotal}</span>
            </div>
            <div className="bill-row">
              <span>Delivery fee</span>
              <span>{cart.delivery_fee === 0 ? "Free" : `₹${cart.delivery_fee}`}</span>
            </div>
            <div className="bill-row">
              <span>GST (5%)</span>
              <span>₹{cart.gst}</span>
            </div>
            <div className="bill-row total">
              <span>Total</span>
              <span>₹{cart.total.toLocaleString("en-IN")}</span>
            </div>
          </div>

          {pendingPreview ? (
            <OrderPreviewCard preview={pendingPreview} onConfirm={handleConfirm} busy={busy} />
          ) : (
            <button
              type="button"
              className="btn btn-primary"
              disabled={busy}
              onClick={handlePreview}
              id="cart-preview-btn"
            >
              {busy ? "Validating..." : "Preview Order & Get Confirmation ID"}
            </button>
          )}
        </>
      )}
    </aside>
  );
}
