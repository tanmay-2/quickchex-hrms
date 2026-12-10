// Purpose: Route guard protecting /manager/* pages for authenticated manager and admin roles.
// Connected files: ManagerAuthContext.jsx, ManagerRoutes.jsx, App.jsx (/login, /dashboard, /dashboard_emp).

// React Router helpers and Manager auth hook imports.
import React from "react";
import { Navigate, useLocation } from "react-router-dom";
import { useManagerAuth } from "./ManagerAuthContext";

// Purpose: Redirect unauthenticated users to /login and non-manager roles to their respective portals.
// Inputs: { children } React nodes rendered inside the protected manager route.
// Outputs: Authorized children JSX or a React Router <Navigate> redirect.
export const ManagerProtectedRoute = ({ children }) => {
  // Read current auth token, manager authorization flag, role, and current URL location.
  const { isAuthenticated, token, role } = useManagerAuth();
  const location = useLocation();

  // If completely unauthenticated, redirect to the ONE common login page
  if (!token) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  // If authenticated but unauthorized (Admin or Employee attempting direct URL access to /manager)
  if (!isAuthenticated) {
    if (role === "admin") {
      return <Navigate to="/dashboard" replace />;
    }
    if (role === "employee" || role === "teamleader") {
      return <Navigate to="/dashboard_emp" replace />;
    }
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  // User has valid manager access; render the requested route content.
  return children;
};
