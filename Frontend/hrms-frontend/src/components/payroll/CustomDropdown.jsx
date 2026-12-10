// Purpose: Reusable accessible dropdown selector used across payroll pages.
// Connects to: Frontend/hrms-frontend/src/components/payroll/PayrollUIFix.css and payroll management views.

import React, {
  useEffect,
  useRef,
  useState,
} from "react";
import {
  Check,
  ChevronDown,
} from "lucide-react";

// Purpose: Render a custom accessible dropdown with optional field label and leading icon.
// Inputs: { label, value, placeholder, options, onChange, icon }.
// Outputs: JSX wrapper containing the label, trigger button, and listbox option menu.
const CustomDropdown = ({
  label,
  value,
  placeholder = "Select",
  options = [],
  onChange,
  icon: Icon,
}) => {
  // Track open/closed menu visibility and root wrapper ref for outside clicks.
  const [open, setOpen] =
    useState(false);

  const rootRef =
    useRef(null);

  // Convert primitive strings/numbers into uniform { value, label } option entries.
  const normalizedOptions =
    options.map((option) =>
      typeof option === "object"
        ? option
        : {
            value: option,
            label: option,
          }
    );

  // Locate the option object matching the active value.
  const selected =
    normalizedOptions.find(
      (option) =>
        String(option.value) ===
        String(value)
    );

  // Register global mousedown and Escape key listeners while mounted to close the menu.
  useEffect(() => {
    // Close the menu when clicking anywhere outside rootRef.
    const handleOutside = (
      event
    ) => {
      if (
        rootRef.current &&
        !rootRef.current.contains(
          event.target
        )
      ) {
        setOpen(false);
      }
    };

    // Close the menu when the user presses Escape.
    const handleEscape = (
      event
    ) => {
      if (
        event.key === "Escape"
      ) {
        setOpen(false);
      }
    };

    document.addEventListener(
      "mousedown",
      handleOutside
    );

    document.addEventListener(
      "keydown",
      handleEscape
    );

    return () => {
      document.removeEventListener(
        "mousedown",
        handleOutside
      );

      document.removeEventListener(
        "keydown",
        handleEscape
      );
    };
  }, []);

  return (
    <div
      ref={rootRef}
      className={`pay-custom-dropdown ${
        open ? "is-open" : ""
      }`}
    >
      {/* Optional field label shown above the dropdown trigger */}
      {label && (
        <span className="pay-custom-dropdown-label">
          {label}
        </span>
      )}

      {/* Trigger button displaying selected option text or placeholder */}
      <button
        type="button"
        className="pay-custom-dropdown-trigger"
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() =>
          setOpen((current) => !current)
        }
      >
        <span className="pay-custom-dropdown-left">
          {Icon && (
            <Icon
              size={15}
              strokeWidth={1.8}
            />
          )}

          <span
            className={
              !selected
                ? "is-placeholder"
                : ""
            }
          >
            {selected?.label ||
              placeholder}
          </span>
        </span>

        <ChevronDown
          size={14}
          className="pay-custom-dropdown-chevron"
        />
      </button>

      {/* Dropdown listbox rendered only when menu is open */}
      {open && (
        <div
          className="pay-custom-dropdown-menu"
          role="listbox"
        >
          {normalizedOptions.map(
            (option) => {
              const selectedOption =
                String(
                  option.value
                ) === String(value);

              return (
                <button
                  key={String(
                    option.value
                  )}
                  type="button"
                  role="option"
                  aria-selected={
                    selectedOption
                  }
                  className={`pay-custom-dropdown-option ${
                    selectedOption
                      ? "is-selected"
                      : ""
                  }`}
                  onClick={() => {
                    onChange(
                      option.value
                    );

                    setOpen(false);
                  }}
                >
                  <span>
                    {option.label}
                  </span>

                  {selectedOption && (
                    <Check
                      size={14}
                    />
                  )}
                </button>
              );
            }
          )}
        </div>
      )}
    </div>
  );
};

export default CustomDropdown;