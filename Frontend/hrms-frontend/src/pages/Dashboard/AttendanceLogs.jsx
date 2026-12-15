/**
 * File: Frontend/hrms-frontend/src/pages/Dashboard/AttendanceLogs.jsx
 * Purpose: Dashboard page for viewing daily punch logs, filtering by month/employee, and inspecting punch details.
 * Connected files: AttendanceLogs.css, Dashboard.jsx, Sidebar.jsx, config/api.js.
 */
// UI Components:
//   • <MONTH_OPTIONS />
//   • <PAGE_SIZE />
//   • <API_BASE />
//   • <AttendanceLogs />
// Key Functions & Handlers:
//   • fetchLogs()
//   • handleReject()
//   • handleExport()
//   • handleDownloadSelfie()
//   • goto()
//   • generateMonthsList()
// ==============================================================================

import React, { useEffect, useMemo, useState } from "react";
import {
  Search,
  FileSpreadsheet,
  Download,
  Eye,
  RefreshCw,
  X,
  Clock,
  MapPin,
  Camera,
  AlertCircle,
  CheckCircle2,
  User,
  ShieldAlert,
} from "lucide-react";
import toast, { Toaster } from "react-hot-toast";
import { DashboardShell } from "../../components/header/DashboardHeader";
import "./AttendanceLogs.css";
import { getApiBaseUrl } from "../../services/apiClient";

/* ─── Months generator (Past 12 months) ─── */
function generateMonthsList() {
  const list = [];
  const now = new Date();
  for (let i = 0; i < 12; i++) {
    const d = new Date(now.getFullYear(), now.getMonth() - i, 1);
    const mName = d.toLocaleString("en-US", { month: "long" });
    list.push(`${mName}-${d.getFullYear()}`);
  }
  return list;
}

const MONTH_OPTIONS = generateMonthsList();
const PAGE_SIZE = 10;
const API_BASE = getApiBaseUrl();

export default function AttendanceLogs() {
  const userRole = localStorage.getItem("role")?.toLowerCase() || "employee";
  const isAdmin = userRole === "admin" || userRole === "superadmin" || userRole === "teamleader";
  const currentEmpCode = localStorage.getItem("emp_code") || localStorage.getItem("empCode") || "";
  const [month, setMonth] = useState(MONTH_OPTIONS[0]);
  const [query, setQuery] = useState("");
  const [typeFilter, setTypeFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");
  const [page, setPage] = useState(1);
  const [allRows, setAllRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [selectedSelfieRow, setSelectedSelfieRow] = useState(null);

  const fetchLogs = async (showToast = false) => {
    try {
      if (showToast) setRefreshing(true);
      else setLoading(true);

      const [monthName, yearStr] = month.split("-");
      const monthIndex =
        [
          "January", "February", "March", "April", "May", "June",
          "July", "August", "September", "October", "November", "December",
        ].indexOf(monthName) + 1;
      const yr = Number(yearStr) || new Date().getFullYear();

      const token = localStorage.getItem("token") || localStorage.getItem("authToken");
      const headers = {
        "Content-Type": "application/json",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      };

      const res = await fetch(
        `${API_BASE}/api/v1/attendance/admin/logs?month=${monthIndex}&year=${yr}`,
        { headers }
      );

      if (!res.ok) {
        throw new Error(`Failed to load logs: HTTP ${res.status}`);
      }

      const data = await res.json();
      if (Array.isArray(data)) {
        setAllRows(data);
        if (showToast) {
          toast.success(`Refreshed ${data.length} logs for ${month}`);
        }
      } else {
        setAllRows([]);
      }
    } catch (err) {
      console.error("Error loading attendance logs:", err);
      setAllRows([]);
      toast.error("Could not fetch attendance logs. Check server connection.");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  };

  useEffect(() => {
    fetchLogs();
    setPage(1);
  }, [month]);

  /* ── Group & Consolidate Rows (1 Row Per Employee Per Date) ── */
  const consolidatedRows = useMemo(() => {
    const map = new Map();

    allRows.forEach((r) => {
      const emp = String(r.code || r.emp_code || "").trim().toLowerCase();
      const dt = String(r.date || "").trim();
      const key = `${emp}_${dt}`;

      const pIn = r.punchIn && r.punchIn !== "—" ? r.punchIn : (r.captureType === "Check In" ? r.time : null);
      const pOut = r.punchOut && r.punchOut !== "—" ? r.punchOut : (r.captureType === "Check Out" ? r.time : null);
      const sIn = r.selfieIn || (r.captureType === "Check In" ? r.selfie : null);
      const sOut = r.selfieOut || (r.captureType === "Check Out" ? r.selfie : null);
      const locIn = r.punchInLocation || (r.captureType === "Check In" ? r.location : null);
      const locOut = r.punchOutLocation || (r.captureType === "Check Out" ? r.location : null);

      if (!map.has(key)) {
        map.set(key, {
          ...r,
          id: r.id || key,
          punchIn: pIn || "—",
          punchOut: pOut || "—",
          selfieIn: sIn || "",
          selfieOut: sOut || "",
          selfie: sIn || sOut || r.selfie || "",
          punchInLocation: locIn || r.location || "GPS / Office",
          punchOutLocation: locOut || r.location || "GPS / Office",
          captureType: r.captureType || (pIn && pOut ? "Check In & Out" : pIn ? "Check In" : "Check Out"),
        });
      } else {
        const existing = map.get(key);
        if (pIn && pIn !== "—") existing.punchIn = pIn;
        if (pOut && pOut !== "—") existing.punchOut = pOut;
        if (sIn) existing.selfieIn = sIn;
        if (sOut) existing.selfieOut = sOut;
        if (locIn) existing.punchInLocation = locIn;
        if (locOut) existing.punchOutLocation = locOut;
        if (!existing.location || existing.location === "GPS / Office") {
          existing.location = r.location || existing.location;
        }
        if (r.status && r.status.toLowerCase() !== "punched in") {
          existing.status = r.status;
        }
        if (existing.punchIn !== "—" && existing.punchOut !== "—") {
          existing.captureType = "Check In & Out";
        } else if (existing.punchIn !== "—") {
          existing.captureType = "Check In";
        } else if (existing.punchOut !== "—") {
          existing.captureType = "Check Out";
        }
        if (!existing.selfie) {
          existing.selfie = existing.selfieIn || existing.selfieOut;
        }
      }
    });

    return Array.from(map.values());
  }, [allRows]);

  /* ── Filtered & Search ── */
  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return consolidatedRows.filter((r) => {
      if (!isAdmin && currentEmpCode && r.code && String(r.code).toLowerCase() !== String(currentEmpCode).toLowerCase()) {
        return false;
      }
      // Type Filter
      if (typeFilter !== "all") {
        if (typeFilter === "Check In" && r.punchIn === "—") return false;
        if (typeFilter === "Check Out" && r.punchOut === "—") return false;
        if (typeFilter === "Both" && (r.punchIn === "—" || r.punchOut === "—")) return false;
      }
      // Status Filter
      if (statusFilter !== "all" && (r.status || "").toLowerCase() !== statusFilter.toLowerCase()) {
        return false;
      }
      // Text Search
      if (!q) return true;
      return (
        (r.name || "").toLowerCase().includes(q) ||
        (r.code || "").toLowerCase().includes(q) ||
        (r.location || "").toLowerCase().includes(q) ||
        (r.captureType || "").toLowerCase().includes(q) ||
        (r.date || "").toLowerCase().includes(q)
      );
    });
  }, [consolidatedRows, query, typeFilter, statusFilter, isAdmin, currentEmpCode]);

  /* ── KPI Stats ── */
  const stats = useMemo(() => {
    const total = consolidatedRows.length;
    const checkIns = consolidatedRows.filter((r) => r.punchIn && r.punchIn !== "—").length;
    const checkOuts = consolidatedRows.filter((r) => r.punchOut && r.punchOut !== "—").length;
    const late = consolidatedRows.filter(
      (r) => (r.status || "").toLowerCase() === "late" || (r.remark || "").toLowerCase().includes("late")
    ).length;
    const present = consolidatedRows.filter(
      (r) => (r.status || "").toLowerCase() === "present"
    ).length;
    return { total, checkIns, checkOuts, late, present };
  }, [consolidatedRows]);

  /* ── Pagination ── */
  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages);
  const pageRows = filtered.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE);

  const pageItems = useMemo(() => {
    const t = totalPages;
    if (t <= 10) return Array.from({ length: t }, (_, i) => i + 1);
    const head = [1, 2, 3, 4, 5, 6, 7, 8, 9];
    if (safePage > 9 && safePage < t - 1) {
      return [...head, "…", safePage, "…", t - 1, t];
    }
    return [...head, "…", t - 1, t];
  }, [totalPages, safePage]);

  /* ── Export CSV ── */
  const handleExport = () => {
    if (filtered.length === 0) {
      toast.error("No log entries available to export.");
      return;
    }

    const isSundayOrFourthSaturday = (dateStr) => {
      if (!dateStr) return false;
      const s = String(dateStr).trim();
      let dObj = null;
      const isoMatch = s.match(/^(\d{4})-(\d{2})-(\d{2})/);
      const dmyMatch = s.match(/^(\d{2})-(\d{2})-(\d{4})/);
      if (isoMatch) {
        dObj = new Date(Number(isoMatch[1]), Number(isoMatch[2]) - 1, Number(isoMatch[3]));
      } else if (dmyMatch) {
        dObj = new Date(Number(dmyMatch[3]), Number(dmyMatch[2]) - 1, Number(dmyMatch[1]));
      } else {
        const parsed = new Date(s);
        if (!Number.isNaN(parsed.getTime())) dObj = parsed;
      }
      if (!dObj || Number.isNaN(dObj.getTime())) return false;
      const day = dObj.getDay();
      const dom = dObj.getDate();
      return day === 0 || (day === 6 && dom >= 22 && dom <= 28);
    };

    const cleanVal = (val, fallback = "-") => {
      const s = val == null ? "" : String(val).trim();
      if (!s || s === "—" || s === "-" || s.toUpperCase() === "N/A") return fallback;
      return s.replace(/—/g, "-");
    };

    const header = "Employee Name,Employee Code,Date,Punch In,Punch Out,Punch In Location,Punch Out Location,Status,Remarks\n";
    const body = filtered
      .map((r) => {
        const isOffDay =
          isSundayOrFourthSaturday(r.date) ||
          /week(ly)?\s*off/i.test(String(r.status || ""));
        const emptyTimingFallback = isOffDay ? "Weekly Off" : "-";
        const punchInVal = cleanVal(r.punchIn, emptyTimingFallback);
        const punchOutVal = cleanVal(r.punchOut, emptyTimingFallback);
        const hasPunchIn = punchInVal !== "-" && punchInVal !== "Weekly Off";
        const hasPunchOut = punchOutVal !== "-" && punchOutVal !== "Weekly Off";
        const punchInLoc = hasPunchIn ? cleanVal(r.punchInLocation || r.location) : emptyTimingFallback;
        const punchOutLoc = hasPunchOut ? cleanVal(r.punchOutLocation || r.location) : emptyTimingFallback;
        return [
          `"${(r.name || "").replace(/"/g, '""')}"`,
          `"${(r.code || "").replace(/"/g, '""')}"`,
          `"${(r.date || "").replace(/"/g, '""')}"`,
          `"${punchInVal}"`,
          `"${punchOutVal}"`,
          `"${punchInLoc.replace(/"/g, '""')}"`,
          `"${punchOutLoc.replace(/"/g, '""')}"`,
          `"${(r.status || "Present").replace(/"/g, '""')}"`,
          `"${cleanVal(r.remark, "").replace(/"/g, '""')}"`,
        ].join(",");
      })
      .join("\n");

    const blob = new Blob(["\uFEFF", header + body], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `attendance-logs-${month}.csv`;
    a.click();
    URL.revokeObjectURL(url);
    toast.success(`Exported ${filtered.length} log rows successfully`);
  };

  /* ── Selfie Download ── */
  const handleDownloadPhoto = (url, filename, empName) => {
    if (url && (url.startsWith("http") || url.startsWith("data:"))) {
      const a = document.createElement("a");
      a.href = url;
      a.download = filename || `selfie-${Date.now()}.jpg`;
      a.click();
      toast.success(`Downloaded selfie for ${empName || "employee"}`);
    } else {
      toast("No image capture stored on device for this punch.", { icon: "📷" });
    }
  };

  const goto = (p) => {
    if (p < 1 || p > totalPages || p === safePage) return;
    setPage(p);
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  return (
    <DashboardShell
      customTitle="Attendance Logs"
      customSubtitle="Raw check-in and check-out punch logs captured across all devices"
    >
      <div className="attendance-logs-page">
        <Toaster position="top-right" />

        {/* ── KPI Summary Cards ── */}
        <div className="al-stats-grid">
          <div className="al-stat-card">
            <div className="al-stat-icon-wrap al-stat-purple">
              <Clock size={20} />
            </div>
            <div className="al-stat-info">
              <span className="al-stat-val">{stats.total}</span>
              <span className="al-stat-lbl">Total Logs</span>
            </div>
          </div>

          <div className="al-stat-card">
            <div className="al-stat-icon-wrap al-stat-green">
              <CheckCircle2 size={20} />
            </div>
            <div className="al-stat-info">
              <span className="al-stat-val">{stats.checkIns}</span>
              <span className="al-stat-lbl">Check Ins</span>
            </div>
          </div>

          <div className="al-stat-card">
            <div className="al-stat-icon-wrap al-stat-blue">
              <Clock size={20} />
            </div>
            <div className="al-stat-info">
              <span className="al-stat-val">{stats.checkOuts}</span>
              <span className="al-stat-lbl">Check Outs</span>
            </div>
          </div>

          <div className="al-stat-card">
            <div className="al-stat-icon-wrap al-stat-amber">
              <AlertCircle size={20} />
            </div>
            <div className="al-stat-info">
              <span className="al-stat-val">{stats.late}</span>
              <span className="al-stat-lbl">Late Punches</span>
            </div>
          </div>

          <div className="al-stat-card">
            <div className="al-stat-icon-wrap al-stat-purple">
              <User size={20} />
            </div>
            <div className="al-stat-info">
              <span className="al-stat-val">{stats.present}</span>
              <span className="al-stat-lbl">Present</span>
            </div>
          </div>
        </div>

        {/* ── Toolbar ── */}
        <div className="al-toolbar">
          <div className="al-toolbar-controls">
            <div className="al-search-wrap">
              <Search size={16} className="al-search-icon" />
              <input
                type="text"
                className="al-search-input"
                placeholder="Search employee / code / location"
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setPage(1);
                }}
              />
            </div>

            <select
              className="al-month-select"
              value={typeFilter}
              onChange={(e) => {
                setTypeFilter(e.target.value);
                setPage(1);
              }}
              title="Filter by Punch Type"
            >
              <option value="all">All Types</option>
              <option value="Check In">Check In</option>
              <option value="Check Out">Check Out</option>
              <option value="Both">Both Punched</option>
            </select>

            <select
              className="al-month-select"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setPage(1);
              }}
              title="Filter by Status"
            >
              <option value="all">All Status</option>
              <option value="Present">Present</option>
              <option value="Late">Late</option>
              <option value="Rejected">Rejected</option>
            </select>

            <select
              className="al-month-select"
              value={month}
              onChange={(e) => {
                setMonth(e.target.value);
                setPage(1);
              }}
            >
              {MONTH_OPTIONS.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>

            <button
              type="button"
              className="al-btn-secondary"
              onClick={() => fetchLogs(true)}
              disabled={refreshing || loading}
              title="Refresh Logs"
            >
              <RefreshCw size={15} className={refreshing ? "al-spin" : ""} />
              Refresh
            </button>

            <button type="button" className="al-export-btn" onClick={handleExport}>
              <FileSpreadsheet size={16} />
              Export
            </button>
          </div>
        </div>

        {/* ── Table Card ── */}
        <div className="al-table-card">
          {/* Desktop Table View (Screens > 768px) */}
          <div className="al-table-scroll al-desktop-only">
            <table className="al-table">
              <thead>
                <tr>
                  <th>Employee Name</th>
                  <th>Employee Code</th>
                  <th>Date</th>
                  <th>Punch In</th>
                  <th>Punch Out</th>
                  <th>Punch In Location</th>
                  <th>Punch Out Location</th>
                  <th>Status</th>
                  <th>Remarks</th>
                  <th>Selfie</th>
                </tr>
              </thead>
              <tbody>
                {loading ? (
                  <tr>
                    <td colSpan={10} className="al-empty">
                      <div className="al-empty-icon">
                        <RefreshCw size={24} className="al-spin" />
                      </div>
                      <div>Loading attendance punch logs...</div>
                    </td>
                  </tr>
                ) : pageRows.length > 0 ? (
                  pageRows.map((row) => {
                    const isRejected = (row.status || "").toLowerCase() === "rejected";
                    const isLate = (row.status || "").toLowerCase() === "late";
                    const pIn = row.punchIn || "—";
                    const pOut = row.punchOut || "—";
                    const hasIn = pIn !== "—" && pIn !== "-";
                    const hasOut = pOut !== "—" && pOut !== "-";
                    const pInLoc = hasIn ? (row.punchInLocation || row.location || "—") : "—";
                    const pOutLoc = hasOut ? (row.punchOutLocation || row.location || "—") : "—";

                    return (
                      <tr key={row.id} className={isRejected ? "al-row-rejected" : ""}>
                        <td>
                          <div className="al-emp-cell">
                            <span className={`al-avatar ${row.avatarClass}`}>{row.initials}</span>
                            <span className="al-emp-name" title={row.name}>
                              {row.name}
                            </span>
                          </div>
                        </td>
                        <td className="al-code">{row.code}</td>
                        <td className="al-date">{row.date}</td>
                        <td className="al-time al-punch-in">
                          <strong style={{ color: hasIn ? "#16a34a" : "#94a3b8" }}>
                            {pIn}
                          </strong>
                        </td>
                        <td className="al-time al-punch-out">
                          <strong style={{ color: hasOut ? "#dc2626" : "#94a3b8" }}>
                            {pOut}
                          </strong>
                        </td>
                        <td className="al-location" title={pInLoc}>
                          {hasIn ? (
                            <>
                              <MapPin size={13} style={{ display: "inline", marginRight: 4, verticalAlign: -1 }} />
                              {pInLoc}
                            </>
                          ) : (
                            <span style={{ color: "#94a3b8" }}>—</span>
                          )}
                        </td>
                        <td className="al-location" title={pOutLoc}>
                          {hasOut ? (
                            <>
                              <MapPin size={13} style={{ display: "inline", marginRight: 4, verticalAlign: -1 }} />
                              {pOutLoc}
                            </>
                          ) : (
                            <span style={{ color: "#94a3b8" }}>—</span>
                          )}
                        </td>
                        <td>
                          <span
                            className={`al-pill ${
                              isRejected
                                ? "al-status-rejected"
                                : isLate
                                ? "al-status-late"
                                : "al-status-present"
                            }`}
                          >
                            {row.status || "Present"}
                          </span>
                        </td>
                        <td className="al-remark">{row.remark && row.remark !== "—" ? row.remark : "—"}</td>
                        <td>
                          <div className="al-selfie-cell">
                            <div className="al-selfie-group">
                              {/* Punch In Selfie */}
                              {row.selfieIn ? (
                                <div className="al-selfie-item al-selfie-in">
                                  <span className="al-selfie-tag in">In</span>
                                  <button
                                    type="button"
                                    className="al-selfie-btn"
                                    title="View Check In Selfie"
                                    onClick={() => setSelectedSelfieRow(row)}
                                  >
                                    <Eye size={12} />
                                  </button>
                                  <button
                                    type="button"
                                    className="al-selfie-btn"
                                    title="Download Check In Selfie"
                                    onClick={() =>
                                      handleDownloadPhoto(
                                        row.selfieIn,
                                        `selfie-in-${row.code}-${row.date}.jpg`,
                                        row.name
                                      )
                                    }
                                  >
                                    <Download size={12} />
                                  </button>
                                </div>
                              ) : (
                                <span className="al-selfie-empty" title="No check-in selfie">In: —</span>
                              )}

                              {/* Punch Out Selfie */}
                              {row.selfieOut ? (
                                <div className="al-selfie-item al-selfie-out">
                                  <span className="al-selfie-tag out">Out</span>
                                  <button
                                    type="button"
                                    className="al-selfie-btn"
                                    title="View Check Out Selfie"
                                    onClick={() => setSelectedSelfieRow(row)}
                                  >
                                    <Eye size={12} />
                                  </button>
                                  <button
                                    type="button"
                                    className="al-selfie-btn"
                                    title="Download Check Out Selfie"
                                    onClick={() =>
                                      handleDownloadPhoto(
                                        row.selfieOut,
                                        `selfie-out-${row.code}-${row.date}.jpg`,
                                        row.name
                                      )
                                    }
                                  >
                                    <Download size={12} />
                                  </button>
                                </div>
                              ) : (
                                <span className="al-selfie-empty" title="No check-out selfie">Out: —</span>
                              )}
                            </div>
                          </div>
                        </td>
                      </tr>
                    );
                  })
                ) : (
                  <tr>
                    <td colSpan={10} className="al-empty">
                      <div className="al-empty-icon">
                        <Clock size={28} />
                      </div>
                      <div style={{ fontWeight: 600, color: "var(--al-ink)" }}>
                        No punch logs found for {month}
                      </div>
                      <div style={{ fontSize: 13, marginTop: 4 }}>
                        {query
                          ? "Try adjusting your search query or filters"
                          : "Punch events recorded via mobile app or web portal will appear here automatically."}
                      </div>
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>

          {/* Mobile Card List View (Screens <= 768px) */}
          <div className="al-mobile-cards-list al-mobile-only">
            {loading ? (
              <div className="al-empty al-mob-empty-card">
                <div className="al-empty-icon">
                  <RefreshCw size={24} className="al-spin" />
                </div>
                <div>Loading attendance punch logs...</div>
              </div>
            ) : pageRows.length > 0 ? (
              pageRows.map((row) => {
                const isRejected = (row.status || "").toLowerCase() === "rejected";
                const isLate = (row.status || "").toLowerCase() === "late";
                const pIn = row.punchIn || "—";
                const pOut = row.punchOut || "—";

                return (
                  <article key={`mob-${row.id}`} className={`al-mobile-card ${isRejected ? "al-card-rejected" : ""}`}>
                    {/* Header: Avatar, Name, Code & Status Pill */}
                    <div className="al-mob-card-head">
                      <div className="al-mob-user">
                        <span className={`al-avatar ${row.avatarClass}`}>{row.initials}</span>
                        <div className="al-mob-user-text">
                          <span className="al-mob-name">{row.name}</span>
                          <span className="al-mob-code"><code>{row.code}</code></span>
                        </div>
                      </div>
                      <span
                        className={`al-pill ${
                          isRejected
                            ? "al-status-rejected"
                            : isLate
                            ? "al-status-late"
                            : "al-status-present"
                        }`}
                      >
                        {row.status || "Present"}
                      </span>
                    </div>

                    {/* Metadata Grid */}
                    <div className="al-mob-grid">
                      <div className="al-mob-grid-item">
                        <span className="al-mob-grid-lbl">Punch In</span>
                        <span className="al-mob-grid-val" style={{ color: pIn !== "—" ? "#16a34a" : "#94a3b8" }}>
                          <Clock size={12} className="al-mob-sub-icon" />
                          <strong>{pIn}</strong>
                          <span className="al-mob-date-sub">{row.date}</span>
                        </span>
                      </div>

                      <div className="al-mob-grid-item">
                        <span className="al-mob-grid-lbl">Punch Out</span>
                        <span className="al-mob-grid-val" style={{ color: pOut !== "—" ? "#dc2626" : "#94a3b8" }}>
                          <Clock size={12} className="al-mob-sub-icon" />
                          <strong>{pOut}</strong>
                          <span className="al-mob-date-sub">{row.date}</span>
                        </span>
                      </div>

                      <div className="al-mob-grid-item">
                        <span className="al-mob-grid-lbl">Capture Type</span>
                        <span
                          className={`al-pill ${
                            row.captureType === "Check In"
                              ? "al-pill-in"
                              : row.captureType === "Check Out"
                              ? "al-pill-out"
                              : "al-pill-auto"
                          }`}
                        >
                          {row.captureType}
                        </span>
                      </div>

                      <div className="al-mob-grid-item al-mob-grid-full">
                        <span className="al-mob-grid-lbl">Location</span>
                        <span className="al-mob-grid-val al-mob-loc-val" title={row.location}>
                          <MapPin size={13} className="al-mob-sub-icon" />
                          <span>{row.location || "Office"}</span>
                        </span>
                      </div>

                      {row.createdAt && (
                        <div className="al-mob-grid-item al-mob-grid-full">
                          <span className="al-mob-grid-lbl">Created At</span>
                          <span className="al-mob-created-txt">{row.createdAt}</span>
                        </div>
                      )}
                    </div>

                    {/* Action Buttons Row */}
                    <div className="al-mob-actions">
                      <button
                        type="button"
                        className="al-mob-action-btn al-mob-btn-secondary"
                        onClick={() => setSelectedSelfieRow(row)}
                        title="View details & selfie"
                      >
                        <Eye size={14} />
                        <span>Selfies & Details</span>
                      </button>

                      {row.selfieIn && (
                        <button
                          type="button"
                          className="al-mob-action-btn al-mob-btn-secondary"
                          onClick={() =>
                            handleDownloadPhoto(
                              row.selfieIn,
                              `selfie-in-${row.code}-${row.date}.jpg`,
                              row.name
                            )
                          }
                          title="Download Check In Selfie"
                        >
                          <Download size={14} />
                          <span>In Selfie</span>
                        </button>
                      )}

                      {row.selfieOut && (
                        <button
                          type="button"
                          className="al-mob-action-btn al-mob-btn-secondary"
                          onClick={() =>
                            handleDownloadPhoto(
                              row.selfieOut,
                              `selfie-out-${row.code}-${row.date}.jpg`,
                              row.name
                            )
                          }
                          title="Download Check Out Selfie"
                        >
                          <Download size={14} />
                          <span>Out Selfie</span>
                        </button>
                      )}
                    </div>
                  </article>
                );
              })
            ) : (
              <div className="al-empty al-mob-empty-card">
                <div className="al-empty-icon">
                  <Clock size={28} />
                </div>
                <div style={{ fontWeight: 600, color: "var(--al-ink)" }}>
                  No punch logs found for {month}
                </div>
                <div style={{ fontSize: 13, marginTop: 4 }}>
                  {query
                    ? "Try adjusting your search query or filters"
                    : "Punch events recorded via mobile app or web portal will appear here automatically."}
                </div>
              </div>
            )}
          </div>

          {/* ── Pagination ── */}
          {filtered.length > 0 && (
            <div className="al-pagination">
              <span
                style={{
                  marginRight: "auto",
                  fontSize: 12.5,
                  color: "var(--al-ink-muted)",
                }}
              >
                Showing {(safePage - 1) * PAGE_SIZE + 1} to{" "}
                {Math.min(safePage * PAGE_SIZE, filtered.length)} of {filtered.length} logs
              </span>
              <button
                type="button"
                className="al-page-nav"
                disabled={safePage === 1}
                onClick={() => goto(safePage - 1)}
              >
                &#8592; Previous
              </button>
              {pageItems.map((item, idx) =>
                typeof item === "number" ? (
                  <button
                    key={`${item}-${idx}`}
                    type="button"
                    className={`al-page-num${item === safePage ? " is-active" : ""}`}
                    onClick={() => goto(item)}
                  >
                    {item}
                  </button>
                ) : (
                  <span key={`gap-${idx}`} className="al-page-gap">
                    &#8230;
                  </span>
                )
              )}
              <button
                type="button"
                className="al-page-nav"
                disabled={safePage === totalPages}
                onClick={() => goto(safePage + 1)}
              >
                Next &#8594;
              </button>
            </div>
          )}
        </div>

        {/* ── Selfie & Details Modal ── */}
        {selectedSelfieRow && (
          <div
            className="al-modal-backdrop"
            onClick={(e) => {
              if (e.target === e.currentTarget) setSelectedSelfieRow(null);
            }}
          >
            <div className="al-modal-card al-modal-card-wide">
              <div className="al-modal-header">
                <h3>Punch Verification Details</h3>
                <button
                  type="button"
                  className="al-modal-close"
                  onClick={() => setSelectedSelfieRow(null)}
                >
                  <X size={18} />
                </button>
              </div>

              <div className="al-modal-body">
                {/* Dual Selfie Images Grid */}
                <div className="al-modal-selfies-grid">
                  {/* Punch In Selfie */}
                  <div className="al-modal-selfie-box">
                    <span className="al-modal-selfie-title in">
                      <CheckCircle2 size={13} /> Punch In Selfie
                    </span>
                    {selectedSelfieRow.selfieIn &&
                    (selectedSelfieRow.selfieIn.startsWith("http") || selectedSelfieRow.selfieIn.startsWith("data:")) ? (
                      <>
                        <img src={selectedSelfieRow.selfieIn} alt="Punch In Selfie" />
                        <div style={{ marginTop: 8, fontSize: 12, color: "#16a34a", fontWeight: 600 }}>
                          Punch In: {selectedSelfieRow.punchIn}
                        </div>
                        <button
                          type="button"
                          className="al-btn-secondary"
                          style={{ marginTop: 6, fontSize: 11.5, padding: "4px 8px" }}
                          onClick={() =>
                            handleDownloadPhoto(
                              selectedSelfieRow.selfieIn,
                              `selfie-in-${selectedSelfieRow.code}-${selectedSelfieRow.date}.jpg`,
                              selectedSelfieRow.name
                            )
                          }
                        >
                          <Download size={13} /> Download In Image
                        </button>
                      </>
                    ) : (
                      <div className="al-modal-placeholder" style={{ minHeight: 120 }}>
                        <Camera size={28} />
                        <p style={{ margin: "4px 0 0", fontSize: 12, fontWeight: 500 }}>No Check In Selfie</p>
                        <span style={{ fontSize: 11, opacity: 0.7 }}>Web or Biometric verified</span>
                      </div>
                    )}
                  </div>

                  {/* Punch Out Selfie */}
                  <div className="al-modal-selfie-box">
                    <span className="al-modal-selfie-title out">
                      <Clock size={13} /> Punch Out Selfie
                    </span>
                    {selectedSelfieRow.selfieOut &&
                    (selectedSelfieRow.selfieOut.startsWith("http") || selectedSelfieRow.selfieOut.startsWith("data:")) ? (
                      <>
                        <img src={selectedSelfieRow.selfieOut} alt="Punch Out Selfie" />
                        <div style={{ marginTop: 8, fontSize: 12, color: "#dc2626", fontWeight: 600 }}>
                          Punch Out: {selectedSelfieRow.punchOut}
                        </div>
                        <button
                          type="button"
                          className="al-btn-secondary"
                          style={{ marginTop: 6, fontSize: 11.5, padding: "4px 8px" }}
                          onClick={() =>
                            handleDownloadPhoto(
                              selectedSelfieRow.selfieOut,
                              `selfie-out-${selectedSelfieRow.code}-${selectedSelfieRow.date}.jpg`,
                              selectedSelfieRow.name
                            )
                          }
                        >
                          <Download size={13} /> Download Out Image
                        </button>
                      </>
                    ) : (
                      <div className="al-modal-placeholder" style={{ minHeight: 120 }}>
                        <Camera size={28} />
                        <p style={{ margin: "4px 0 0", fontSize: 12, fontWeight: 500 }}>No Check Out Selfie</p>
                        <span style={{ fontSize: 11, opacity: 0.7 }}>Web or Biometric verified</span>
                      </div>
                    )}
                  </div>
                </div>

                <div className="al-modal-meta">
                  <div className="al-modal-row">
                    <span className="al-modal-label">Employee:</span>
                    <span className="al-modal-val">
                      {selectedSelfieRow.name} ({selectedSelfieRow.code})
                    </span>
                  </div>
                  <div className="al-modal-row">
                    <span className="al-modal-label">Date:</span>
                    <span className="al-modal-val">{selectedSelfieRow.date}</span>
                  </div>
                  <div className="al-modal-row">
                    <span className="al-modal-label">Punch In:</span>
                    <span className="al-modal-val" style={{ color: "#16a34a", fontWeight: 600 }}>
                      {selectedSelfieRow.punchIn}
                    </span>
                  </div>
                  <div className="al-modal-row">
                    <span className="al-modal-label">Punch Out:</span>
                    <span className="al-modal-val" style={{ color: "#dc2626", fontWeight: 600 }}>
                      {selectedSelfieRow.punchOut}
                    </span>
                  </div>
                  <div className="al-modal-row">
                    <span className="al-modal-label">Location:</span>
                    <span className="al-modal-val" style={{ textAlign: "right", maxWidth: 220 }}>
                      {selectedSelfieRow.location}
                    </span>
                  </div>
                  <div className="al-modal-row">
                    <span className="al-modal-label">Status / Remark:</span>
                    <span className="al-modal-val">
                      {selectedSelfieRow.status || "Present"}
                      {selectedSelfieRow.remark ? ` (${selectedSelfieRow.remark})` : ""}
                    </span>
                  </div>
                </div>
              </div>

              <div className="al-modal-footer">
                <button
                  type="button"
                  className="al-export-btn"
                  onClick={() => setSelectedSelfieRow(null)}
                >
                  Close
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    </DashboardShell>
  );
}
