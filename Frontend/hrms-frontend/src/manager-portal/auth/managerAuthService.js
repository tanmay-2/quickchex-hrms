// Manager authentication service handling login, two-step OTP verification,
// session persistence in localStorage, and profile updates.
// Connected endpoints: /api/v1/auth/login, /api/v1/auth/verify-otp via getApiUrl (../../services/apiClient).

import { getApiUrl } from "../../services/apiClient";

// LocalStorage keys isolating manager session data from other portals
const STORAGE_KEYS = {
  TOKEN: "manager_token",
  USER: "manager_user",
  REMEMBER: "manager_remember_email",
};

export const managerAuthService = {
  // Purpose: Authenticates manager credentials and initiates email OTP verification.
  // Inputs: email (string), password (string), rememberMe (boolean, optional).
  // Output: Promise resolving to { success, requiresOtp, email, emp_code, message }; throws on invalid input or API error.
  login: async (email, password, rememberMe = false) => {
    const cleanEmail = email.trim().toLowerCase();
    if (!cleanEmail || !password) {
      throw new Error("Email and password are required.");
    }

    // Persist or clear remembered email based on user preference
    if (rememberMe) {
      localStorage.setItem(STORAGE_KEYS.REMEMBER, cleanEmail);
    } else {
      localStorage.removeItem(STORAGE_KEYS.REMEMBER);
    }

    const res = await fetch(getApiUrl("/api/v1/auth/login"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: cleanEmail, password }),
    });

    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || "Authentication failed. Please check your credentials.");
    }

    // Store pending email so OTP verification can recover it across page state
    localStorage.setItem("pending_otp_email", cleanEmail);
    return {
      success: true,
      requiresOtp: true,
      email: data.email || cleanEmail,
      emp_code: data.emp_code,
      message: data.message || "6-digit verification code sent to your registered email.",
    };
  },

  // Purpose: Verifies the 6-digit OTP code and persists the authenticated manager session.
  // Inputs: email (string, optional fallback to pending_otp_email), otp (string).
  // Output: Promise resolving to { success, token, user }; throws on validation or verification failure.
  verifyOtp: async (email, otp) => {
    const cleanOtp = otp.trim();
    if (cleanOtp.length !== 6 || !/^\d{6}$/.test(cleanOtp)) {
      throw new Error("Invalid 6-digit OTP code.");
    }

    const cleanEmail = (email || localStorage.getItem("pending_otp_email") || "").trim().toLowerCase();
    if (!cleanEmail) {
      throw new Error("Session expired. Please log in again.");
    }

    const res = await fetch(getApiUrl("/api/v1/auth/verify-otp"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: cleanEmail, otp: cleanOtp }),
    });

    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || "Invalid or expired OTP code.");
    }

    const token = data.access_token;
    const user = data.user || {
      id: data.emp_code,
      emp_code: data.emp_code,
      email: cleanEmail,
      role: data.role,
      designation: data.designation,
    };

    // Write both manager-scoped and shared auth storage keys for API client compatibility
    localStorage.setItem(STORAGE_KEYS.TOKEN, token);
    localStorage.setItem(STORAGE_KEYS.USER, JSON.stringify(user));
    localStorage.setItem("token", token);
    localStorage.setItem("authToken", token);
    localStorage.setItem("role", data.role || "manager");
    localStorage.setItem("emp_code", data.emp_code || "");
    localStorage.setItem("user", JSON.stringify(user));

    return { success: true, token, user };
  },

  // Purpose: Reads the stored manager token and user profile from localStorage.
  // Inputs: none.
  // Output: { token, user } object, or { token: null, user: null } if missing/corrupt.
  getStoredSession: () => {
    try {
      const token = localStorage.getItem(STORAGE_KEYS.TOKEN);
      const userRaw = localStorage.getItem(STORAGE_KEYS.USER);
      if (token && userRaw) {
        return { token, user: JSON.parse(userRaw) };
      }
    } catch {
      // Ignore storage or JSON parse errors and fall back to logged-out state
    }
    return { token: null, user: null };
  },

  // Purpose: Retrieves the previously remembered login email if set.
  // Inputs: none.
  // Output: Email string, or empty string on absence/error.
  getRememberedEmail: () => {
    try {
      return localStorage.getItem(STORAGE_KEYS.REMEMBER) || "";
    } catch {
      return "";
    }
  },

  // Purpose: Merges partial profile fields into the cached manager user object in localStorage.
  // Inputs: updatedData (object) with fields to merge.
  // Output: Updated user object, or updatedData if storage read/write fails.
  updateProfile: (updatedData) => {
    try {
      const current = JSON.parse(localStorage.getItem(STORAGE_KEYS.USER) || "{}");
      const next = { ...current, ...updatedData };
      localStorage.setItem(STORAGE_KEYS.USER, JSON.stringify(next));
      return next;
    } catch {
      return updatedData;
    }
  },

  // Purpose: Clears manager-scoped token and user entries from localStorage.
  // Inputs: none.
  // Output: void.
  logout: () => {
    localStorage.removeItem(STORAGE_KEYS.TOKEN);
    localStorage.removeItem(STORAGE_KEYS.USER);
  },
};
