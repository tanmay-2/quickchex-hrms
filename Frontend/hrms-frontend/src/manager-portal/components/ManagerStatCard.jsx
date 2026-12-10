// KPI statistic card displaying a title, metric value, optional icon, trend, subtitle, badge, and status indicator.
// Connected styles: ./ManagerStatCard.css.

import React from "react";
import { ArrowUpRight, ArrowDownRight } from "lucide-react";
import "./ManagerStatCard.css";

// Purpose: Renders a responsive KPI stat card with desktop footer details and compact mobile layout.
// Props: title (node), value (node), subtitle (node), icon (Component), trend (node),
//        trendType ("up"|"down"|"neutral"), badge (node), variant ("primary"|"success"|"warning"|"danger"|"info"),
//        indicator (boolean), onClick (function).
// Output: JSX stat card element.
export const ManagerStatCard = ({
  title,
  value,
  subtitle,
  icon: Icon,
  trend,
  trendType = "neutral", // 'up' | 'down' | 'neutral'
  badge,
  variant = "primary", // 'primary' | 'success' | 'warning' | 'danger' | 'info'
  indicator = false,
  onClick,
}) => {
  return (
    <div
      onClick={onClick}
      className={`mp-stat-card variant-${variant} ${onClick ? "clickable" : ""}`}
    >
      {/* Active status ring indicator shown on mobile top-right */}
      {indicator && (
        <div className="mp-stat-top-indicator" aria-hidden="true">
          <div className="mp-stat-target-ring">
            <div className="mp-stat-target-dot" />
          </div>
        </div>
      )}

      {/* Main card row: Icon and primary metric */}
      <div className="mp-stat-content-row">
        {Icon && (
          <div className="mp-stat-icon-wrap">
            <Icon size={20} className="mp-stat-icon" />
          </div>
        )}

        <div className="mp-stat-info">
          <span className="mp-stat-title">{title}</span>
          <div className="mp-stat-value">{value}</div>
        </div>
      </div>

      {/* Footer info: Subtitle, trend, and badge (hidden on mobile via CSS) */}
      {(subtitle || trend || badge) && (
        <div className="mp-stat-footer">
          {subtitle && <span className="mp-stat-subtitle">{subtitle}</span>}

          {trend && (
            <div className={`mp-stat-trend trend-${trendType}`}>
              {trendType === "up" && <ArrowUpRight size={14} />}
              {trendType === "down" && <ArrowDownRight size={14} />}
              {trend}
            </div>
          )}

          {badge && <span className="mp-stat-badge">{badge}</span>}
        </div>
      )}
    </div>
  );
};

