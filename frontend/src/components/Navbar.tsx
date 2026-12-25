"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { ClipboardList, MessageSquareText, ShoppingBag, Store, UserCheck } from "lucide-react";
import { useAuth } from "./AuthContext";

export function Navbar() {
  const pathname = usePathname();
  const { user, cart } = useAuth();

  const dietClass =
    user?.diet === "jain"
      ? "badge-jain"
      : user?.diet === "veg"
        ? "badge-veg"
        : user?.diet === "eggetarian"
          ? "badge-egg"
          : "badge-nonveg";

  return (
    <header className="navbar">
      <Link href="/" className="brand">
        <div className="brand-mark">t</div>
        <div className="brand-text">
          <span className="brand-name">Twiggy</span>
          <span className="brand-sub">Genie</span>
        </div>
      </Link>

      <nav className="nav-links" aria-label="Primary navigation">
        <Link href="/" className={`nav-link ${pathname === "/" ? "active" : ""}`}>
          <MessageSquareText size={15} />
          <span>Genie Chat</span>
        </Link>
        <Link
          href="/restaurants"
          className={`nav-link ${pathname.startsWith("/restaurants") ? "active" : ""}`}
        >
          <Store size={15} />
          <span>Restaurants</span>
        </Link>
        <Link
          href="/orders"
          className={`nav-link ${pathname.startsWith("/orders") ? "active" : ""}`}
        >
          <ClipboardList size={15} />
          <span>Orders</span>
        </Link>
        <Link
          href="/profile"
          className={`nav-link ${pathname.startsWith("/profile") ? "active" : ""}`}
        >
          <UserCheck size={15} />
          <span>Profile &amp; MCP</span>
        </Link>
      </nav>

      <div className="nav-right">
        {user && (
          <Link href="/profile" className={`badge ${dietClass}`} title="Active guardrail profile">
            {user.diet.toUpperCase()}
            {user.allergens.length > 0 ? ` · No ${user.allergens.join(", ")}` : ""}
          </Link>
        )}
        <Link href="/" className="btn btn-secondary btn-sm" title="Live cart items">
          <ShoppingBag size={14} />
          <span>{cart?.item_count ?? 0}</span>
        </Link>
      </div>
    </header>
  );
}
