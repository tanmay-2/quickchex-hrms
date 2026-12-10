// Purpose: Root application router, role-based route guard, chunk-error recovery boundary, and global overlays.
// Connected modules: Public auth pages, Admin/Dashboard pages, EmployeePortal layout/pages, TeamLeader pages,
//   lazy-loaded ManagerRoutes, DashboardShell, ChangePasswordModal, CommandPalette, and HRMSChatbot.

import React, { useState, useEffect } from "react";
import { Routes, Route, Navigate, useLocation } from "react-router-dom";

import LoginPage from "./pages/Login/loginPage";
import OtpPage from "./pages/Login/OtpPage";
import ResetPassword from "./pages/Login/ResetPassword";
import ChangePasswordModal from "./components/ChangePasswordModal";
import { clearHRMSSession } from "./utils/authUtils";
import { useIdleTimeout } from "./hooks/useIdleTimeout";
import { Toaster } from "react-hot-toast";
import CommandPalette from "./components/ui/CommandPalette";
import "./styles/modern-web.css";

import Dashboard from "./pages/Admin/Dashboard";
import Profile from "./pages/Profile/Profile";
import CompanyPolicies from "./pages/Dashboard/CompanyPolicies";
import LeaveApplication from "./pages/Dashboard/LeaveApplication";

import Attendance from "./pages/Attendance/Attendance";
import ViewAllAttendance from "./pages/Attendance/ViewAllAttendance";


import { DashboardShell } from "./components/header/DashboardHeader";

// Admin and shared dashboard pages
import Departments from "./pages/Dashboard/Departments";
import AllTickets from "./pages/Admin/AllTickets";
import Tickets_emp from "./pages/Dashboard/Tickets_emp";
import Holidays from "./pages/Dashboard/Holidays";
import Salary from "./pages/Dashboard/Salary";
import PayrollItems from "./pages/Dashboard/PayrollItems";
import Resignation from "./pages/Dashboard/Resignation";
import Termination from "./pages/Dashboard/Termination";
import NoticePeriod from "./pages/Dashboard/NoticePeriod";
import NoticePeriodDetail from "./pages/Dashboard/NoticePeriodDetail";
import Dashboard_emp from "./pages/Dashboard/Dashboard_emp";
import EmployeeLayout from "./pages/EmployeePortal/components/Layout";
import EmployeePortalDashboard from "./pages/EmployeePortal/pages/Dashboard";
import EmployeePortalDirectory from "./pages/EmployeePortal/pages/EmployeeDirectory";
import EmployeePortalGenericPage from "./pages/EmployeePortal/pages/GenericPage";
import EmployeePortalProfile from "./pages/EmployeePortal/pages/Profile";
import EmployeeDirectory from "./pages/Admin/EmployeeDirectory";
import EmployeeProfileDetails from "./pages/Admin/EmployeeProfileDetails";
import RegularizationPage from "./pages/Dashboard/RegularizationPage";
import DailyTaskPage from "./pages/Dashboard/DailyTaskPage";
import AllEmpAttendance from "./pages/Admin/AllEmpAttendance";
import GeoLocationMasterPage from "./pages/Admin/GeoLocationMaster";

import AlertPage from "./pages/Admin/AlertPage";
import EmploymentContracts from "./pages/Admin/EmploymentContracts";
import DeviceRegistration from "./pages/Admin/DeviceRegistration";
import AttendanceLogs from "./pages/Dashboard/AttendanceLogs";
import HRMSChatbot from "./components/Chatbot/HRMSChatbot";
import AttendanceFinalization from "./pages/Dashboard/AttendanceFinalization";
import AttendanceRecord from "./pages/Dashboard/AttendanceRecord";
import AttendanceAudit from "./pages/Dashboard/AttendanceAudit";
import TimesheetRequests from "./pages/Admin/TimesheetRequests";
import TimesheetRecords from "./pages/Admin/TimesheetRecords";
import TimesheetManagement from "./pages/Admin/TimesheetManagement";
import LeaveBalances from "./pages/Admin/LeaveBalances";
import Rollovers from "./pages/Admin/Rollovers";
import Reports from "./pages/Admin/Reports";
import EmployeeReferral from "./pages/Admin/EmployeeReferral";
import ReferralRecords from "./pages/Admin/ReferralRecords";
import EventsPage from "./pages/Admin/EventsPage";
import PendingRequests from "./pages/Admin/PendingRequests";
import ProcessAlerts from "./pages/Admin/ProcessAlerts";
import SetupIssues from "./pages/Admin/SetupIssues";
import FaqPage from "./pages/Admin/FaqPage";
import AdminNotificationsPage from "./pages/Admin/AdminNotificationsPage";
import EmployeeProfile from "./pages/Admin/EmployeeProfile";
import RoleAccessManagement from "./pages/Admin/RoleAccessManagement";
import EmployeeTimesheetDetail from "./pages/Admin/EmployeeTimesheetDetail";
import OrganizationTree from "./pages/Admin/OrganizationTree";
import Investments from "./pages/Admin/Investments";
import CompOffs from "./pages/Admin/CompOffs";
import LeaveManagementSettings from "./pages/Admin/LeaveManagementSettings";
import AdminManagersList from "./pages/Admin/AdminManagersList";
import AdminManagerTeamView from "./pages/Admin/AdminManagerTeamView";
import AdminAttendanceRecords from "./pages/Admin/AdminAttendanceRecords";
import AdminEmployeeAttendanceCalendar from "./pages/Admin/AdminEmployeeAttendanceCalendar";
import AdminPayroll from "./pages/Admin/Payroll/AdminPayroll";

// Team Leader pages
import TLDashboard from "./pages/TeamLeader/TLDashboard";
import TLRegularization from "./pages/TeamLeader/TLRegularization";
import TeamAttendance from "./pages/TeamLeader/TeamAttendance";
import TeamLeaveApplication from "./pages/TeamLeader/TeamLeaveApplication";

// Lazy-load the Manager Portal route bundle to keep the initial bundle smaller
const ManagerRoutes = React.lazy(() => import("./manager-portal/routes/ManagerRoutes"));



// Checks whether an error was caused by a stale or failed dynamic JS chunk import.
// Inputs: err (unknown error object or message). Outputs: boolean.
function isChunkLoadError(err) {
  const msg = String(err?.message || err || "");
  return (
    err?.name === "ChunkLoadError" ||
    msg.includes("Failed to fetch dynamically imported module") ||
    msg.includes("Importing a module script failed") ||
    msg.includes("Loading chunk")
  );
}

// Reloads the page at most once every 30 seconds to recover from stale deployment chunk errors.
// Inputs: err (unknown error). Outputs: boolean (true if a reload was triggered).
function tryRecoverChunkError(err) {
  if (!isChunkLoadError(err) || typeof window === "undefined") return false;
  try {
    const last = Number(sessionStorage.getItem("hrms_chunk_reload_at") || 0);
    if (!last || Date.now() - last > 30000) {
      sessionStorage.setItem("hrms_chunk_reload_at", String(Date.now()));
      window.location.reload();
      return true;
    }
  } catch {
    // Ignore sessionStorage access restrictions in private/sandboxed environments
  }
  return false;
}

// Top-level React error boundary that catches render/lifecycle crashes and triggers chunk recovery when applicable.
// Inputs: props ({ children }). Outputs: React element tree or fallback error screen.
class ErrorBoundary extends React.Component {
  // Initializes error boundary state before child rendering.
  constructor(props) {
    super(props);
    this.state = { hasError: false, error: null, errorInfo: null };
  }
  // Updates state so the next render shows the fallback UI when a descendant throws.
  static getDerivedStateFromError(error) {
    return { hasError: true, error };
  }
  // Attempts chunk-error auto-recovery or stores component stack details for display/logging.
  componentDidCatch(error, errorInfo) {
    if (tryRecoverChunkError(error)) return;
    this.setState({ errorInfo });
    console.error('ErrorBoundary caught:', error, errorInfo);
  }
  // Renders either the error recovery card (with dev-only stack details) or the wrapped children.
  render() {
    if (this.state.hasError) {
      const showTechDetails = import.meta.env.DEV;
      return (
        <div style={{ minHeight: '100vh', display: 'grid', placeItems: 'center', background: '#f8fafc', padding: '20px', fontFamily: 'sans-serif' }}>
          <div style={{ background: '#fff', padding: '32px', borderRadius: '12px', boxShadow: '0 4px 20px rgba(0,0,0,0.08)', maxWidth: '560px', width: '100%', textAlign: 'center' }}>
            <h2 style={{ color: '#dc2626', margin: '0 0 12px' }}>Something went wrong</h2>
            <p style={{ color: '#64748b', fontSize: '14px', margin: '0 0 16px' }}>
              {showTechDetails
                ? (this.state.error?.message || 'An unexpected error occurred while loading this page.')
                : 'An unexpected error occurred while loading this page. Please reload and try again.'}
            </p>
            {showTechDetails && this.state.error?.stack && (
              <details style={{ textAlign: 'left', margin: '0 0 16px', padding: '10px', background: '#f1f5f9', borderRadius: '8px', fontSize: '11px', color: '#334155', overflowX: 'auto', maxHeight: '180px' }}>
                <summary style={{ cursor: 'pointer', fontWeight: '600', marginBottom: '6px' }}>View Technical Details</summary>
                <pre style={{ whiteSpace: 'pre-wrap', wordBreak: 'break-all' }}>{this.state.error.stack}</pre>
                {this.state.errorInfo?.componentStack && (
                  <pre style={{ whiteSpace: 'pre-wrap', wordBreak: 'break-all', color: '#0284c7' }}>{this.state.errorInfo.componentStack}</pre>
                )}
              </details>
            )}
            <button
              onClick={() => { this.setState({ hasError: false }); window.location.reload(); }}
              style={{ background: '#6d44f5', color: '#fff', border: 'none', padding: '10px 20px', borderRadius: '8px', fontWeight: '600', cursor: 'pointer' }}
            >
              Reload Page
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

// Route guard enforcing authentication and strict role-based portal isolation.
// Inputs: props ({ children, allowedRoles }). Outputs: children, a role redirect, or an unauthorized notice.
const ProtectedRoute = ({ children, allowedRoles }) => {
  const token = localStorage.getItem("token") || localStorage.getItem("authToken");
  const role = (localStorage.getItem("role") || "").trim().toLowerCase();

  // Redirect unauthenticated users to the login screen
  if (!token) {
    return <Navigate to="/login" replace />;
  }

  // Block users who have a token but no recognized portal role assigned
  const validRoles = ["admin", "manager", "teamleader", "employee", "user"];
  if (!role || !validRoles.includes(role)) {
    return (
      <div style={{ minHeight: "100vh", display: "grid", placeItems: "center", background: "#f8fafc", padding: "24px", fontFamily: "sans-serif" }}>
        <div style={{ background: "#fff", padding: "40px", borderRadius: "16px", boxShadow: "0 10px 30px rgba(0,0,0,0.06)", maxWidth: "460px", textAlign: "center", border: "1px solid #e2e8f0" }}>
          <div style={{ width: "56px", height: "56px", borderRadius: "50%", background: "#fef2f2", color: "#ef4444", display: "grid", placeItems: "center", margin: "0 auto 16px" }}>
            <svg viewBox="0 0 24 24" width="28" height="28" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M12 9v4m0 4h.01M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z"/>
            </svg>
          </div>
          <h2 style={{ color: "#0f172a", fontSize: "20px", fontWeight: "700", margin: "0 0 8px" }}>Access Authorization Required</h2>
          <p style={{ color: "#64748b", fontSize: "14px", lineHeight: "1.5", margin: "0 0 24px" }}>
            Your account ({localStorage.getItem("loginEmail") || "user"}) does not have an active portal role assigned in LA ESFERA HRMS. Please reach out to your HR administrator to configure your portal access.
          </p>
          <button
            onClick={() => {
              clearHRMSSession();
              window.location.href = "/login";
            }}
            style={{ background: "#6366f1", color: "#fff", border: "none", padding: "12px 24px", borderRadius: "10px", fontWeight: "600", fontSize: "14px", cursor: "pointer" }}
          >
            Return to Login
          </button>
        </div>
      </div>
    );
  }

  // Enforce allowedRoles and redirect mismatched roles back to their own portal home
  if (allowedRoles && allowedRoles.length > 0) {
    const allowed = allowedRoles.map((r) => r.toLowerCase());

    // Treat "user" as an alias for "employee", and "superadmin" as an alias for "admin"
    if (allowed.includes("employee") && !allowed.includes("user")) {
      allowed.push("user");
    }
    if (allowed.includes("admin") && !allowed.includes("superadmin")) {
      allowed.push("superadmin");
    }

    // Redirect to the user's designated portal if their role is not permitted on this route
    const isPermitted = allowed.includes(role);

    if (!isPermitted) {
      if (role === "admin") return <Navigate to="/dashboard" replace />;
      if (role === "manager") return <Navigate to="/manager/dashboard" replace />;
      if (role === "teamleader") return <Navigate to="/dashboard_tl" replace />;
      if (role === "employee" || role === "user") return <Navigate to="/dashboard_emp" replace />;
      return <Navigate to="/login" replace />;
    }
  }

  return children;
};

// Redirects root and unknown paths to the active role's landing portal or to /login if unauthenticated.
// Inputs: none. Outputs: <Navigate /> element.
const AuthFallback = () => {
  const token = localStorage.getItem("token") || localStorage.getItem("authToken");
  const role = (localStorage.getItem("role") || "").trim().toLowerCase();

  if (token && role) {
    if (role === "admin") return <Navigate to="/dashboard" replace />;
    if (role === "manager") return <Navigate to="/manager/dashboard" replace />;
    if (role === "teamleader") return <Navigate to="/dashboard_tl" replace />;
    if (role === "employee" || role === "user") return <Navigate to="/dashboard_emp" replace />;
  }

  return <Navigate to="/login" replace />;
};

// Redirects the generic /profile route to the role-appropriate profile page.
// Inputs: none. Outputs: <Navigate /> element.
const ProfileDispatcher = () => {
  const role = (localStorage.getItem("role") || "").trim().toLowerCase();
  if (role === "manager") return <Navigate to="/manager/profile" replace />;
  if (role === "employee" || role === "user") return <Navigate to="/dashboard_emp/profile" replace />;
  if (role === "teamleader") return <Navigate to="/dashboard_tl/profile" replace />;
  return <Navigate to="/dashboard/profile" replace />;
};

// Redirects the generic /settings route to the manager or admin settings page.
// Inputs: none. Outputs: <Navigate /> element.
const SettingsDispatcher = () => {
  const role = (localStorage.getItem("role") || "").trim().toLowerCase();
  if (role === "manager") return <Navigate to="/manager/settings" replace />;
  return <Navigate to="/dashboard/settings" replace />;
};

// Root application component configuring session idle timeout, chunk-error recovery,
// mandatory password-change enforcement, and all portal routes.
// Inputs: none. Outputs: JSX application tree wrapped in ErrorBoundary.
function App() {
  const location = useLocation();
  const [forceChangePassword, setForceChangePassword] = useState(false);

  // Automatically sign out inactive users after the configured idle timeout
  useIdleTimeout();

  // Listen for unhandled promise rejections so failed dynamic imports trigger chunk recovery
  useEffect(() => {
    const handleUnhandledRejection = (event) => {
      if (tryRecoverChunkError(event?.reason)) {
        event.preventDefault();
        return;
      }
      console.error("Unhandled promise rejection:", event?.reason);
    };
    window.addEventListener("unhandledrejection", handleUnhandledRejection);
    return () => window.removeEventListener("unhandledrejection", handleUnhandledRejection);
  }, []);

  // Sync mandatory password-change modal state on route changes and cross-tab storage updates
  useEffect(() => {
    // Reads auth and must_change_password flags from localStorage outside login/OTP pages.
    const checkPasswordStatus = () => {
      const token = localStorage.getItem("token") || localStorage.getItem("authToken");
      const mustChange = localStorage.getItem("must_change_password") === "true";
      const isAuthFlowPage = location.pathname === "/login" || location.pathname === "/otp";

      if (token && mustChange && !isAuthFlowPage) {
        setForceChangePassword(true);
      } else {
        setForceChangePassword(false);
      }
    };

    checkPasswordStatus();
    window.addEventListener("storage", checkPasswordStatus);
    return () => window.removeEventListener("storage", checkPasswordStatus);
  }, [location.pathname]);

  // Clears the forced password-change flag once the user completes the modal flow.
  // Inputs: none. Outputs: void.
  const handleGlobalPasswordSuccess = () => {
    localStorage.setItem("must_change_password", "false");
    setForceChangePassword(false);
  };

  return (
    <ErrorBoundary>
      {/* Global toast notifications, command palette, and application route table */}
      <Toaster position="top-right" toastOptions={{ duration: 3500 }} />
      <CommandPalette />
      <Routes>

        {/* Public authentication routes */}
        <Route path="/login" element={<LoginPage />} />
        <Route path="/otp" element={<OtpPage />} />
        <Route path="/reset-password" element={<ResetPassword />} />

        {/* Default root path redirects based on auth state and role */}
        <Route path="/" element={<AuthFallback />} />

        {/* Lazy-loaded Manager Portal namespace */}
        <Route
          path="/manager/*"
          element={
            <ProtectedRoute allowedRoles={["manager"]}>
              <React.Suspense fallback={<div style={{ display: "grid", placeItems: "center", height: "100vh", color: "#64748b" }}>Loading Manager Portal...</div>}>
                <ManagerRoutes />
              </React.Suspense>
            </ProtectedRoute>
          }
        />

        {/* Admin portal home dashboard */}
        <Route
          path="/dashboard"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <Dashboard />
            </ProtectedRoute>
          }
        />

        {/* Employee Portal layout and nested child routes */}
        <Route
          path="/dashboard_emp"
          element={
            <ProtectedRoute allowedRoles={["employee"]}>
              <EmployeeLayout />
            </ProtectedRoute>
          }
        >
          <Route index element={<EmployeePortalDashboard />} />
          <Route path="employee-directory" element={<EmployeePortalDirectory />} />
          <Route path="employee-directory/:employeeId" element={<EmployeeProfileDetails />} />
          <Route path="attendance" element={<EmployeePortalGenericPage />} />
          <Route path="attendance/records" element={<EmployeePortalGenericPage />} />
          <Route path="attendance/regularization" element={<EmployeePortalGenericPage />} />
          <Route path="leave" element={<EmployeePortalGenericPage />} />
          <Route path="leave/applications" element={<EmployeePortalGenericPage />} />
          <Route path="leave/balance" element={<EmployeePortalGenericPage />} />
          <Route path="leave/comp-off" element={<EmployeePortalGenericPage />} />
          <Route path="leave/holidays" element={<EmployeePortalGenericPage />} />
          <Route path="payslips" element={<EmployeePortalGenericPage />} />
          <Route path="profile" element={<EmployeePortalProfile />} />
          <Route path="regularization" element={<EmployeePortalGenericPage />} />
          <Route path="policies" element={<CompanyPolicies />} />
          <Route path="policies/:id" element={<CompanyPolicies />} />
          <Route path="dailytask" element={<DailyTaskPage />} />
          <Route path="tickets" element={<AllTickets />} />
          <Route path="create_ticket" element={<AllTickets />} />
        </Route>

        {/* Team Leader home dashboard */}
        <Route
          path="/dashboard_tl"
          element={
            <ProtectedRoute allowedRoles={["teamleader"]}>
              <TLDashboard />
            </ProtectedRoute>
          }
        />

        {/* Admin manager oversight, team attendance, and payroll routes */}
        <Route
          path="/admin/managers"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell>
                <AdminManagersList />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/admin/managers/:managerId/team"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell>
                <AdminManagerTeamView />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/admin/attendance"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell>
                <AdminAttendanceRecords />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/admin/employees/:employeeId/attendance"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell>
                <AdminEmployeeAttendanceCalendar />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/admin/payroll"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell customTitle="Payroll & Salary Calculator">
                <AdminPayroll />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/payroll"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell customTitle="Payroll & Salary Calculator">
                <AdminPayroll />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        {/* Admin and shared employee directory and employee detail routes */}
        <Route
          path="/dashboard/employees"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell customTitle="Employee Directory">
                <EmployeeDirectory />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/employee-directory"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell customTitle="Employee Directory">
                <EmployeeDirectory />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/admin/employees"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell customTitle="Employee Directory">
                <EmployeeDirectory />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/employees/:employeeId"
          element={
            <ProtectedRoute allowedRoles={["admin", "employee", "manager", "teamleader"]}>
              <DashboardShell>
                <EmployeeProfileDetails />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/employees/:employeeId"
          element={
            <ProtectedRoute allowedRoles={["admin", "employee", "manager", "teamleader"]}>
              <DashboardShell>
                <EmployeeProfileDetails />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        {/* Role access management and system settings routes */}
        <Route
          path="/dashboard/role-access"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell
                customTitle="Role Access"
                customSubtitle="Manage portal access, roles, permissions, and user privileges."
              >
                <RoleAccessManagement />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/role_access"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell
                customTitle="Role Access"
                customSubtitle="Manage portal access, roles, permissions, and user privileges."
              >
                <RoleAccessManagement />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/settings"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell
                customTitle="Settings"
                customSubtitle="System configuration, roles, permissions and preferences."
              >
                <RoleAccessManagement />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/admin/settings"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell
                customTitle="Settings"
                customSubtitle="System configuration, roles, permissions and preferences."
              >
                <RoleAccessManagement />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/settings"
          element={
            <ProtectedRoute allowedRoles={["admin", "manager", "superadmin"]}>
              <SettingsDispatcher />
            </ProtectedRoute>
          }
        />

        {/* Organization tree, investments, departments, company policies, and holidays routes */}
        <Route
          path="/dashboard/organization-tree"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell customTitle="Organization Tree">
                <OrganizationTree />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/investments"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell>
                <Investments />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/departments"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <Departments />
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/policies"
          element={
            <ProtectedRoute allowedRoles={["admin", "manager"]}>
              <DashboardShell customTitle="Company Policies" customSubtitle="Company guidelines and important documents.">
                <CompanyPolicies />
              </DashboardShell>
            </ProtectedRoute>
          }
        />
        <Route
          path="/dashboard/policies/:id"
          element={
            <ProtectedRoute allowedRoles={["admin", "manager"]}>
              <DashboardShell customTitle="Company Policies" customSubtitle="Company guidelines and important documents.">
                <CompanyPolicies />
              </DashboardShell>
            </ProtectedRoute>
          }
        />
        <Route
          path="/admin/policies"
          element={
            <ProtectedRoute allowedRoles={["admin", "manager"]}>
              <DashboardShell customTitle="Company Policies" customSubtitle="Company guidelines and important documents.">
                <CompanyPolicies />
              </DashboardShell>
            </ProtectedRoute>
          }
        />
        <Route
          path="/admin/policies/:id"
          element={
            <ProtectedRoute allowedRoles={["admin", "manager"]}>
              <DashboardShell customTitle="Company Policies" customSubtitle="Company guidelines and important documents.">
                <CompanyPolicies />
              </DashboardShell>
            </ProtectedRoute>
          }
        />
        <Route
          path="/dashboard_tl/policies"
          element={
            <ProtectedRoute allowedRoles={["teamleader"]}>
              <CompanyPolicies />
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/holidays"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <Holidays />
            </ProtectedRoute>
          }
        />

        {/* Team Leader leave and team leave routes */}
        <Route
          path="/dashboard_tl/leave"
          element={
            <ProtectedRoute allowedRoles={["teamleader"]}>
              <LeaveApplication />
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard_tl/teamleave"
          element={
            <ProtectedRoute allowedRoles={["teamleader"]}>
              <TeamLeaveApplication />
            </ProtectedRoute>
          }
        />

        {/* Team Leader and admin attendance overview routes */}
        <Route
          path="/dashboard_tl/attendance"
          element={
            <ProtectedRoute allowedRoles={["teamleader"]}>
              <Attendance />
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/all_emp_attendance"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <AllEmpAttendance />
            </ProtectedRoute>
          }
        />

        <Route path="/attendance/all" element={<ViewAllAttendance />} />

        {/* Team Leader team attendance route */}
        <Route
          path="/dashboard_tl/team_attendance"
          element={
            <ProtectedRoute allowedRoles={["teamleader"]}>
              <TeamAttendance />
            </ProtectedRoute>
          }
        />

        {/* Regularization, daily task, and Team Leader ticket routes */}
        <Route
          path="/dashboard_emp/regularization"
          element={
            <ProtectedRoute allowedRoles={["employee"]}>
              <RegularizationPage />
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard_tl/my_regularization"
          element={
            <ProtectedRoute allowedRoles={["teamleader"]}>
              <RegularizationPage />
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard_tl/tl_regularization"
          element={
            <ProtectedRoute allowedRoles={["teamleader"]}>
              <TLRegularization />
            </ProtectedRoute>
          }
        />



        <Route
          path="/dashboard_emp/dailytask"
          element={
            <ProtectedRoute allowedRoles={["employee", "teamleader", "employee"]}>
              <DashboardShell>
                <DailyTaskPage />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        {/* <Route
        path="/dashboard_tl/dailytask"
        element={
          <ProtectedRoute allowedRoles={["teamleader"]}>
            <DailyTaskPage/>
          </ProtectedRoute>
        }
      /> */}


        <Route
          path="/dashboard_tl/create_ticket"
          element={
            <ProtectedRoute allowedRoles={["teamleader", "admin"]}>
              <AllTickets />
            </ProtectedRoute>
          }
        />



        {/* Salary, payroll items, resignation, termination, and notice period routes */}
        <Route
          path="/dashboard/salary"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <Salary />
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/payroll-items"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <PayrollItems />
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/resignation"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell>
                <Resignation />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/termination"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell customTitle="Termination">
                <Termination />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/notice-period"
          element={
            <ProtectedRoute allowedRoles={["admin", "manager"]}>
              <NoticePeriod />
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/notice-period/:employeeId"
          element={
            <ProtectedRoute allowedRoles={["admin", "manager"]}>
              <NoticePeriodDetail />
            </ProtectedRoute>
          }
        />

        {/* Profile, ticket, and geo-location master routes */}
        <Route
          path="/dashboard/profile"
          element={
            <ProtectedRoute allowedRoles={["admin", "superadmin", "employee", "user", "teamleader"]}>
              <Profile />
            </ProtectedRoute>
          }
        />

        <Route
          path="/admin/profile"
          element={
            <ProtectedRoute allowedRoles={["admin", "superadmin"]}>
              <Profile />
            </ProtectedRoute>
          }
        />

        <Route
          path="/profile"
          element={
            <ProtectedRoute allowedRoles={["admin", "superadmin", "manager", "employee", "user", "teamleader"]}>
              <ProfileDispatcher />
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard_tl/profile"
          element={
            <ProtectedRoute allowedRoles={["teamleader", "admin", "superadmin"]}>
              <Profile />
            </ProtectedRoute>
          }
        />


        <Route
          path="/tickets/all"
          element={
            <ProtectedRoute allowedRoles={["admin", "superadmin", "teamleader", "employee"]}>
              {localStorage.getItem("role")?.toLowerCase() === "employee" ? (
                <Navigate to="/dashboard_emp/tickets" replace />
              ) : (
                <AllTickets />
              )}
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/tickets"
          element={
            <ProtectedRoute allowedRoles={["admin", "superadmin", "teamleader", "employee"]}>
              {localStorage.getItem("role")?.toLowerCase() === "employee" ? (
                <Navigate to="/dashboard_emp/tickets" replace />
              ) : (
                <AllTickets />
              )}
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/geo-location-master"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <GeoLocationMasterPage />
            </ProtectedRoute>
          }
        />

        {/* Admin sidebar routes for alerts, contracts, devices, attendance, timesheets, leave, reports, and events */}
        <Route
          path="/dashboard/alerts"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell>
                <AlertPage />
              </DashboardShell>
            </ProtectedRoute>
          }
        />
        <Route
          path="/dashboard/alerts/:alertId"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell>
                <AlertPage />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/employment-contracts"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell customTitle="Pending Employment Contracts">
                <EmploymentContracts />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/device-registration"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell>
                <DeviceRegistration />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/attendance-logs"
          element={
            <ProtectedRoute allowedRoles={["admin", "manager"]}>
              <AttendanceLogs />
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/attendance-finalization"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <AttendanceFinalization />
            </ProtectedRoute>
          }
        />
        <Route
          path="/admin/attendance-finalization"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <AttendanceFinalization />
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/attendance-records"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <AttendanceRecord />
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/attendance-audit"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <AttendanceAudit />
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/regularization"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell>
                <RegularizationPage />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/dailytask"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell>
                <DailyTaskPage />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/timesheet-requests"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell>
                <TimesheetRequests />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/timesheet-requests/:employeeId"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell>
                <EmployeeTimesheetDetail />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/timesheet-records"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell>
                <TimesheetRecords />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/timesheet-management"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell>
                <TimesheetManagement />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/leave"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <LeaveApplication />
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/leave-balances"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell>
                <LeaveBalances />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/compoffs"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell>
                <CompOffs />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/comp-offs"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell>
                <CompOffs />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/leave-management-settings"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell>
                <LeaveManagementSettings />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/rollovers"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell>
                <Rollovers />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/reports"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell>
                <Reports />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/referral"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell>
                <EmployeeReferral />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/referral-records"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell>
                <ReferralRecords />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/events"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell>
                <EventsPage />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/setup-issues"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell>
                <SetupIssues />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/pending-requests"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell>
                <PendingRequests />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/process-alerts"
          element={
            <ProtectedRoute allowedRoles={["admin"]}>
              <DashboardShell>
                <ProcessAlerts />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        {/* FAQ, help desk, and notifications routes shared across authorized roles */}
        <Route
          path="/dashboard/faq"
          element={
            <ProtectedRoute allowedRoles={["admin", "manager", "teamleader", "employee", "user", "superadmin"]}>
              <DashboardShell>
                <FaqPage />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/faq"
          element={
            <ProtectedRoute allowedRoles={["admin", "manager", "teamleader", "employee", "user", "superadmin"]}>
              <DashboardShell>
                <FaqPage />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/help"
          element={
            <ProtectedRoute allowedRoles={["admin", "manager", "teamleader", "employee", "user", "superadmin"]}>
              <DashboardShell>
                <FaqPage />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/support"
          element={
            <ProtectedRoute allowedRoles={["admin", "manager", "teamleader", "employee", "user", "superadmin"]}>
              <DashboardShell>
                <FaqPage />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/manager/faq"
          element={
            <ProtectedRoute allowedRoles={["admin", "manager", "superadmin"]}>
              <DashboardShell>
                <FaqPage />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/help-desk"
          element={
            <ProtectedRoute allowedRoles={["admin", "manager", "teamleader", "employee", "user", "superadmin"]}>
              <DashboardShell>
                <FaqPage />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/help-desk"
          element={
            <ProtectedRoute allowedRoles={["admin", "manager", "teamleader", "employee", "user", "superadmin"]}>
              <DashboardShell>
                <FaqPage />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/dashboard/notifications"
          element={
            <ProtectedRoute allowedRoles={["admin", "manager", "teamleader", "employee", "user"]}>
              <DashboardShell>
                <AdminNotificationsPage />
              </DashboardShell>
            </ProtectedRoute>
          }
        />

        <Route
          path="/admin/notifications"
          element={
            <ProtectedRoute allowedRoles={["admin", "manager", "teamleader", "employee", "user"]}>
              <DashboardShell>
                <AdminNotificationsPage />
              </DashboardShell>
            </ProtectedRoute>
          }
        />



        {/* Wildcard fallback redirects unknown paths to the user portal or login */}
        <Route path="*" element={<AuthFallback />} />

      </Routes>

      {/* Mandatory password change modal shown when must_change_password is active */}
      <ChangePasswordModal
        isOpen={forceChangePassword}
        targetIdentifier={
          localStorage.getItem("loginEmail") ||
          (() => {
            try {
              const u = JSON.parse(localStorage.getItem("user") || "{}");
              return u.email || u.emp_code || "";
            } catch {
              return "";
            }
          })() ||
          localStorage.getItem("emp_code") ||
          ""
        }
        onSuccess={handleGlobalPasswordSuccess}
      />

      {/* Floating AI HR assistant chatbot widget */}
      <HRMSChatbot />
    </ErrorBoundary>
  );
}

export default App;