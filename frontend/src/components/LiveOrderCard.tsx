"use client";

import React, { useEffect, useState } from "react";
import { Bike, CheckCircle2, Clock, MapPin, XCircle } from "lucide-react";
import { api, parseApiErrorMessage, subscribeOrderStream } from "@/lib/api";
import type { Order } from "@/lib/types";
import { useAuth } from "./AuthContext";

const STAGES = [
  { key: "PLACED", label: "Placed" },
  { key: "ACCEPTED", label: "Accepted" },
  { key: "PREPARING", label: "Preparing" },
  { key: "OUT_FOR_DELIVERY", label: "On the way" },
  { key: "DELIVERED", label: "Delivered" },
];

export function LiveOrderCard({ initialOrder, onChange }: { initialOrder: Order; onChange?: (o: Order) => void }) {
  const [liveOrder, setLiveOrder] = useState<Order | null>(null);
  const [cancelling, setCancelling] = useState(false);
  const { showToast } = useAuth();

  const order: Order =
    liveOrder !== null && liveOrder.order_id === initialOrder.order_id
      ? liveOrder
      : initialOrder;

  useEffect(() => {
    const oid = initialOrder.order_id;
    if (!oid || initialOrder.status === "DELIVERED" || initialOrder.status === "CANCELLED") return;
    return subscribeOrderStream(oid, (updated) => {
      setLiveOrder(updated);
      onChange?.(updated);
    });
  }, [initialOrder.order_id, initialOrder.status, onChange]);

  const currentIdx = STAGES.findIndex((s) => s.key === order.status);
  const isCancelled = order.status === "CANCELLED";
  const isDelivered = order.status === "DELIVERED";
  const canCancel = order.status === "PLACED" || order.status === "ACCEPTED";

  const handleCancel = async () => {
    if (!order.order_id) return;
    setCancelling(true);
    try {
      const updated = await api.cancelOrder(order.order_id);
      setLiveOrder(updated);
      onChange?.(updated);
      showToast("warn", "Order cancelled.");
    } catch (err) {
      showToast("error", parseApiErrorMessage(err));
    } finally {
      setCancelling(false);
    }
  };

  return (
    <div className="rich-card" id={`live-order-${order.order_id}`}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          {isCancelled ? (
            <XCircle size={18} color="var(--danger)" />
          ) : isDelivered ? (
            <CheckCircle2 size={18} color="var(--veg)" />
          ) : (
            <Bike size={18} color="var(--accent)" />
          )}
          <div>
            <div style={{ fontWeight: 700, fontSize: 14.5 }}>
              {order.restaurant_name || order.restaurant_id}
            </div>
            <div className="mono" style={{ fontSize: 11, color: "var(--ink-muted)" }}>
              {order.order_id}
            </div>
          </div>
        </div>

        <span
          className={`badge ${
            isCancelled ? "badge-nonveg" : isDelivered ? "badge-veg" : "badge-accent"
          }`}
        >
          {!isCancelled && !isDelivered && <span className="pulse-dot" style={{ width: 6, height: 6 }} />}
          {order.status}
        </span>
      </div>

      {!isCancelled && (
        <div className="lifecycle-steps">
          {STAGES.map((stage, idx) => {
            const done = idx < currentIdx || isDelivered;
            const active = idx === currentIdx && !isDelivered;
            return (
              <div key={stage.key} className="lifecycle-step">
                <div className={`lifecycle-bar ${done ? "done" : active ? "active" : ""}`} />
                <span className={`lifecycle-label ${done ? "done" : active ? "active" : ""}`}>
                  {stage.label}
                </span>
              </div>
            );
          })}
        </div>
      )}

      {order.events && order.events.length > 0 && (
        <div style={{ fontSize: 12.5, color: "var(--ink-secondary)", background: "var(--surface-soft)", padding: "8px 10px", borderRadius: 8 }}>
          <strong style={{ color: "var(--ink)" }}>{order.events[order.events.length - 1].status}:</strong>{" "}
          {order.events[order.events.length - 1].note}
        </div>
      )}

      <div style={{ display: "flex", flexDirection: "column", gap: 3, fontSize: 12.5 }}>
        {order.items.map((item) => (
          <div key={`${item.dish_id}-${item.dish_name}`} className="bill-row">
            <span>
              {item.quantity} × {item.dish_name}
            </span>
            <span>₹{item.line_total}</span>
          </div>
        ))}
        <div className="bill-row total" style={{ fontSize: 13.5, marginTop: 4 }}>
          <span>Total paid</span>
          <span>₹{order.total}</span>
        </div>
      </div>

      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
        <div style={{ display: "flex", gap: 12, fontSize: 12, color: "var(--ink-muted)" }}>
          <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
            <Clock size={12} /> {order.eta_minutes} min ETA
          </span>
          <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
            <MapPin size={12} /> {order.delivery_address}
          </span>
        </div>
        {canCancel && (
          <button
            type="button"
            className="btn btn-danger-soft btn-sm"
            disabled={cancelling}
            onClick={handleCancel}
          >
            {cancelling ? "Cancelling..." : "Cancel Order"}
          </button>
        )}
      </div>
    </div>
  );
}
