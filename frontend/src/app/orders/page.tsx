"use client";

import React, { useCallback, useEffect, useState } from "react";
import { RefreshCw, RotateCcw, Sparkles } from "lucide-react";
import { api, parseApiErrorMessage } from "@/lib/api";
import type { Order, PreferencesResponse } from "@/lib/types";
import { useAuth } from "@/components/AuthContext";
import { LiveOrderCard } from "@/components/LiveOrderCard";
import { useRouter } from "next/navigation";

export default function OrdersPage() {
  const { user, setCart, showToast } = useAuth();
  const router = useRouter();
  const [orders, setOrders] = useState<Order[]>([]);
  const [prefs, setPrefs] = useState<PreferencesResponse | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    if (!user) {
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const [o, p] = await Promise.all([api.listOrders(), api.preferences()]);
      setOrders(o);
      setPrefs(p);
    } catch (err) {
      showToast("error", parseApiErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [user, showToast]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      if (!user) {
        if (!cancelled) setLoading(false);
        return;
      }
      try {
        const [o, p] = await Promise.all([api.listOrders(), api.preferences()]);
        if (!cancelled) {
          setOrders(o);
          setPrefs(p);
        }
      } catch (err) {
        if (!cancelled) showToast("error", parseApiErrorMessage(err));
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [user, showToast]);

  const reorderDish = async (dishId: string, dishName: string) => {
    try {
      const cart = await api.addToCart(dishId, 1, true);
      setCart(cart);
      showToast("ok", `Added ${dishName} to your cart! Head to Genie Chat to preview & confirm.`);
      router.push("/");
    } catch (err) {
      showToast("error", parseApiErrorMessage(err));
    }
  };

  return (
    <div className="page-container">
      <div className="page-header">
        <div>
          <h1 className="page-title">Your Orders</h1>
          <p style={{ color: "var(--ink-secondary)", fontSize: 14.5 }}>
            Active orders stream live SSE status updates: PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED.
          </p>
        </div>
        <button type="button" className="btn btn-secondary btn-sm" onClick={load}>
          <RefreshCw size={14} /> Refresh
        </button>
      </div>

      {prefs && prefs.favorite_dishes.length > 0 && (
        <div className="rich-card">
          <div style={{ display: "flex", alignItems: "center", gap: 7, fontWeight: 700, fontSize: 14.5 }}>
            <Sparkles size={16} color="var(--accent)" />
            Preference Memory — Reorder Your Usuals
          </div>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            {prefs.favorite_dishes.map((fav) => (
              <button
                key={fav.dish_id}
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => reorderDish(fav.dish_id, fav.dish_name)}
              >
                <RotateCcw size={12} />
                {fav.dish_name} · {fav.restaurant_name} ({fav.count}×)
              </button>
            ))}
          </div>
        </div>
      )}

      {loading ? (
        <div style={{ color: "var(--ink-muted)" }}>Loading orders...</div>
      ) : orders.length === 0 ? (
        <div className="rich-card" style={{ textAlign: "center", padding: 36, color: "var(--ink-muted)" }}>
          No orders yet. Ask Genie or add dishes from Restaurants to see live SSE order tracking here!
        </div>
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          {orders.map((ord) => (
            <LiveOrderCard
              key={ord.order_id}
              initialOrder={ord}
              onChange={(updated) =>
                setOrders((prev) => prev.map((o) => (o.order_id === updated.order_id ? updated : o)))
              }
            />
          ))}
        </div>
      )}
    </div>
  );
}
