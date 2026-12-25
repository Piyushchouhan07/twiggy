"use client";

import React, { useState } from "react";
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronRight, Loader2, ShieldAlert, Wrench } from "lucide-react";
import type { ToolCallTrace } from "@/lib/types";

export function ToolTraceList({ traces }: { traces: ToolCallTrace[] }) {
  if (!traces || traces.length === 0) return null;
  return (
    <div className="tool-trace-list" aria-label="MCP tool calls">
      {traces.map((t) => (
        <ToolTraceItem key={t.id} trace={t} />
      ))}
    </div>
  );
}

function ToolTraceItem({ trace }: { trace: ToolCallTrace }) {
  const [open, setOpen] = useState(false);
  const running = trace.status === "running";
  const isError = !running && trace.ok === false;
  const isGuard = Boolean(trace.guardrail_triggered);

  return (
    <div
      className={`tool-trace-item ${isGuard ? "guardrail" : isError ? "error" : ""}`}
    >
      <button
        type="button"
        className="tool-trace-btn"
        onClick={() => setOpen((o) => !o)}
        id={`tool-trace-${trace.id}`}
      >
        <div className="tool-trace-left">
          {running ? (
            <Loader2 size={14} style={{ animation: "spin 1s linear infinite", color: "var(--accent)" }} />
          ) : isGuard ? (
            <ShieldAlert size={14} color="var(--jain)" />
          ) : isError ? (
            <AlertTriangle size={14} color="var(--danger)" />
          ) : (
            <CheckCircle2 size={14} color="var(--veg)" />
          )}
          <Wrench size={12} color="var(--ink-muted)" />
          <span className="tool-trace-name">{trace.name}</span>
          {isGuard && (
            <span className="badge badge-jain">
              {trace.error_code || "Injection sanitized"}
            </span>
          )}
          {!isGuard && isError && trace.error_code && (
            <span className="badge badge-nonveg">{trace.error_code}</span>
          )}
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 8, flexShrink: 0 }}>
          {typeof trace.duration_ms === "number" && (
            <span className="mono" style={{ fontSize: 11, color: "var(--ink-muted)" }}>
              {trace.duration_ms}ms
            </span>
          )}
          {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
        </div>
      </button>

      {open && (
        <div className="tool-trace-body">
          <div>
            <div style={{ fontSize: 11, fontWeight: 700, color: "var(--ink-muted)", marginBottom: 3 }}>
              Arguments
            </div>
            <pre className="tool-trace-pre">{JSON.stringify(trace.args, null, 2)}</pre>
          </div>
          {trace.result && (
            <div>
              <div style={{ fontSize: 11, fontWeight: 700, color: "var(--ink-muted)", marginBottom: 3 }}>
                MCP Response
              </div>
              <pre className="tool-trace-pre">
                {JSON.stringify(trace.result, null, 2).slice(0, 2400)}
              </pre>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
