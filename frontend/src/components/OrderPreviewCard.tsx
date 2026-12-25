"use client";

import React, { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Clock, MapPin, ShieldCheck } from "lucide-react";
import type { OrderPreview } from "@/lib/types";

export function OrderPreviewCard({
  preview,
  onConfirm,
  busy,
}: {
  preview: OrderPreview;
  onConfirm: (confirmationId: string, confirmHighValue: boolean) => Promise<void>;
  busy?: boolean;
}) {
  const [highValChecked, setHighValChecked] = useState(false);
  const [secondsLeft, setSecondsLeft] = useState<number | null>(null);

  useEffect(() => {
    if (!preview.expires_at) return;
    const tick = () => {
      const diff = Math.max(0, Math.floor((new Date(preview.expires_at!).getTime() - Date.now()) / 1000));
      setSecondsLeft(diff);
    };
    tick();
    const id = window.setInterval(tick, 1000);
    return () => window.clearInterval(id);
  }, [preview.expires_at]);

  const needsDoubleConfirm = preview.requires_high_value_confirm;
  const expired = secondsLeft === 0;

  return (
    <div className="rich-card" id={`preview-card-${preview.confirmation_id || "cart"}`}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <ShieldCheck size={18} color="var(--veg)" />
          <div>
            <div style={{ fontWeight: 700, fontSize: 14.5 }}>Order Preview — {preview.restaurant_name}</div>
            {preview.confirmation_id && (
              <div className="mono" style={{ fontSize: 11, color: "var(--ink-muted)" }}>
                {preview.confirmation_id}
              </div>
            )}
          </div>
        </div>
        {secondsLeft !== null && (
          <span className={`badge ${expired ? "badge-nonveg" : "badge-neutral"}`}>
            <Clock size={11} />
            {expired
              ? "Expired"
              : `${Math.floor(secondsLeft / 60)}:${String(secondsLeft % 60).padStart(2, "0")}`}
          </span>
        )}
      </div>

      {needsDoubleConfirm && (
        <div className="rich-card-warning">
          <AlertTriangle size={16} style={{ flexShrink: 0, marginTop: 1 }} />
          <div>
            High-value order above ₹{preview.high_value_threshold.toLocaleString("en-IN")} (total: ₹
            {preview.total.toLocaleString("en-IN")}). Please explicitly re-confirm below before placing.
          </div>
        </div>
      )}

      {preview.exceeds_budget && !needsDoubleConfirm && (
        <div className="rich-card-warning">
          <AlertTriangle size={16} style={{ flexShrink: 0, marginTop: 1 }} />
          <div>
            This order (₹{preview.total}) exceeds your default budget of ₹{preview.user_budget}.
          </div>
        </div>
      )}

      <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        {preview.items.map((item) => (
          <div key={item.dish_id} className="bill-row">
            <span style={{ display: "flex", alignItems: "center", gap: 7, color: "var(--ink)" }}>
              <span className={item.veg_type === "veg" ? "dot-veg" : item.veg_type === "egg" ? "dot-egg" : "dot-nonveg"} />
              <span>
                {item.quantity} × {item.dish_name}
              </span>
            </span>
            <span style={{ fontWeight: 600, color: "var(--ink)" }}>₹{item.line_total}</span>
          </div>
        ))}
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: 4, paddingTop: 6, borderTop: "1px solid var(--border)" }}>
        <div className="bill-row">
          <span>Subtotal</span>
          <span>₹{preview.subtotal}</span>
        </div>
        <div className="bill-row">
          <span>Delivery fee</span>
          <span>{preview.delivery_fee === 0 ? "Free" : `₹${preview.delivery_fee}`}</span>
        </div>
        <div className="bill-row">
          <span>GST (5%)</span>
          <span>₹{preview.gst}</span>
        </div>
        <div className="bill-row total">
          <span>To pay</span>
          <span>₹{preview.total.toLocaleString("en-IN")}</span>
        </div>
      </div>

      <div style={{ display: "flex", flexWrap: "wrap", gap: 12, fontSize: 12, color: "var(--ink-secondary)" }}>
        <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
          <MapPin size={13} /> {preview.delivery_address}
        </span>
        {preview.eta_minutes && (
          <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
            <Clock size={13} /> ~{preview.eta_minutes} min ETA
          </span>
        )}
      </div>

      {needsDoubleConfirm && (
        <label
          style={{
            display: "flex",
            alignItems: "center",
            gap: 8,
            fontSize: 12.5,
            fontWeight: 600,
            cursor: "pointer",
            padding: "6px 8px",
            borderRadius: 8,
            background: "var(--surface-soft)",
          }}
        >
          <input
            type="checkbox"
            checked={highValChecked}
            onChange={(e) => setHighValChecked(e.target.checked)}
          />
          Yes, I confirm placing this order above ₹{preview.high_value_threshold.toLocaleString("en-IN")}
        </label>
      )}

      {preview.confirmation_id && (
        <button
          type="button"
          className="btn btn-primary"
          disabled={busy || expired || (needsDoubleConfirm && !highValChecked)}
          onClick={() => onConfirm(preview.confirmation_id!, needsDoubleConfirm ? highValChecked : false)}
        >
          <CheckCircle2 size={15} />
          {busy ? "Placing Order..." : `Confirm & Place Order · ₹${preview.total.toLocaleString("en-IN")}`}
        </button>
      )}
    </div>
  );
}
