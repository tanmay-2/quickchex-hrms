// ==============================================================================
// QUICKCHEX HRMS WEB FRONTEND - SEARCHINPUT.JSX
// Path: Frontend/hrms-frontend/src/components/ui/SearchInput.jsx
// Purpose: Reusable UI component 'SearchInput' rendering structured interface controls and visual layouts.
// Connected Styles:
//   • ./SearchInput.css (single-bordered wrapper, input reset, clear button, dark theme)
// UI Components:
//   • <SearchInput /> (named and default export)
// Key Functions & Handlers:
//   • handleClear()
// ==============================================================================

import React from "react";
import { Search, X } from "lucide-react";
import "./SearchInput.css";

/**
 * SearchInput
 * Purpose: Standardized single-bordered search input primitive with optional icon and clear button.
 * Props / Inputs:
 *   - value, onChange, onClear: Controlled input value and change/clear handlers.
 *   - placeholder, className, inputClassName, icon, clearable, disabled, autoFocus, id, name, ariaLabel, ...rest.
 * Outputs: Styled search input wrapper with an accessible text input and conditional clear button.
 */
export function SearchInput({
  value = "",
  onChange,
  onClear,
  placeholder = "Search...",
  className = "",
  inputClassName = "",
  icon: Icon = null,
  clearable = true,
  disabled = false,
  autoFocus = false,
  id,
  name,
  ariaLabel,
  ...rest
}) {
  /**
   * Clears the search query by calling `onClear`, or falling back to a synthetic empty `onChange`.
   * Inputs: None.
   * Outputs: Invokes `onClear()` or `onChange({ target: { value: "" } })`.
   */
  const handleClear = () => {
    if (onClear) {
      onClear();
    } else if (onChange) {
      onChange({ target: { value: "" } });
    }
  };

  return (
    <div className={`ui-search-input ${className}`.trim()}>
      {/* Optional leading icon slot (styled via .ui-search-input__icon) */}
      {Icon && <Icon className="ui-search-input__icon" size={16} aria-hidden="true" />}
      {/* Controlled search text input */}
      <input
        type="text"
        id={id}
        name={name}
        value={value}
        onChange={onChange}
        placeholder={placeholder}
        disabled={disabled}
        autoFocus={autoFocus}
        aria-label={ariaLabel || placeholder}
        className={`ui-search-input__field ${inputClassName}`.trim()}
        {...rest}
      />
      {/* Clear button rendered when clearable and input has a non-empty value */}
      {clearable && Boolean(value) && (
        <button
          type="button"
          onClick={handleClear}
          className="ui-search-input__clear"
          aria-label="Clear search"
          title="Clear search"
        >
          <X size={14} />
        </button>
      )}
    </div>
  );
}

export default SearchInput;
