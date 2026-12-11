import React from "react";

export type DemoRole = "student" | "staff";

const STORAGE_KEY = "coffee-demo-role";

const DEMO_USERS: Record<DemoRole, { userId: string; userName: string }> = {
  student: { userId: "demo-student", userName: "Demo Student" },
  staff: { userId: "dev-user", userName: "Demo Staff" },
};

export const isDemoMode = __DEMO_MODE__;

export function getDemoRole(): DemoRole {
  const fromUrl = new URLSearchParams(window.location.search).get("as");
  if (fromUrl === "student" || fromUrl === "staff") {
    try {
      localStorage.setItem(STORAGE_KEY, fromUrl);
    } catch {
      // storage unavailable; URL still decides
    }
    return fromUrl;
  }
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (stored === "student" || stored === "staff") return stored;
  } catch {
    // ignore
  }
  return "student";
}

export function getDemoUser(role: DemoRole) {
  return DEMO_USERS[role];
}

function switchTo(role: DemoRole) {
  try {
    localStorage.setItem(STORAGE_KEY, role);
  } catch {
    // ignore
  }
  window.location.href = `/app/?as=${role}`;
}

export function DemoBar({ role }: { role: DemoRole }) {
  const button = (target: DemoRole, label: string) => (
    <button
      type="button"
      onClick={() => switchTo(target)}
      aria-pressed={role === target}
      style={{
        border: "none",
        borderRadius: 999,
        padding: "6px 14px",
        font: "600 13px system-ui, sans-serif",
        cursor: role === target ? "default" : "pointer",
        background: role === target ? "#dcae68" : "transparent",
        color: role === target ? "#3b2418" : "#f3e7d3",
      }}
    >
      {label}
    </button>
  );

  return (
    <div
      role="region"
      aria-label="Demo controls"
      style={{
        position: "fixed",
        left: "50%",
        bottom: 12,
        transform: "translateX(-50%)",
        zIndex: 10000,
        display: "flex",
        alignItems: "center",
        gap: 6,
        padding: "6px 8px 6px 14px",
        borderRadius: 999,
        background: "rgba(43, 26, 18, 0.92)",
        boxShadow: "0 4px 16px rgba(0,0,0,0.25)",
        color: "#f3e7d3",
        font: "13px system-ui, sans-serif",
        maxWidth: "calc(100vw - 32px)",
      }}
    >
      <span style={{ whiteSpace: "nowrap" }}>Demo · view as</span>
      {button("student", "Student")}
      {button("staff", "Staff")}
    </div>
  );
}
