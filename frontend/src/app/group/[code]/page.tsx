"use client";

import React, { Suspense, useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { Check, Copy, Plus, ShoppingCart, Users } from "lucide-react";
import { api, parseApiErrorMessage } from "@/lib/api";
import type { Dish, GroupOrder } from "@/lib/types";
import { useAuth } from "@/components/AuthContext";

export default function GroupOrderPage() {
  return (
    <Suspense fallback={<div className="page-container">Loading shared group order...</div>}>
      <GroupOrderInner />
    </Suspense>
  );
}

function GroupOrderInner() {
  const { code } = useParams<{ code: string }>();
  const router = useRouter();
  const { user, setCart, showToast } = useAuth();

  const [group, setGroup] = useState<GroupOrder | null>(null);
  const [dishes, setDishes] = useState<Dish[]>([]);
  const [participant, setParticipant] = useState("Friend");
  const [loading, setLoading] = useState(true);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!code) return;
    let cancelled = false;
    (async () => {
      try {
        const grp = await api.getGroupOrder(code);
        const menu = await api.getMenu(grp.restaurant_id);
        if (!cancelled) {
          setGroup(grp);
          setDishes(menu.dishes);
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
  }, [code, showToast]);

  const addItem = async (dish: Dish) => {
    if (!participant.trim()) {
      showToast("warn", "Enter your name first!");
      return;
    }
    try {
      const updated = await api.addGroupItem(code, participant.trim(), dish.id, 1);
      setGroup(updated);
      showToast("ok", `${participant} added ${dish.name}`);
    } catch (err) {
      showToast("error", parseApiErrorMessage(err));
    }
  };

  const importToCart = async () => {
    try {
      const res = await api.importGroupToCart(code);
      const c = await api.getCart();
      setCart(c);
      const skipMsg = res.skipped.length ? ` (${res.skipped.length} unsafe item(s) blocked by your guardrails)` : "";
      showToast("ok", `Imported ${res.added.length} item(s) to your cart${skipMsg}`);
      router.push("/");
    } catch (err) {
      showToast("error", parseApiErrorMessage(err));
    }
  };

  if (loading) return <div className="page-container">Loading shared group order...</div>;
  if (!group) return <div className="page-container">Group order link not found.</div>;

  const shareUrl = typeof window !== "undefined" ? window.location.href : `/group/${group.code}`;

  return (
    <div className="page-container">
      <div className="page-header">
        <div>
          <span className="badge badge-accent" style={{ marginBottom: 6 }}>
            <Users size={12} /> Shared Group Order · {group.code}
          </span>
          <h1 className="page-title">{group.title}</h1>
          <p style={{ color: "var(--ink-secondary)", fontSize: 14.5 }}>
            {group.restaurant_name} · {group.restaurant_city} · Share this link so friends can add items!
          </p>
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => {
              navigator.clipboard?.writeText(shareUrl);
              setCopied(true);
              window.setTimeout(() => setCopied(false), 1800);
            }}
          >
            {copied ? <Check size={14} /> : <Copy size={14} />}
            {copied ? "Link Copied" : "Copy Share Link"}
          </button>
          {user && group.status === "OPEN" && (
            <button type="button" className="btn btn-primary btn-sm" onClick={importToCart}>
              <ShoppingCart size={14} /> Import to Host Cart
            </button>
          )}
        </div>
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 1.4fr) minmax(300px, 0.9fr)", gap: 20 }}>
        <div className="rich-card">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
            <h2 style={{ fontSize: 16, fontWeight: 700 }}>Add Your Dish</h2>
            <input
              className="input"
              placeholder="Your name"
              value={participant}
              onChange={(e) => setParticipant(e.target.value)}
              style={{ width: 200 }}
            />
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            {dishes.map((d) => (
              <div key={d.id} className="cart-item-card" style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
                <div>
                  <div style={{ display: "flex", alignItems: "center", gap: 6, fontWeight: 600, fontSize: 13.5 }}>
                    <span className={d.veg_type === "veg" ? "dot-veg" : d.veg_type === "egg" ? "dot-egg" : "dot-nonveg"} />
                    {d.name}
                  </div>
                  <div style={{ fontSize: 11.5, color: "var(--ink-muted)" }}>
                    ₹{d.price} · Spice {d.spice_level}/5 {d.allergens.length ? `· Allergens: ${d.allergens.join(", ")}` : ""}
                  </div>
                </div>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  disabled={group.status !== "OPEN"}
                  onClick={() => addItem(d)}
                >
                  <Plus size={13} /> Add
                </button>
              </div>
            ))}
          </div>
        </div>

        <div className="rich-card" style={{ alignSelf: "start" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <h2 style={{ fontSize: 16, fontWeight: 700 }}>Group Bag ({group.item_count})</h2>
            <span className="badge badge-neutral">{group.status}</span>
          </div>
          {group.items.length === 0 ? (
            <div style={{ fontSize: 13, color: "var(--ink-muted)" }}>No dishes added yet. Be the first!</div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
              {group.items.map((item) => (
                <div key={item.id} className="bill-row">
                  <span>
                    <strong>{item.participant_name}:</strong> {item.quantity} × {item.dish_name}
                  </span>
                  <span>₹{item.line_total}</span>
                </div>
              ))}
              <div className="bill-row total">
                <span>Subtotal</span>
                <span>₹{group.subtotal}</span>
              </div>
            </div>
          )}
          <div style={{ fontSize: 12, color: "var(--ink-muted)" }}>
            When the host imports this group order, every item is automatically re-checked against the host&apos;s
            dietary and allergen guardrails.
          </div>
        </div>
      </div>
    </div>
  );
}
