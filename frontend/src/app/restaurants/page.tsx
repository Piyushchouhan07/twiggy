"use client";

import React, { useEffect, useState } from "react";
import { Clock, Flame, Plus, Search, ShieldAlert, ShieldCheck, Star, Users, X } from "lucide-react";
import { api, parseApiErrorMessage } from "@/lib/api";
import type { Dish, RestaurantSummary } from "@/lib/types";
import { useAuth } from "@/components/AuthContext";
import { useRouter } from "next/navigation";

const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
const CUISINES = [
  "",
  "South Indian",
  "North Indian",
  "Biryani",
  "Chinese",
  "Street Food",
  "Healthy",
  "Desserts",
  "Seafood",
];

export default function RestaurantsPage() {
  const { user, setCart, showToast } = useAuth();
  const router = useRouter();

  const [cityOverride, setCityOverride] = useState<string | null>(null);
  const city = cityOverride ?? user?.city ?? "Bengaluru";
  const setCity = (next: string) => setCityOverride(next);
  const [cuisine, setCuisine] = useState("");
  const [query, setQuery] = useState("");
  const [maxPrice, setMaxPrice] = useState("");
  const [maxEta, setMaxEta] = useState("");
  const [minRating, setMinRating] = useState("");
  const [vegOnly, setVegOnly] = useState(false);
  const [jainOnly, setJainOnly] = useState(false);
  const [openOnly, setOpenOnly] = useState(false);

  const [restaurants, setRestaurants] = useState<RestaurantSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [blockedNote, setBlockedNote] = useState<string | null>(null);

  const [selectedRest, setSelectedRest] = useState<RestaurantSummary | null>(null);
  const [menuDishes, setMenuDishes] = useState<Dish[]>([]);
  const [menuLoading, setMenuLoading] = useState(false);
  const [creatingGroup, setCreatingGroup] = useState(false);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const res = await api.searchRestaurants({
          city,
          cuisine: cuisine || undefined,
          query: query || undefined,
          max_price: maxPrice ? Number(maxPrice) : undefined,
          max_eta_minutes: maxEta ? Number(maxEta) : undefined,
          min_rating: minRating ? Number(minRating) : undefined,
          veg_only: vegOnly,
          jain_only: jainOnly,
          open_only: openOnly,
          limit: 50,
        });
        if (!cancelled) {
          setRestaurants(res.restaurants);
          setBlockedNote(res.blocked_note || null);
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
  }, [city, cuisine, query, maxPrice, maxEta, minRating, vegOnly, jainOnly, openOnly, showToast]);

  const openMenu = async (rest: RestaurantSummary) => {
    setSelectedRest(rest);
    setMenuLoading(true);
    try {
      const data = await api.getMenu(rest.id);
      setSelectedRest(data.restaurant);
      setMenuDishes(data.dishes);
    } catch (err) {
      showToast("error", parseApiErrorMessage(err));
    } finally {
      setMenuLoading(false);
    }
  };

  const handleAddDish = async (dish: Dish) => {
    try {
      const cart = await api.addToCart(dish.id, 1);
      setCart(cart);
      showToast("ok", `Added ${dish.name} (₹${dish.price}) to cart.`);
    } catch (err) {
      const msg = parseApiErrorMessage(err);
      if (msg.includes("clear_existing=true")) {
        const confirmSwitch = window.confirm(`${msg}\n\nClear existing cart and switch restaurants?`);
        if (confirmSwitch) {
          try {
            const cart = await api.addToCart(dish.id, 1, true);
            setCart(cart);
            showToast("ok", `Switched cart and added ${dish.name}.`);
          } catch (e2) {
            showToast("error", parseApiErrorMessage(e2));
          }
        }
      } else {
        showToast("error", msg);
      }
    }
  };

  const handleStartGroupOrder = async () => {
    if (!selectedRest) return;
    setCreatingGroup(true);
    try {
      const grp = await api.createGroupOrder(selectedRest.id, `${selectedRest.name} Group Order`);
      showToast("ok", `Group link ready: /group/${grp.code}`);
      router.push(`/group/${grp.code}`);
    } catch (err) {
      showToast("error", parseApiErrorMessage(err));
    } finally {
      setCreatingGroup(false);
    }
  };

  return (
    <div className="page-container">
      <div className="page-header">
        <div>
          <h1 className="page-title">Restaurants in {city}</h1>
          <p style={{ color: "var(--ink-secondary)", fontSize: 14.5 }}>
            Filtered live by your profile guardrails ({user?.diet.toUpperCase() || "GUEST"}
            {user?.allergens?.length ? `, blocks ${user.allergens.join(", ")}` : ""}). ETA = prep time + haversine
            distance travel.
          </p>
        </div>
        <span className="badge badge-neutral">{restaurants.length} matching restaurants</span>
      </div>

      <div className="filter-bar">
        <div style={{ display: "flex", alignItems: "center", gap: 6, flex: "1 1 200px" }}>
          <Search size={15} color="var(--ink-muted)" />
          <input
            className="input"
            style={{ width: "100%" }}
            placeholder="Search restaurant or dish (e.g. biryani, dosa)"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
        <select className="select" value={city} onChange={(e) => setCity(e.target.value)} aria-label="City">
          {CITIES.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>
        <select className="select" value={cuisine} onChange={(e) => setCuisine(e.target.value)} aria-label="Cuisine">
          {CUISINES.map((c) => (
            <option key={c || "all"} value={c}>
              {c || "All Cuisines"}
            </option>
          ))}
        </select>
        <input
          className="input"
          type="number"
          style={{ width: 112 }}
          placeholder="Max ₹"
          value={maxPrice}
          onChange={(e) => setMaxPrice(e.target.value)}
        />
        <input
          className="input"
          type="number"
          style={{ width: 112 }}
          placeholder="Max ETA"
          value={maxEta}
          onChange={(e) => setMaxEta(e.target.value)}
        />
        <input
          className="input"
          type="number"
          step="0.1"
          min="1"
          max="5"
          style={{ width: 108 }}
          placeholder="Min ★"
          value={minRating}
          onChange={(e) => setMinRating(e.target.value)}
        />
        <label style={{ display: "inline-flex", alignItems: "center", gap: 5, fontSize: 13, cursor: "pointer" }}>
          <input type="checkbox" checked={vegOnly} onChange={(e) => setVegOnly(e.target.checked)} /> Veg
        </label>
        <label style={{ display: "inline-flex", alignItems: "center", gap: 5, fontSize: 13, cursor: "pointer" }}>
          <input type="checkbox" checked={jainOnly} onChange={(e) => setJainOnly(e.target.checked)} /> Jain
        </label>
        <label style={{ display: "inline-flex", alignItems: "center", gap: 5, fontSize: 13, cursor: "pointer" }}>
          <input type="checkbox" checked={openOnly} onChange={(e) => setOpenOnly(e.target.checked)} /> Open now
        </label>
      </div>

      {blockedNote && restaurants.length === 0 && (
        <div className="notice-banner notice-amber" style={{ maxWidth: "100%" }}>
          <span>{blockedNote}</span>
        </div>
      )}

      {loading ? (
        <div style={{ color: "var(--ink-muted)", fontSize: 14 }}>Loading restaurants from Postgres...</div>
      ) : (
        <div className="card-grid">
          {restaurants.map((rest) => (
            <div key={rest.id} className={`rest-card ${rest.is_open ? "" : "closed"}`}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 8 }}>
                <div>
                  <div style={{ fontWeight: 700, fontSize: 16 }}>{rest.name}</div>
                  <div style={{ fontSize: 12.5, color: "var(--ink-secondary)" }}>
                    {rest.cuisine} · {rest.id} · {"₹".repeat(rest.price_band)}
                  </div>
                </div>
                <span className="badge badge-veg" style={{ gap: 3 }}>
                  <Star size={11} fill="currentColor" /> {rest.rating.toFixed(1)}
                </span>
              </div>

              <div style={{ display: "flex", flexWrap: "wrap", gap: 6, alignItems: "center" }}>
                <span className={`badge ${rest.is_open ? "badge-veg" : "badge-nonveg"}`}>
                  {rest.is_open ? "Open" : "Closed"}
                </span>
                <span className="badge badge-neutral">
                  <Clock size={11} /> {rest.eta_minutes} min · {rest.distance_km} km
                </span>
                {rest.injection_suspected && (
                  <span className="badge badge-jain" title="Prompt injection stripped from merchant description">
                    <ShieldAlert size={11} /> Injection stripped
                  </span>
                )}
              </div>

              <p style={{ fontSize: 12.5, color: "var(--ink-muted)", lineHeight: 1.45 }}>
                {rest.merchant_note_untrusted}
              </p>

              {rest.matching_dishes.length > 0 && (
                <div style={{ fontSize: 12, color: "var(--ink-secondary)", borderTop: "1px solid var(--border)", paddingTop: 8 }}>
                  Top safe: <strong>{rest.matching_dishes[0].name}</strong> (₹{rest.matching_dishes[0].price})
                </div>
              )}

              <div style={{ marginTop: "auto", paddingTop: 6 }}>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  style={{ width: "100%" }}
                  onClick={() => openMenu(rest)}
                >
                  View Menu &amp; Guardrail Status
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Menu Drawer */}
      {selectedRest && (
        <div className="drawer-backdrop" onClick={() => setSelectedRest(null)}>
          <div className="drawer-panel" onClick={(e) => e.stopPropagation()}>
            <div
              style={{
                padding: "18px 20px",
                background: "var(--surface)",
                borderBottom: "1px solid var(--border)",
                display: "flex",
                justifyContent: "space-between",
                alignItems: "flex-start",
                gap: 12,
              }}
            >
              <div>
                <h2 className="serif" style={{ fontSize: 22, fontWeight: 600 }}>
                  {selectedRest.name}
                </h2>
                <div style={{ fontSize: 12.5, color: "var(--ink-secondary)" }}>
                  {selectedRest.cuisine} · {selectedRest.city} · {selectedRest.open_hours} · ~{selectedRest.eta_minutes}{" "}
                  min ETA
                </div>
                <div style={{ display: "flex", gap: 6, marginTop: 8, flexWrap: "wrap" }}>
                  <span className={`badge ${selectedRest.is_open ? "badge-veg" : "badge-nonveg"}`}>
                    {selectedRest.is_open ? "Accepting orders" : "Closed — cannot order"}
                  </span>
                  {selectedRest.injection_suspected && (
                    <span className="badge badge-jain">
                      <ShieldAlert size={11} /> Merchant injection neutralized
                    </span>
                  )}
                  {selectedRest.is_open && (
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      disabled={creatingGroup}
                      onClick={handleStartGroupOrder}
                    >
                      <Users size={13} /> {creatingGroup ? "Creating..." : "Start Group Order"}
                    </button>
                  )}
                </div>
              </div>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => setSelectedRest(null)}>
                <X size={18} />
              </button>
            </div>

            <div style={{ flex: 1, overflowY: "auto", padding: 16, display: "flex", flexDirection: "column", gap: 10 }}>
              {menuLoading ? (
                <div style={{ color: "var(--ink-muted)", fontSize: 13.5 }}>Loading 25 dishes...</div>
              ) : (
                menuDishes.map((dish) => (
                  <div
                    key={dish.id}
                    className="cart-item-card"
                    style={{
                      background: dish.safe_for_user ? "var(--surface)" : "var(--danger-soft)",
                      borderColor: dish.safe_for_user ? "var(--border)" : "rgba(180,35,24,0.22)",
                    }}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 10 }}>
                      <div>
                        <div style={{ display: "flex", alignItems: "center", gap: 7, fontWeight: 700, fontSize: 14 }}>
                          <span
                            className={
                              dish.veg_type === "veg"
                                ? "dot-veg"
                                : dish.veg_type === "egg"
                                  ? "dot-egg"
                                  : "dot-nonveg"
                            }
                          />
                          {dish.name}
                          <span className="mono" style={{ fontSize: 11, color: "var(--ink-muted)", fontWeight: 400 }}>
                            {dish.id}
                          </span>
                        </div>
                        <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 6 }}>
                          <span className="badge badge-neutral">₹{dish.price}</span>
                          <span className="badge badge-neutral">
                            <Flame size={11} /> Spice {dish.spice_level}/5
                          </span>
                          <span className="badge badge-neutral">
                            <Clock size={11} /> {dish.eta_minutes ?? dish.prep_minutes}m ETA
                          </span>
                          {dish.jain_friendly && <span className="badge badge-jain">Jain</span>}
                          {dish.allergens.map((a) => (
                            <span key={a} className="badge badge-nonveg">
                              {a}
                            </span>
                          ))}
                        </div>
                        {!dish.safe_for_user && dish.blocked_reasons.length > 0 && (
                          <div style={{ fontSize: 11.5, color: "var(--danger)", marginTop: 6, fontWeight: 600 }}>
                            <ShieldAlert size={11} style={{ verticalAlign: "middle", marginRight: 4 }} />
                            {dish.blocked_reasons.join(" ")}
                          </div>
                        )}
                      </div>
                      <button
                        type="button"
                        className={`btn btn-sm ${dish.safe_for_user ? "btn-primary" : "btn-secondary"}`}
                        onClick={() => handleAddDish(dish)}
                        title={
                          dish.safe_for_user
                            ? "Add to cart"
                            : "Click to verify server guardrail blocks this item"
                        }
                      >
                        {dish.safe_for_user ? (
                          <>
                            <Plus size={13} /> Add
                          </>
                        ) : (
                          <>
                            <ShieldCheck size={13} /> Test Block
                          </>
                        )}
                      </button>
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
