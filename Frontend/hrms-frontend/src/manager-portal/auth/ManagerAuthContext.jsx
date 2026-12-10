// Purpose: React Auth Context providing unified manager session state, storage sync, and logout/profile helpers.
// Connected files: utils/authUtils.js, ManagerProtectedRoute.jsx, managerAuthService.js, App.jsx.

// React state/context hooks and shared global logout helper imports.
import React, { createContext, useContext, useState, useEffect, useCallback } from "react";
import { handleGlobalLogout } from "../../utils/authUtils";

// Internal React context storing manager session, role, token, and actions.
const ManagerAuthContext = createContext(null);

// Purpose: Read localStorage session keys and normalize manager profile fields when role === "manager".
// Inputs: none (reads browser localStorage).
// Outputs: { token, user, role } session snapshot object.
const getUnifiedSession = () => {
  try {
    // Check multiple historical token keys so legacy and unified logins both work.
    const token =
      localStorage.getItem("token") ||
      localStorage.getItem("authToken") ||
      localStorage.getItem("manager_token") ||
      null;

    // Normalize role and parse stored user JSON payload if available.
    const role = (localStorage.getItem("role") || "").trim().toLowerCase();
    const rawUser = localStorage.getItem("user") || localStorage.getItem("manager_user");

    let user = null;
    if (rawUser) {
      try {
        user = JSON.parse(rawUser);
      } catch {
        user = null;
      }
    }

    // Build normalized manager display object only when token and manager role are present.
    if (token && role === "manager") {
      const name =
        user?.name ||
        `${user?.first_name || ""} ${user?.last_name || ""}`.trim() ||
        "Manager User";

      // Compute two-letter fallback avatar initials from the manager's display name.
      const nameParts = name.split(" ").filter(Boolean);
      const initials =
        nameParts.length >= 2
          ? (nameParts[0][0] + nameParts[1][0]).toUpperCase()
          : nameParts[0]
          ? nameParts[0].slice(0, 2).toUpperCase()
          : "MG";

      const formattedUser = {
        ...user,
        id: user?.emp_code || user?.id || localStorage.getItem("emp_code") || "",
        name,
        email: user?.email || localStorage.getItem("loginEmail") || "",
        role: user?.designation || (role === "admin" ? "Administrator" : "Manager"),
        systemRole: role,
        department: user?.department || "Management",
        initials: user?.initials || initials,
        phone: user?.phone || user?.mobile_no || "",
        location: user?.branch_location || "Mumbai Office",
      };

      return { token, user: formattedUser, role };
    }
  } catch (err) {
    console.error("Error reading unified session for manager portal:", err);
  }

  return { token: null, user: null, role: null };
};

// Purpose: Context provider wrapping Manager Portal routes with session state and auth helpers.
// Inputs: { children } React subtree.
// Outputs: ManagerAuthContext.Provider element.
export const ManagerAuthProvider = ({ children }) => {
  const [session, setSession] = useState(getUnifiedSession);
  const [loading, setLoading] = useState(false);

  // Sync state on storage changes or route loads
  const syncSession = useCallback(() => {
    setSession(getUnifiedSession());
  }, []);

  // Refresh session on mount and subscribe to cross-tab localStorage updates.
  useEffect(() => {
    syncSession();
    window.addEventListener("storage", syncSession);
    return () => window.removeEventListener("storage", syncSession);
  }, [syncSession]);

  // Clear local manager state and delegate full sign-out cleanup to global logout helper.
  const logout = () => {
    setSession({ token: null, user: null, role: null });
    handleGlobalLogout();
  };

  // Merge profile updates into React state and mirror back to localStorage.
  const updateProfile = (data) => {
    setSession((prev) => {
      const updated = { ...(prev.user || {}), ...data };
      try {
        localStorage.setItem("user", JSON.stringify(updated));
        localStorage.setItem("manager_user", JSON.stringify(updated));
      } catch (err) {
        console.error("Failed to persist updated user profile:", err);
      }
      return { ...prev, user: updated };
    });
  };

  // Public auth context payload exposed to useManagerAuth() consumers.
  const value = {
    manager: session.user,
    token: session.token,
    role: session.role,
    isAuthenticated: Boolean(
      session.token && session.role === "manager"
    ),
    loading,
    logout,
    updateProfile,
    syncSession,
  };

  return (
    <ManagerAuthContext.Provider value={value}>
      {children}
    </ManagerAuthContext.Provider>
  );
};

// Purpose: Hook for consuming ManagerAuthContext inside manager portal components.
// Inputs: none.
// Outputs: Current manager auth context value object (throws if used outside ManagerAuthProvider).
export const useManagerAuth = () => {
  const context = useContext(ManagerAuthContext);
  if (!context) {
    throw new Error("useManagerAuth must be used within a ManagerAuthProvider");
  }
  return context;
};
