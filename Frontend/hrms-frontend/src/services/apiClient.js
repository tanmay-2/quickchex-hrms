/**
 * File: Frontend/hrms-frontend/src/services/apiClient.js
 * Purpose: Centralized HTTP client resolving backend base URLs and attaching JWT Bearer auth headers.
 * Connected files: config/api.js, EmployeePortal/api.js, all frontend pages/services.
 */
// This file coordinates all HTTP network communication for the web frontend:
// 1. Dynamic Base URL Resolution:
//    - Production cloud backend (https://quickchex-backend-v2.onrender.com)
//    - Local developer machine (http://localhost:8000 or http://127.0.0.1:8000)
//    - Local Area Network / Wi-Fi IP (e.g. http://192.168.1.50:8000)
// 2. Authentication Injection:
//    - Automatically attaches JWT Bearer token from localStorage.
//    - Injects x-emp-code, x-employee-id, and x-user-email headers.
// 3. Resiliency & Error Handling:
//    - 15-second AbortController timeout to prevent hung requests.
//    - Automatic loopback failover between 'localhost' and '127.0.0.1'.
//    - Detects accidental HTML responses (SPA fallback) and reports clear errors.
// ==============================================================================

/**
 * Resolves the backend base URL dynamically based on current runtime environment.
 */
export function getApiBaseUrl() {
  // 1. On Vercel deployments, always use same-origin relative URLs (/api/v1/..., /attendance/..., etc.)
  // Vercel server-side rewrites in vercel.json forward all requests to the active tunnel.
  // Returning empty string ensures `${API_BASE}/api/v1/...` never creates duplicate `/api/api/`!
  if (typeof window !== "undefined" && window.location?.hostname?.includes("vercel.app")) {
    return "";
  }

  // 2. Server (Port 8200 / lahrms.laesfera.co uses same-origin IIS reverse proxy) & Localhost (Port 5173 -> Backend 8000)
  if (typeof window !== "undefined" && window.location) {
    const { protocol, hostname, port } = window.location;
    // Server deployment: IIS on port 8200 reverse-proxies /api requests directly to backend
    if (port === "8200" || hostname === "lahrms.laesfera.co") {
      return "";
    }
    // Local development: Frontend runs on port 5173 -> Backend runs on port 8000
    if (port === "5173") {
      return `${protocol}//${hostname}:8000`;
    }
  }

  // 3. Environment variable fallback
  const envUrl = import.meta.env?.VITE_API_URL || import.meta.env?.VITE_API_BASE_URL;
  if (envUrl && typeof envUrl === "string" && envUrl.trim()) {
    let trimmed = envUrl.trim().replace(/\/$/, "");
    if (trimmed.includes("onrender.com") || trimmed.includes("trycloudflare")) {
      return "";
    }
    if (trimmed === "/api" || trimmed === "/") {
      return "";
    }
    return trimmed;
  }

  return "";
}

/**
 * Builds a fully qualified API URL for any given path, preventing duplicate prefixes.
 */
export function getApiUrl(path = "") {
  if (!path) return getApiBaseUrl();

  // If already an absolute URL, return as-is after stripping any duplicate /api/api/
  if (/^https?:\/\//i.test(path)) {
    return path.replace(/\/api\/api\//g, "/api/");
  }

  const base = getApiBaseUrl();
  let cleanPath = path.startsWith("/") ? path : `/${path}`;

  // Prevent duplicate /api/api/ within the path itself
  cleanPath = cleanPath.replace(/^\/api\/api\//, "/api/");

  // If base is empty (same-origin production reverse proxy on Vercel)
  if (!base) {
    if (!cleanPath.startsWith("/api/")) {
      return `/api${cleanPath}`;
    }
    return cleanPath;
  }

  // Prevent duplicate /api when base ends with /api and path starts with /api/
  if (base.endsWith("/api") && cleanPath.startsWith("/api/")) {
    return `${base}${cleanPath.substring(4)}`;
  }

  return `${base}${cleanPath}`.replace(/\/api\/api\//g, "/api/");
}

/**
 * Retrieves the currently active authentication token from browser localStorage.
 */
export function getToken() {
  if (typeof window === "undefined" || !window.localStorage) return "";
  return (
    localStorage.getItem("token") ||
    localStorage.getItem("authToken") ||
    localStorage.getItem("accessToken") ||
    localStorage.getItem("access_token") ||
    localStorage.getItem("manager_token") ||
    ""
  );
}

/**
 * Constructs standard headers including Bearer authorization and user context.
 */
export function authHeaders(extra = {}) {
  const token = getToken();
  let empCode = "";
  let email = "";

  if (typeof window !== "undefined" && window.localStorage) {
    empCode =
      localStorage.getItem("emp_code") ||
      localStorage.getItem("empCode") ||
      localStorage.getItem("employee_id") ||
      "";

    email =
      localStorage.getItem("loginEmail") ||
      localStorage.getItem("rememberedLoginEmail") ||
      localStorage.getItem("email") ||
      "";

    try {
      const u = JSON.parse(localStorage.getItem("user") || "null") ||
                JSON.parse(localStorage.getItem("userData") || "null") || {};
      if (!empCode) empCode = u.emp_code || u.employeeId || u.empCode || u.id || "";
      if (!email) email = u.email || "";
    } catch {
      // Ignored
    }
  }

  const headers = {
    Accept: "application/json",
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...extra,
  };

  if (empCode) {
    headers["x-emp-code"] = empCode;
    headers["x-employee-id"] = empCode;
  }
  if (email) {
    headers["x-user-email"] = email;
    headers["x-login-email"] = email;
  }

  return headers;
}

/**
 * Executes a network request with centralized URL, header, and timeout handling.
 */
export async function apiRequest(endpoint, options = {}) {
  const url = getApiUrl(endpoint);
  const isFormData = typeof FormData !== "undefined" && options.body instanceof FormData;

  const headers = authHeaders({
    ...(isFormData ? {} : { "Content-Type": "application/json" }),
    ...(options.headers || {}),
  });

  // Guard against hanging requests with custom timeout or default 15s (45s for punch/upload)
  const isPunchOrUpload = url.includes('/punch') || url.includes('/upload') || isFormData;
  const timeoutMs = options.timeoutMs || (isPunchOrUpload ? 45000 : 15000);
  let timeoutId = null;
  let customSignal = options.signal;
  if (!customSignal && typeof AbortController !== "undefined") {
    const controller = new AbortController();
    timeoutId = setTimeout(() => controller.abort(), timeoutMs);
    customSignal = controller.signal;
  }

  let response;
  try {
    response = await fetch(url, {
      ...options,
      headers,
      signal: customSignal,
    });
  } catch (networkErr) {
    if (networkErr?.name === "AbortError") {
      const sec = Math.round(timeoutMs / 1000);
      throw new Error(`Request to ${url} timed out after ${sec}s.`);
    }
    // If fetching failed due to localhost vs 127.0.0.1 mismatch, attempt retry with alternate loopback
    let fallbackSuccess = false;
    if (url.includes('localhost:8000')) {
      const altUrl = url.replace('localhost:8000', '127.0.0.1:8000');
      try {
        response = await fetch(altUrl, { ...options, headers });
        fallbackSuccess = true;
      } catch {}
    } else if (url.includes('127.0.0.1:8000')) {
      const altUrl = url.replace('127.0.0.1:8000', 'localhost:8000');
      try {
        response = await fetch(altUrl, { ...options, headers });
        fallbackSuccess = true;
      } catch {}
    }
    if (!fallbackSuccess || !response) {
      throw new Error(`Failed to fetch from backend at ${url}. Please verify that backend is running on port 8000.`);
    }
  } finally {
    if (timeoutId) clearTimeout(timeoutId);
  }

  const contentType = response.headers.get("content-type") || "";
  let data = null;

  if (contentType.includes("application/json")) {
    data = await response.json().catch(() => null);
  } else {
    const text = await response.text().catch(() => null);
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }

  // Guard against SPA catch-all router returning index.html for API requests
  if (typeof data === "string" && (data.trim().startsWith("<!DOCTYPE") || data.trim().startsWith("<html") || data.trim().startsWith("<!doctype"))) {
    const error = new Error(`API endpoint '${url}' returned HTML instead of expected JSON data. Please verify your backend server status or VITE_API_URL.`);
    error.status = response.status;
    error.isHtmlResponse = true;
    throw error;
  }

  if (!response.ok) {
    if (
      response.status === 401 &&
      typeof window !== "undefined" &&
      getToken() &&
      !url.includes("/api/v1/auth/")
    ) {
      const path = (window.location?.pathname || "").toLowerCase();
      const onAuthPage =
        path.includes("/login") || path.includes("/otp") || path.includes("/reset-password");
      if (!onAuthPage) {
        clearAuthSession();
        window.location.replace("/login");
      }
    }

    let errorMsg =
      data?.detail ||
      data?.message ||
      data?.error ||
      `Request failed with status ${response.status}`;

    if (Array.isArray(errorMsg)) {
      errorMsg = errorMsg
        .map((e) => (typeof e === "object" && e !== null ? e.msg || JSON.stringify(e) : String(e)))
        .join("; ");
    }

    const error = new Error(typeof errorMsg === "string" ? errorMsg : JSON.stringify(errorMsg));
    error.status = response.status;
    error.data = data;
    throw error;
  }

  return data;
}

/**
 * Completely purges all auth session artifacts across admin, manager, and employee keys.
 */
export function clearAuthSession() {
  if (typeof window === "undefined" || !window.localStorage) return;
  const authKeys = [
    "token",
    "authToken",
    "accessToken",
    "access_token",
    "user",
    "userData",
    "currentUser",
    "loginData",
    "user_name",
    "role",
    "emp_code",
    "empCode",
    "employee_id",
    "designation",
    "profile_image",
    "manager_token",
    "manager_user",
  ];
  authKeys.forEach((k) => localStorage.removeItem(k));
  if (window.sessionStorage) {
    window.sessionStorage.clear();
  }
}

// Exported singleton API client object with convenience methods
export const apiClient = {
  getBaseUrl: getApiBaseUrl,
  getUrl: getApiUrl,
  getToken,
  getHeaders: authHeaders,
  clearAuthSession,
  request: apiRequest,
  get: (endpoint, options = {}) => apiRequest(endpoint, { ...options, method: "GET" }),
  post: (endpoint, body, options = {}) =>
    apiRequest(endpoint, {
      ...options,
      method: "POST",
      body: body instanceof FormData ? body : JSON.stringify(body),
    }),
  put: (endpoint, body, options = {}) =>
    apiRequest(endpoint, {
      ...options,
      method: "PUT",
      body: body instanceof FormData ? body : JSON.stringify(body),
    }),
  delete: (endpoint, options = {}) => apiRequest(endpoint, { ...options, method: "DELETE" }),
};

export default apiClient;
