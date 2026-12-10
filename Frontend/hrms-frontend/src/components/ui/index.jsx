// Purpose: Barrel export of shared design-system UI primitives (Button, Card, Field, Select, Badge, Table, etc.).
// Connected files: ./ui.css, ./CustomSelect.jsx, ./CustomDatePicker.jsx, ./SearchInput.jsx, ThemeProvider.jsx.

/**
 * Shared UI primitives for the La Esfera HRMS.
 *
 *   import { Button, Card, Stat, Field, Input, Badge, Table } from "../../components/ui";
 *
 * Every component reads its colours from tokens.css, so all of it responds
 * to the light/dark switch with no extra work in the page.
 */
import "./ui.css";
import { useTheme } from "../../theme/ThemeProvider";

/* --- Button -------------------------------------------------------------- */
// Purpose: Styled button supporting variant, size, block layout, and loading spinner state.
// Inputs: { children, variant, size, block, loading, disabled, type, className, ...rest }.
// Outputs: <button> element.
export function Button({
  children,
  variant = "primary",
  size = "md",
  block = false,
  loading = false,
  disabled = false,
  type = "button",
  className = "",
  ...rest
}) {
  const classes = [
    "ui-btn",
    `ui-btn--${variant}`,
    `ui-btn--${size}`,
    block ? "ui-btn--block" : "",
    className,
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <button type={type} className={classes} disabled={disabled || loading} {...rest}>
      {loading && <span className="ui-btn__spinner" aria-hidden="true" />}
      {children}
    </button>
  );
}

/* --- Card ---------------------------------------------------------------- */
// Purpose: Elevated card surface with optional padding and interactive hover state.
// Inputs: { children, padded, interactive, className, ...rest }.
// Outputs: <div> card container.
export function Card({ children, padded = false, interactive = false, className = "", ...rest }) {
  const classes = [
    "ui-card",
    padded ? "ui-card--pad" : "",
    interactive ? "ui-card--interactive" : "",
    className,
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <div className={classes} {...rest}>
      {children}
    </div>
  );
}

// Purpose: Header row inside a Card with title, optional subtitle, and action slot.
export function CardHeader({ title, subtitle, action }) {
  return (
    <div className="ui-card__header">
      <div>
        <div className="ui-card__title">{title}</div>
        {subtitle && <div className="ui-card__subtitle">{subtitle}</div>}
      </div>
      {action}
    </div>
  );
}

// Purpose: Body wrapper inside a Card.
export function CardBody({ children, className = "" }) {
  return <div className={`ui-card__body ${className}`.trim()}>{children}</div>;
}

/* --- Stat ---------------------------------------------------------------- */
// Purpose: KPI stat tile wrapped in a Card with fallback dash for empty values.
// Inputs: { label, value, hint }. Outputs: Card stat tile.
export function Stat({ label, value, hint }) {
  const isEmpty = value === null || value === undefined || value === "";

  return (
    <Card>
      <div className="ui-stat">
        <span className="ui-stat__label">{label}</span>
        <span className={`ui-stat__value ${isEmpty ? "ui-stat__value--empty" : ""}`.trim()}>
          {isEmpty ? "—" : value}
        </span>
        {hint && <span className="ui-stat__hint">{hint}</span>}
      </div>
    </Card>
  );
}

/* --- Form fields --------------------------------------------------------- */
// Purpose: Form field wrapper displaying label, required asterisk, control children, and error/hint text.
export function Field({ label, htmlFor, required = false, error, hint, children }) {
  return (
    <div className="ui-field">
      {label && (
        <label className="ui-field__label" htmlFor={htmlFor}>
          {label}
          {required && <span className="ui-field__required" aria-hidden="true">*</span>}
        </label>
      )}
      {children}
      {error && <span className="ui-field__error" role="alert">{error}</span>}
      {!error && hint && <span className="ui-field__hint">{hint}</span>}
    </div>
  );
}

// Purpose: Styled text input with aria-invalid binding.
export function Input({ invalid = false, className = "", ...rest }) {
  return (
    <input
      className={`ui-input ${className}`.trim()}
      aria-invalid={invalid || undefined}
      {...rest}
    />
  );
}

// Purpose: Styled multiline textarea with aria-invalid binding.
export function Textarea({ invalid = false, className = "", ...rest }) {
  return (
    <textarea
      className={`ui-textarea ${className}`.trim()}
      aria-invalid={invalid || undefined}
      {...rest}
    />
  );
}

// CustomSelect wrapper preserving native Select prop signature.
import CustomSelectComponent from "./CustomSelect";

// Purpose: Styled select wrapper delegating options and selection handling to CustomSelectComponent.
export function Select({ invalid = false, className = "", children, ...rest }) {
  return (
    <CustomSelectComponent
      invalid={invalid}
      className={`ui-select ${className}`.trim()}
      {...rest}
    >
      {children}
    </CustomSelectComponent>
  );
}

/* --- Status -------------------------------------------------------------- */
/** Maps whatever the API returns onto the app's five known states. */
export function normaliseStatus(raw) {
  const value = String(raw || "").toLowerCase().trim();
  if (["present", "p", "in", "checked in", "active"].includes(value)) return "present";
  if (["late", "l", "delayed"].includes(value)) return "late";
  if (["absent", "a", "missing"].includes(value)) return "absent";
  if (["leave", "on leave", "holiday", "off"].includes(value)) return "leave";
  if (["pending", "awaiting", "requested", "submitted"].includes(value)) return "pending";
  return "neutral";
}

// Purpose: Render a status pill badge colored from normalized attendance/leave status text.
export function Badge({ status, children, className = "" }) {
  const tone = normaliseStatus(status ?? children);
  return (
    <span className={`ui-badge ui-badge--${tone} ${className}`.trim()}>
      <span className={`ui-dot ui-dot--${tone}`} aria-hidden="true" />
      {children}
    </span>
  );
}

// Purpose: Render a compact colored status indicator dot.
export function StatusDot({ status }) {
  return <span className={`ui-dot ui-dot--${normaliseStatus(status)}`} aria-hidden="true" />;
}

/* --- Table --------------------------------------------------------------- */
// Purpose: Responsive horizontal scroll wrapper around a design-system table.
export function Table({ children, className = "" }) {
  return (
    <div className="ui-table-wrap">
      <table className={`ui-table ${className}`.trim()}>{children}</table>
    </div>
  );
}

/* --- States -------------------------------------------------------------- */
// Purpose: Centered empty-state panel with optional icon, message body, and action button.
export function EmptyState({ icon, title, children, action }) {
  return (
    <div className="ui-empty">
      {icon && <div className="ui-empty__icon" aria-hidden="true">{icon}</div>}
      <div className="ui-empty__title">{title}</div>
      {children && <p className="ui-empty__body">{children}</p>}
      {action}
    </div>
  );
}

// Purpose: Loading spinner with optional accessible label text.
export function Spinner({ size = "md", label }) {
  if (!label) return <span className={`ui-spinner ui-spinner--${size}`} role="status" aria-label="Loading" />;

  return (
    <div className="ui-spinner-wrap" role="status">
      <span className={`ui-spinner ui-spinner--${size}`} />
      <span>{label}</span>
    </div>
  );
}

// Purpose: Animated shimmer placeholder skeleton bar for loading UI states.
export function Skeleton({ width = "100%", height = 16, radius, style = {} }) {
  return (
    <span
      className="ui-skeleton"
      style={{ display: "block", width, height, borderRadius: radius, ...style }}
      aria-hidden="true"
    />
  );
}

/* --- Theme toggle -------------------------------------------------------- */
// Purpose: Retained no-op export after standardizing on a single light theme.
export function ThemeToggle() {
  return null;
}


/* --- Enterprise Custom Controls ------------------------------------------ */
export { default as CustomSelect } from "./CustomSelect";
export { default as CustomDatePicker } from "./CustomDatePicker";
export { SearchInput } from "./SearchInput";

