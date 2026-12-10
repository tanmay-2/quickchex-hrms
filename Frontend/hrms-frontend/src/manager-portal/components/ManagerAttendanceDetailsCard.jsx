// Purpose: Renders the logged-in manager's personal monthly Attendance Details card (month filter, CSV export, pagination, daily log modal).
// Connected files: ../services/managerApiService.js (getMyMonthlyAttendance), ./ManagerToast.jsx, TeamAttendance.jsx / AttendanceRecords.jsx.

// React hooks, Lucide icons, monthly attendance API helper, and toast notifications.

import React, { useState, useEffect, useMemo } from "react";
import {
  Calendar,
  Download,
  ChevronLeft,
  ChevronRight,
  X,
  Smartphone,
} from "lucide-react";
import { getMyMonthlyAttendance } from "../services/managerApiService";
import { managerToast } from "./ManagerToast";

// Purpose: Generate rolling month/year dropdown options spanning 24 months back and 12 months ahead.
// Inputs: none. Outputs: Array<{ label, year, month }>.
function generateMonthOptions() {
  const options = [];
  const now = new Date();
  for (let i = 12; i >= -24; i--) {
    const d = new Date(now.getFullYear(), now.getMonth() + i, 1);
    options.push({
      label: d.toLocaleDateString("en-US", { month: "long", year: "numeric" }),
      year: d.getFullYear(),
      month: d.getMonth() + 1,
    });
  }
  return options;
}

const MONTH_OPTIONS = generateMonthOptions();
const DEFAULT_INDEX = Math.max(
  0,
  MONTH_OPTIONS.findIndex(
    (m) => m.month === new Date().getMonth() + 1 && m.year === new Date().getFullYear()
  )
);

// Purpose: Convert a 12h/24h time string into minutes since midnight for worked-duration fallback math.
// Inputs: tStr time string. Outputs: integer minutes or null.
function parseTimeToMins(tStr) {
  if (!tStr || tStr === "—" || tStr === "-") return null;
  const match = String(tStr).match(/(\d{1,2}):(\d{2})(?::(\d{2}))?\s*(AM|PM)?/i);
  if (!match) return null;
  let h = parseInt(match[1], 10);
  const m = parseInt(match[2], 10);
  const ampm = match[4]?.toUpperCase();
  if (ampm === "PM" && h < 12) h += 12;
  if (ampm === "AM" && h === 12) h = 0;
  return h * 60 + m;
}

// Purpose: Parse worked hours string/number (e.g. "9h 15m", "9:15", 9.25) into total minutes.
// Inputs: wh worked-hours value. Outputs: integer minutes or null.
function parseWorkedMins(wh) {
  if (!wh || wh === "—" || wh === "-") return null;
  if (typeof wh === "number") return Math.round(wh * 60);
  const str = String(wh).trim();
  const hmMatch = str.match(/(\d+)\s*h(?:r|ours?)?\s*(\d+)?\s*m?/i);
  if (hmMatch) {
    return (parseInt(hmMatch[1], 10) || 0) * 60 + (parseInt(hmMatch[2], 10) || 0);
  }
  const colonMatch = str.match(/(\d{1,2}):(\d{2})/);
  if (colonMatch) {
    return parseInt(colonMatch[1], 10) * 60 + parseInt(colonMatch[2], 10);
  }
  const fl = parseFloat(str);
  return !isNaN(fl) && fl > 0 ? Math.round(fl * 60) : null;
}

// Purpose: Format daily worked duration from stored field or check-in/check-out time difference.
// Inputs: record object. Outputs: formatted duration string (e.g., "9h 05m") or em-dash.
function formatWorkedHours(record) {
  const inTime = record.checkIn || record.check_in;
  const outTime = record.checkOut || record.check_out;
  if (!inTime || inTime === "—" || inTime === "-") return "—";
  if (!outTime || outTime === "—" || outTime === "-") return "—";

  const rawHrs = record.workingHrs || record.hours || record.duration;
  if (
    rawHrs &&
    rawHrs !== "—" &&
    rawHrs !== "0h 00m" &&
    rawHrs !== "0hr 0min" &&
    rawHrs !== "0.00" &&
    rawHrs !== "0"
  ) {
    return rawHrs;
  }

  const startMins = parseTimeToMins(inTime);
  const endMins = parseTimeToMins(outTime);
  if (startMins !== null && endMins !== null && endMins >= startMins) {
    const diff = endMins - startMins;
    return `${Math.floor(diff / 60)}h ${String(diff % 60).padStart(2, "0")}m`;
  }
  return rawHrs || "—";
}

// Purpose: Determine normalized row status label (Holiday, Leave, Weekly Off, Present >=9h, or Invalid <9h).
// Inputs: r attendance record object. Outputs: status string.
function getRecordStatus(r) {
  const rawStatus = String(r.status || "").trim();
  if (
    r.isHoliday ||
    r.isWeeklyOff ||
    rawStatus === "Holiday" ||
    rawStatus === "Weekly Off" ||
    rawStatus.includes("Leave")
  ) {
    return rawStatus;
  }

  const inTime = r.checkIn || r.check_in;
  const outTime = r.checkOut || r.check_out;
  if (inTime && inTime !== "—" && inTime !== "-") {
    let totalMins = parseWorkedMins(r.workingHrs || r.hours || r.duration);
    if (totalMins === null && outTime && outTime !== "—" && outTime !== "-") {
      const inMins = parseTimeToMins(inTime);
      const outMins = parseTimeToMins(outTime);
      if (inMins !== null && outMins !== null && outMins >= inMins) {
        totalMins = outMins - inMins;
      }
    }
    if (totalMins === null && (!outTime || outTime === "—" || outTime === "-")) {
      const inMins = parseTimeToMins(inTime);
      if (inMins !== null) {
        const now = new Date();
        const currentMins = now.getHours() * 60 + now.getMinutes();
        totalMins = currentMins >= inMins ? currentMins - inMins : 0;
      }
    }
    if (totalMins === null || totalMins < 540) return "Invalid";
    return "Present";
  }
  return rawStatus || "Absent";
}

const STATUS_BADGE_MAP = {
  Present: { cls: "present", label: "Present" },
  Absent: { cls: "absent", label: "Absent" },
  Invalid: { cls: "invalid", label: "Invalid" },
  "Half Day": { cls: "half-day", label: "Half Day" },
  "Weekly Off": { cls: "weekly-off", label: "Weekly Off" },
  Holiday: { cls: "holiday", label: "Holiday" },
  "Punched In": { cls: "in-progress", label: "Punched In" },
  "In Progress": { cls: "in-progress", label: "In Progress" },
};

// Purpose: Render a styled status badge pill for a daily attendance row.
// Inputs: status string, optional holidayName string. Outputs: pill <span> element.
function renderStatusBadge(status, holidayName) {
  const s = String(status || "").trim();
  if (s === "Holiday") {
    return (
      <span className="mp-att-status-pill holiday">
        <span className="mp-att-status-dot" />
        {holidayName ? `Holiday (${holidayName})` : "Holiday"}
      </span>
    );
  }
  if (s.includes("Half Day")) {
    return (
      <span className="mp-att-status-pill half-day">
        <span className="mp-att-status-dot" /> Half Day
      </span>
    );
  }
  if (s.includes("Leave")) {
    return (
      <span className="mp-att-status-pill leave">
        <span className="mp-att-status-dot" /> {s}
      </span>
    );
  }
  const key = s === "invalid" ? "Invalid" : s;
  const entry = STATUS_BADGE_MAP[key] || { cls: "neutral", label: s || "Absent" };
  return (
    <span className={`mp-att-status-pill ${entry.cls}`}>
      <span className="mp-att-status-dot" /> {entry.label}
    </span>
  );
}

// Purpose: Render monthly attendance table/cards, CSV export, pagination, and daily punch log modal for manager's own attendance.
// Inputs: { refreshKey } optional counter forcing reload. Outputs: Attendance Details card + daily log modal.
export const ManagerAttendanceDetailsCard = ({ refreshKey = 0 }) => {
  const [selectedMonthIndex, setSelectedMonthIndex] = useState(
    DEFAULT_INDEX >= 0 ? DEFAULT_INDEX : 0
  );
  const [records, setRecords] = useState([]);
  const [loading, setLoading] = useState(true);
  const [currentPage, setCurrentPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [selectedDailyLog, setSelectedDailyLog] = useState(null);

  const activeMonth = MONTH_OPTIONS[selectedMonthIndex] || MONTH_OPTIONS[0];

  // Fetch monthly attendance on month change or global attendance/regularization update events.
  useEffect(() => {
    let mounted = true;

    const loadMonthly = (silent = false) => {
      if (!silent) setLoading(true);
      getMyMonthlyAttendance(activeMonth.year, activeMonth.month)
        .then((res) => {
          if (mounted) {
            setRecords(Array.isArray(res?.records) ? res.records : []);
          }
        })
        .catch((err) => {
          console.warn("Failed to load manager monthly attendance:", err?.message || err);
        })
        .finally(() => {
          if (mounted && !silent) setLoading(false);
        });
    };

    loadMonthly(false);

    const handleSync = () => {
      if (typeof document !== "undefined" && (document.hidden || document.visibilityState === "hidden")) return;
      loadMonthly(true);
    };

    window.addEventListener("attendance-updated", handleSync);
    window.addEventListener("regularization-updated", handleSync);
    return () => {
      mounted = false;
      window.removeEventListener("attendance-updated", handleSync);
      window.removeEventListener("regularization-updated", handleSync);
    };
  }, [activeMonth.year, activeMonth.month, refreshKey]);

  // Compute pagination slice and export filtered month records to CSV download.
  const totalRecords = records.length;
  const effectivePageSize = pageSize === 0 ? totalRecords || 1 : pageSize;
  const totalPages = Math.ceil(totalRecords / effectivePageSize) || 1;
  const startIndex = (currentPage - 1) * effectivePageSize;
  const endIndex = Math.min(startIndex + effectivePageSize, totalRecords);

  const currentRecords = useMemo(
    () => (pageSize === 0 ? records : records.slice(startIndex, endIndex)),
    [records, pageSize, startIndex, endIndex]
  );

  const handleExport = () => {
    if (!records.length) {
      managerToast.info("No attendance records to export for this period.");
      return;
    }
    const cleanVal = (val, fallback = "-") => {
      if (!val || val === "—") return fallback;
      return String(val).replace(/—/g, "-").replace(/"/g, '""');
    };
    const headers = ["Date", "Check In", "Check Out", "Working Hrs.", "Location", "Status"];
    const rows = records.map((r) =>
      [
        `"${cleanVal(r.formattedDate || r.date)}"`,
        `"${cleanVal(r.checkIn || r.check_in)}"`,
        `"${cleanVal(r.checkOut || r.check_out)}"`,
        `"${cleanVal(formatWorkedHours(r))}"`,
        `"${cleanVal(r.clientSiteName || r.location, "Main Office")}"`,
        `"${cleanVal(getRecordStatus(r))}"`,
      ].join(",")
    );
    const csv = [headers.join(","), ...rows].join("\n");
    const blob = new Blob(["\uFEFF", csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.setAttribute("download", `My_Attendance_${activeMonth.year}_${activeMonth.month}.csv`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
    managerToast.success(`Exported ${records.length} attendance records.`);
  };

  return (
    <>
      <div className="mp-card mp-att-details-card" id="manager-my-attendance-details-section">
        <div className="mp-att-details-header">
          <div className="mp-att-details-title-wrap">
            <div className="mp-att-icon-badge">
              <Calendar size={18} />
            </div>
            <div>
              <h2 className="mp-att-details-title">Attendance Details</h2>
              <p className="mp-att-details-subtitle">
                Your attendance records for the selected period
              </p>
            </div>
          </div>

          <div className="mp-att-details-actions">
            <label className="mp-att-month-select-wrap" htmlFor="mp-att-month-dropdown">
              <Calendar size={15} className="mp-att-month-icon" />
              <select
                id="mp-att-month-dropdown"
                aria-label="Select month"
                value={selectedMonthIndex}
                onChange={(e) => {
                  setSelectedMonthIndex(Number(e.target.value));
                  setCurrentPage(1);
                }}
                className="mp-att-month-select"
              >
                {MONTH_OPTIONS.map((m, idx) => (
                  <option key={idx} value={idx}>
                    {m.label}
                  </option>
                ))}
              </select>
            </label>

            <button
              type="button"
              className="mp-btn mp-btn-outline mp-btn-sm"
              onClick={handleExport}
              id="btn-export-manager-monthly-attendance"
            >
              <Download size={14} />
              <span>Export</span>
            </button>
          </div>
        </div>

        {/* Desktop Table View */}
        <div className="mp-att-table-desktop">
          <table className="mp-att-table">
            <thead>
              <tr>
                <th>Date</th>
                <th>Check In</th>
                <th>Check Out</th>
                <th>Working Hrs.</th>
                <th>Location</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr>
                  <td colSpan={6} className="mp-att-empty-cell">
                    Loading attendance records...
                  </td>
                </tr>
              ) : currentRecords.length === 0 ? (
                <tr>
                  <td colSpan={6} className="mp-att-empty-cell">
                    No attendance records found for this month.
                  </td>
                </tr>
              ) : (
                currentRecords.map((r, idx) => {
                  const isHoliday = r.status === "Holiday" || r.isHoliday;
                  const isWeeklyOff = r.status === "Weekly Off" || r.isWeeklyOff;
                  const locText = r.clientSiteName || r.location || "Main Office";
                  return (
                    <tr
                      key={idx}
                      onClick={() => setSelectedDailyLog(r)}
                      title="Click to view daily punch logs"
                      className={
                        isHoliday ? "is-holiday" : isWeeklyOff ? "is-weekly-off" : ""
                      }
                    >
                      <td className="mp-att-date-col">{r.formattedDate || r.date}</td>
                      <td className="mp-att-time-col">{r.checkIn || r.check_in || "—"}</td>
                      <td className="mp-att-time-col">{r.checkOut || r.check_out || "—"}</td>
                      <td className="mp-att-hrs-col">{formatWorkedHours(r)}</td>
                      <td className="mp-att-loc-col" title={locText}>
                        {locText}
                      </td>
                      <td>{renderStatusBadge(getRecordStatus(r), r.holidayName)}</td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>

        {/* Mobile Responsive Cards View */}
        <div className="mp-att-mobile-wrap">
          {loading ? (
            <div className="mp-att-empty-cell">Loading attendance records...</div>
          ) : currentRecords.length === 0 ? (
            <div className="mp-att-empty-cell">No attendance records found for this month.</div>
          ) : (
            currentRecords.map((r, idx) => (
              <div
                key={idx}
                className="mp-att-record-card"
                onClick={() => setSelectedDailyLog(r)}
              >
                <div className="mp-att-record-card-top">
                  <span className="mp-att-date-col">{r.formattedDate || r.date}</span>
                  {renderStatusBadge(getRecordStatus(r), r.holidayName)}
                </div>
                <div className="mp-att-record-card-grid">
                  <div>
                    <span className="mp-att-mob-label">Check In</span>
                    <span className="mp-att-mob-val">{r.checkIn || r.check_in || "—"}</span>
                  </div>
                  <div>
                    <span className="mp-att-mob-label">Check Out</span>
                    <span className="mp-att-mob-val">{r.checkOut || r.check_out || "—"}</span>
                  </div>
                  <div>
                    <span className="mp-att-mob-label">Hours</span>
                    <span className="mp-att-mob-val">{formatWorkedHours(r)}</span>
                  </div>
                  <div>
                    <span className="mp-att-mob-label">Location</span>
                    <span className="mp-att-mob-val" title={r.clientSiteName || r.location || "Office"}>
                      {r.clientSiteName || r.location || "Office"}
                    </span>
                  </div>
                </div>
              </div>
            ))
          )}
        </div>

        {/* Pagination Bar */}
        <div className="mp-att-pagination-bar">
          <div className="mp-att-pagination-left">
            <span className="mp-att-pagination-info">
              {loading
                ? "Loading records..."
                : totalRecords > 0
                ? `Showing ${startIndex + 1} to ${endIndex} of ${totalRecords} records`
                : "No records to display"}
            </span>
            <select
              aria-label="Records per page"
              value={pageSize}
              onChange={(e) => {
                setPageSize(Number(e.target.value));
                setCurrentPage(1);
              }}
              className="mp-att-pagesize-select"
            >
              <option value={10}>10 / page</option>
              <option value={15}>15 / page</option>
              <option value={31}>All Days</option>
            </select>
          </div>

          <div className="mp-att-pagination-controls">
            <button
              type="button"
              className="mp-att-page-nav-btn"
              disabled={currentPage <= 1}
              onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
              aria-label="Previous page"
            >
              <ChevronLeft size={16} />
            </button>

            {Array.from({ length: totalPages }, (_, i) => i + 1).map((pageNum) => (
              <button
                key={pageNum}
                type="button"
                className={`mp-att-page-num-btn ${currentPage === pageNum ? "active" : ""}`}
                onClick={() => setCurrentPage(pageNum)}
              >
                {pageNum}
              </button>
            ))}

            <button
              type="button"
              className="mp-att-page-nav-btn"
              disabled={currentPage >= totalPages}
              onClick={() => setCurrentPage((p) => Math.min(totalPages, p + 1))}
              aria-label="Next page"
            >
              <ChevronRight size={16} />
            </button>
          </div>
        </div>
      </div>

      {/* Daily Logs Modal */}
      {selectedDailyLog && (
        <div
          className="mp-att-modal-backdrop"
          onClick={() => setSelectedDailyLog(null)}
        >
          <div className="mp-att-modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="mp-att-modal-header">
              <div>
                <span className="mp-att-modal-tag">Attendance Log</span>
                <h3 className="mp-att-modal-title">Daily Logs</h3>
              </div>
              <button
                type="button"
                className="mp-att-modal-close"
                onClick={() => setSelectedDailyLog(null)}
                aria-label="Close"
              >
                <X size={18} strokeWidth={2.2} />
              </button>
            </div>

            <div className="mp-att-modal-sub">
              <div>
                <div className="mp-att-modal-date">
                  {selectedDailyLog.date || selectedDailyLog.formattedDate}
                </div>
                <div className="mp-att-modal-shift">
                  Shift:{" "}
                  {selectedDailyLog.shift_time ||
                    selectedDailyLog.shift ||
                    selectedDailyLog.timing ||
                    "09:30 AM - 06:30 PM"}
                </div>
              </div>
              {renderStatusBadge(
                getRecordStatus(selectedDailyLog),
                selectedDailyLog.holidayName
              )}
            </div>

            <div className="mp-att-modal-cols">
              <div>Time</div>
              <div>Location</div>
              <div style={{ textAlign: "center" }}>Type</div>
            </div>

            <div className="mp-att-modal-body">
              {(() => {
                const logs = [];
                const checkIn = selectedDailyLog.checkIn || selectedDailyLog.check_in;
                const checkOut = selectedDailyLog.checkOut || selectedDailyLog.check_out;
                const inLoc =
                  selectedDailyLog.punch_in_location ||
                  selectedDailyLog.location ||
                  selectedDailyLog.clientSiteName ||
                  "Office";
                const outLoc =
                  selectedDailyLog.punch_out_location ||
                  selectedDailyLog.location ||
                  selectedDailyLog.clientSiteName ||
                  "Office";

                if (checkOut && checkOut !== "—" && checkOut !== "-") {
                  logs.push({ key: "out", time: checkOut, location: outLoc });
                }
                if (checkIn && checkIn !== "—" && checkIn !== "-") {
                  logs.push({ key: "in", time: checkIn, location: inLoc });
                }

                if (logs.length === 0) {
                  return (
                    <div className="mp-att-empty-cell">
                      {selectedDailyLog.isHoliday
                        ? `Holiday (${selectedDailyLog.holidayName || "Holiday"})`
                        : selectedDailyLog.isWeeklyOff
                        ? "Weekly Off"
                        : selectedDailyLog.status?.includes("Leave")
                        ? selectedDailyLog.status
                        : "No punch logs recorded for this date."}
                    </div>
                  );
                }

                return logs.map((log) => (
                  <div key={log.key} className="mp-att-modal-row">
                    <div className="mp-att-modal-time">{log.time}</div>
                    <div className="mp-att-modal-loc">{log.location}</div>
                    <div className="mp-att-modal-type">
                      <Smartphone size={18} strokeWidth={2.2} />
                    </div>
                  </div>
                ));
              })()}
            </div>

            <div className="mp-att-modal-footer">
              <button
                type="button"
                className="mp-btn mp-btn-outline mp-btn-sm"
                onClick={() => setSelectedDailyLog(null)}
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
};

export default ManagerAttendanceDetailsCard;
