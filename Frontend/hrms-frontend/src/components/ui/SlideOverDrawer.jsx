// Purpose: Reusable right-side slide-over drawer modal (covering ~42% width by default).
// Connected styles: ./SlideOverDrawer.css. Used by admin/employee detail panels for side workflows.

import React, { useEffect } from "react";
import { PiXBold } from "react-icons/pi";
import "./SlideOverDrawer.css";

// Purpose: Render a portal-free right slide-over drawer with Escape key and backdrop dismissal.
// Inputs: { isOpen, onClose, title, subtitle, width, children }.
// Outputs: Drawer overlay JSX when open, or null when closed.
export default function SlideOverDrawer({
  isOpen,
  onClose,
  title,
  subtitle,
  width = "42%",
  children,
}) {
  // Lock body scroll and register Escape key handler while the drawer is open.
  useEffect(() => {
    // Close drawer when Escape key is pressed.
    const handleKeyDown = (e) => {
      if (e.key === "Escape" && isOpen) {
        onClose();
      }
    };
    if (isOpen) {
      document.body.style.overflow = "hidden";
      window.addEventListener("keydown", handleKeyDown);
    }
    return () => {
      document.body.style.overflow = "";
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [isOpen, onClose]);

  // Do not mount overlay markup when closed.
  if (!isOpen) return null;

  return (
    <div className="drawer-backdrop" onClick={onClose}>
      {/* Stop click propagation inside panel so clicking drawer content does not close it */}
      <div
        className="drawer-panel"
        style={{ width }}
        onClick={(e) => e.stopPropagation()}
      >
        {/* Drawer Header */}
        <div className="drawer-header">
          <div className="drawer-header-copy">
            <h3 className="drawer-title">{title}</h3>
            {subtitle && <p className="drawer-subtitle">{subtitle}</p>}
          </div>
          <button type="button" className="drawer-close-btn" onClick={onClose} aria-label="Close drawer">
            <PiXBold />
          </button>
        </div>

        {/* Drawer Body Content */}
        <div className="drawer-content">{children}</div>
      </div>
    </div>
  );
}
