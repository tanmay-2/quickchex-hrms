/**
 * File: Frontend/hrms-frontend/src/pages/EmployeePortal/api.js
 * Purpose: Thin API wrapper for EmployeePortal pages, delegating to services/apiClient.js.
 * Connected files: services/apiClient.js, EmployeePortal pages.
 */
// ==============================================================================

import { apiRequest, getApiUrl, authHeaders } from '../../services/apiClient';

export async function fetchApi(endpoint, options = {}) {
  return await apiRequest(endpoint, options);
}

// API Methods
export const api = {
  // Auth
  login: (data) => fetchApi('/api/v1/auth/login', { method: 'POST', body: JSON.stringify(data) }),
  verifyOtp: (data) => fetchApi('/api/v1/auth/verify-otp', { method: 'POST', body: JSON.stringify(data) }),
  resendOtp: (data) => fetchApi('/api/v1/auth/resend-otp', { method: 'POST', body: JSON.stringify(data) }),

  // Dashboard
  getDashboardSummary: () => fetchApi('/api/v1/dashboard/summary'),

  // Profile & Employees
  getMyProfile: () => fetchApi('/api/v1/profile/me'),
  updateProfile: (empCode, data) => fetchApi(`/api/v1/profile/${encodeURIComponent(empCode)}`, { method: 'PUT', body: JSON.stringify(data) }),
  getEmployees: () => fetchApi('/api/v1/profile/employees/'),
  getEmployeeStats: () => fetchApi('/api/v1/profile/employees/stats'),
  getEmployeeAttendanceSummary: (empCode) => fetchApi(`/api/v1/attendance/summary/${encodeURIComponent(empCode)}`),
  getEmployeeAttendance: (empCode) => fetchApi(`/api/v1/attendance/employee/${encodeURIComponent(empCode)}`),

  // Attendance
  getAttendanceRecords: () => fetchApi('/api/v1/attendance/records'),
  getMonthlyAttendanceSummary: (year, month, range = 4) => {
    const q = [];
    if (year) q.push(`year=${year}`);
    if (month) q.push(`month=${month}`);
    if (range) q.push(`range_months=${range}`);
    const qs = q.length > 0 ? `?${q.join('&')}` : '';
    return fetchApi(`/api/v1/attendance/monthly-summary${qs}`);
  },
  getAdminTodayAttendance: () => fetchApi('/api/v1/attendance/admin/today'),
  getTodayAttendance: () => fetchApi('/api/v1/attendance/today'),
  reverseGeocode: (lat, lon) => fetchApi(`/api/v1/attendance/reverse-geocode?lat=${encodeURIComponent(lat)}&lon=${encodeURIComponent(lon)}`),
  punchAttendance: (data) => fetchApi('/api/v1/attendance/punch', { method: 'POST', body: JSON.stringify(data), timeoutMs: 45000 }),
  resetTodayAttendance: () => fetchApi('/api/v1/attendance/reset-today', { method: 'POST' }),
  getRegularizations: () => fetchApi('/api/v1/regularization/me'),
  submitRegularization: (data) => fetchApi('/api/v1/regularization/', { method: 'POST', body: JSON.stringify(data) }),
  deleteRegularization: (id) => fetchApi(`/api/v1/regularization/${encodeURIComponent(id)}`, { method: 'DELETE' }),

  // Leave
  getLeaveApplications: () => fetchApi('/api/v1/leave/applications'),
  applyLeave: (data) => {
    let empCode = localStorage.getItem('emp_code') || '';
    try {
      const user = JSON.parse(localStorage.getItem('user') || '{}');
      if (!empCode) empCode = user.employeeId || user.emp_code || user.id || '';
    } catch { }

    const payload = {
      emp_code: data.emp_code || empCode || 'EMP001',
      category: data.category || data.type || 'Casual Leave',
      type: data.type || data.category || 'Casual Leave',
      start_date: data.start_date || data.from || data.fromDate,
      end_date: data.end_date || data.to || data.toDate,
      from: data.from || data.fromDate || data.start_date,
      to: data.to || data.toDate || data.end_date,
      total_days: Number(data.total_days ?? data.days ?? 1),
      days: String(data.days ?? data.total_days ?? 1),
      reason: data.reason || '',
      has_half_days: Boolean(data.has_half_days || data.halfDay === 'Yes'),
      half_day_details: data.half_day_details || null,
    };
    return fetchApi('/api/v1/leave/apply', { method: 'POST', body: JSON.stringify(payload) });
  },
  getLeaveBalance: () => fetchApi('/api/v1/leave/balance'),
  getCompOffs: () => fetchApi('/api/v1/leave/comp-off'),
  getHolidays: () => fetchApi('/api/v1/leave/holidays'),

  // Payslips
  getPayslips: () => fetchApi('/api/v1/payslips'),

  // Announcements
  getAnnouncements: () => fetchApi('/api/v1/announcements'),

  // Work Location & Permissions
  getMyWorkLocationPermissions: () => fetchApi('/api/v1/work-locations/my-permissions'),
  getActiveClientSites: () => fetchApi('/api/v1/work-locations/client-sites'),

  // Notifications / Alerts
  getNotifications: () => fetchApi('/api/v1/notifications/me').catch(() => []),
  getUnreadCount: () => fetchApi('/api/v1/notifications/unread-count').catch(() => ({ unread_count: 0 })),
  markNotificationRead: (id) => fetchApi(`/api/v1/notifications/${id}/read`, { method: 'PATCH' }).catch(() => {}),
  markAllNotificationsRead: () => fetchApi('/api/v1/notifications/read-all', { method: 'PATCH' }).catch(() => {}),
};

export default api;
