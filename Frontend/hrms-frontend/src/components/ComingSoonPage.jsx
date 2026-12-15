import React, { useContext } from "react";
import { Clock } from "lucide-react";
import { DashboardShell, DashboardShellContext } from "./header/DashboardHeader";

/**
 * Reusable Coming Soon placeholder page for temporarily disabled modules.
 */
export default function ComingSoonPage({
  title = "Coming Soon",
  subtitle = "This module is currently under development and will be available soon.",
}) {
  const isInsideShell = useContext(DashboardShellContext);

  const content = (
    <div
      style={{
        minHeight: "65vh",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        padding: "32px 16px",
      }}
    >
      <div
        style={{
          maxWidth: "460px",
          width: "100%",
          background: "#ffffff",
          border: "1px solid #e2e8f0",
          borderRadius: "20px",
          padding: "40px 32px",
          textAlign: "center",
          boxShadow: "0 10px 30px rgba(15, 23, 42, 0.06)",
        }}
      >
        <div
          style={{
            width: "64px",
            height: "64px",
            borderRadius: "18px",
            background: "linear-gradient(135deg, #f3e8ff 0%, #ede9fe 100%)",
            color: "#6d28d9",
            display: "inline-flex",
            alignItems: "center",
            justifyContent: "center",
            marginBottom: "20px",
          }}
        >
          <Clock size={30} />
        </div>

        <div
          style={{
            display: "inline-block",
            padding: "4px 12px",
            borderRadius: "999px",
            background: "#f5f3ff",
            color: "#6d28d9",
            fontSize: "12px",
            fontWeight: 700,
            letterSpacing: "0.06em",
            textTransform: "uppercase",
            marginBottom: "12px",
          }}
        >
          Coming Soon
        </div>

        <h2
          style={{
            margin: "0 0 10px",
            fontSize: "24px",
            fontWeight: 700,
            color: "#0f172a",
          }}
        >
          {title}
        </h2>

        <p
          style={{
            margin: 0,
            fontSize: "14px",
            lineHeight: 1.6,
            color: "#64748b",
          }}
        >
          {subtitle}
        </p>
      </div>
    </div>
  );

  if (!isInsideShell) {
    return <DashboardShell customTitle={title}>{content}</DashboardShell>;
  }

  return content;
}
