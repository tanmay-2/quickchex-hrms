// Reusable status pill badge for the Manager Portal.
// Connected styles: relies on .mp-badge, .mp-badge-<type>, .mp-badge-<size>, .mp-badge-dot, and .mp-badge-text CSS classes.

import React from "react";

// Purpose: Renders a color-coded status badge pill with optional status dot and capitalized text.
// Props: variant ("pending"|"present"|"approved"|"success"|"late"|"warning"|"absent"|"rejected"|"danger"|"leave"|"info"|"brand"|"purple"|"default"),
//        children (node|string), dot (boolean), size ("sm"|"md"|"lg"), className (string), style (object).
// Output: JSX span badge element.
export const ManagerBadge = ({
  variant = "default",
  children,
  dot = false,
  size = "md",
  className = "",
  style = {},
}) => {
  const norm = (variant || "default").toString().trim().toLowerCase();

  // Map incoming variant aliases to standard badge CSS suffixes
  let badgeType = "default";
  if (norm.includes("pend")) {
    badgeType = "pending";
  } else if (norm.includes("appr") || norm.includes("present") || norm === "success" || norm === "active") {
    badgeType = "present";
  } else if (norm.includes("late") || norm === "warning" || norm === "warn") {
    badgeType = "late";
  } else if (norm.includes("rej") || norm.includes("absent") || norm === "danger" || norm === "error") {
    badgeType = "rejected";
  } else if (norm.includes("leave") || norm === "info") {
    badgeType = "leave";
  } else if (norm.includes("brand") || norm.includes("purple")) {
    badgeType = "brand";
  } else {
    badgeType = "default";
  }

  // Purpose: Capitalizes the first letter of plain string badge labels.
  // Inputs: text (any).
  // Output: Capitalized string when text is a string, otherwise returns text unchanged.
  const formatText = (text) => {
    if (typeof text !== "string") return text;
    if (!text) return "";
    return text.charAt(0).toUpperCase() + text.slice(1);
  };

  return (
    <span
      className={`mp-badge mp-badge-${badgeType} mp-badge-${size} ${className}`.trim()}
      style={style}
    >
      {/* Optional leading status dot */}
      {dot && <span className="mp-badge-dot" />}
      {typeof children === "string" ? (
        <span className="mp-badge-text">{formatText(children)}</span>
      ) : (
        children
      )}
    </span>
  );
};
