/**
 * File: Frontend/hrms-frontend/src/pages/EmployeePortal/components/AttendancePunch.jsx
 * Purpose: Employee punch-in/punch-out component with live GPS geofence check, selfie camera capture, and verification steps.
 * Connected files: AttendancePunch.css, AttendanceSuccessAnimation.jsx, api.js.
 */
// UI Components:
//   • <REQUIRED_MINUTES />
//   • <RECOVERY_WINDOW_MS />
//   • <AttendancePunch />
// Key Functions & Handlers:
//   • handleKeyDown()
//   • getUserData()
//   • applyTodayRecord()
//   • tick()
//   • handleLightPoll()
//   • handleFullSync()
//   • handleVisibilityChange()
//   • toggleCameraFacing()
//   • ... and 15 more handlers
// ==============================================================================

import React from 'react';
import ReactDOM from 'react-dom';
import {
  Check,
  CheckCircle2,
  Clock3,
  LogIn,
  LogOut,
  Loader2,
  Camera,
  MapPin,
  RotateCcw,
  ShieldCheck,
  X,
  AlertTriangle,
  Building2,
  Home,
  Briefcase,
  ChevronDown,
  RefreshCw,
  Sparkles,
  ZoomIn,
} from 'lucide-react';

import api from '../api';
import './AttendancePunch.css';
import AttendanceSuccessAnimation from './AttendanceSuccessAnimation';
import { resolveAvatarUrl } from '../../../utils/avatarUtils';


function getStorageKey() {
  try {
    const user =
      JSON.parse(localStorage.getItem('user') || 'null') ||
      JSON.parse(localStorage.getItem('userData') || 'null') ||
      JSON.parse(localStorage.getItem('manager_user') || 'null') ||
      {};
    const empId = user.employeeId || user.employee_id || user.emp_code || user.id || localStorage.getItem('emp_code') || 'default';
    return `hrms-punch-state-v12-${empId}`;
  } catch {
    return 'hrms-punch-state-v12-default';
  }
}

function clearAllPunchStorage() {
  try {
    Object.keys(localStorage).forEach((k) => {
      if (k.startsWith('hrms-punch-state') || k.startsWith('punch_selfie_')) {
        localStorage.removeItem(k);
      }
    });
  } catch (e) { }
}

function purgeStaleSelfieStorage() {
  try {
    const today = todayKey();
    Object.keys(localStorage).forEach((k) => {
      // 1. Remove all old or bloated punch_selfie keys from localStorage
      if (k.startsWith('punch_selfie_')) {
        localStorage.removeItem(k);
      }
      // 2. Remove stale hrms-punch-state keys from previous dates
      if (k.startsWith('hrms-punch-state')) {
        try {
          const val = JSON.parse(localStorage.getItem(k) || '{}');
          if (val && val.date && val.date !== today) {
            localStorage.removeItem(k);
          }
        } catch {
          localStorage.removeItem(k);
        }
      }
    });
  } catch (e) { }
}
// Run once immediately on module load so clogged employee devices are freed automatically
purgeStaleSelfieStorage();

const REQUIRED_MINUTES = 9 * 60;
const RECOVERY_WINDOW_MS = 10 * 60 * 1000;

function todayKey() {
  const d = new Date();
  const year = d.getFullYear();
  const month = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
}

function getCachedPunchSelfie(type = 'in', dateStr = null) {
  try {
    const d = dateStr || todayKey();
    // 1. First check sessionStorage (fast & zero persistent quota usage)
    try {
      const sess = sessionStorage.getItem(`temp_selfie_${type}_${d}`) ||
                   sessionStorage.getItem(`punch_selfie_${type}_${d}`);
      if (sess) return sess;
    } catch { }

    // 2. Fallback to localStorage only if available
    let emp = '';
    try {
      const u = JSON.parse(localStorage.getItem('user') || 'null') ||
                JSON.parse(localStorage.getItem('userData') || 'null') ||
                JSON.parse(localStorage.getItem('manager_user') || 'null') || {};
      emp = u.emp_code || u.employeeId || u.id || localStorage.getItem('emp_code') || '';
    } catch { }

    return (emp && localStorage.getItem(`punch_selfie_${type}_${emp}_${d}`)) ||
           localStorage.getItem(`punch_selfie_${type}_${d}`) ||
           null;
  } catch {
    return null;
  }
}

function saveCachedPunchSelfie(type = 'in', photoData, dateStr = null) {
  try {
    if (!photoData) return;
    const d = dateStr || todayKey();

    // Prefer sessionStorage so localStorage never exceeds quota
    try {
      sessionStorage.setItem(`temp_selfie_${type}_${d}`, photoData);
      sessionStorage.setItem(`punch_selfie_${type}_${d}`, photoData);
    } catch (e) { }

    // Never store multi-megabyte base64 strings in persistent localStorage!
    // If it's a URL (from backend/S3), storing in localStorage is lightweight and safe.
    if (!photoData.startsWith('data:')) {
      try {
        localStorage.setItem(`punch_selfie_${type}_${d}`, photoData);
      } catch (e) { }
    }
  } catch { }
}

function parseTimeStringToMinutes(timeStr) {
  if (!timeStr || timeStr === '—' || timeStr === '-') return null;
  const match = String(timeStr).trim().toUpperCase().match(/^(\d{1,2}):(\d{2})\s*(AM|PM)?$/);
  if (!match) return null;
  let h = parseInt(match[1], 10);
  const m = parseInt(match[2], 10);
  const period = match[3];
  if (period === 'PM' && h < 12) h += 12;
  if (period === 'AM' && h === 12) h = 0;
  return h * 60 + m;
}

function getInitialState() {
  const currentToday = todayKey();
  try {
    const saved = JSON.parse(localStorage.getItem(getStorageKey()) || 'null');
    if (saved && saved.date === currentToday) {
      return saved;
    }
    if (saved && saved.date !== currentToday) {
      clearAllPunchStorage();
    }
  } catch { }

  return {
    date: currentToday,
    checkIn: '',
    checkOut: '',
    checkInIso: '',
    checkOutIso: '',
    firstPunchOutTime: '',
    firstPunchOutTimeDisplay: '',
    originalCheckOut: '',
    originalCheckOutIso: '',
    recoveryCheckIn: '',
    recoveryCheckInIso: '',
    correctionStatus: 'NONE',
    correctionEligibleAt: '',
    correctionAvailable: false,
    correctionRemainingSeconds: 0,
    checkInLocation: null,
    checkOutLocation: null,
    recoveryLocation: null,
    checkInSelfie: '',
    checkOutSelfie: '',
    recoverySelfie: '',
    status: 'not-started',
  };
}

function formatCountdown(totalSeconds) {
  const s = Math.max(0, Math.floor(totalSeconds || 0));
  const mins = Math.floor(s / 60);
  const secs = s % 60;
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

function formatTime(date) {
  const d = date instanceof Date ? date : new Date(date || Date.now());
  return new Intl.DateTimeFormat('en-IN', {
    hour: '2-digit',
    minute: '2-digit',
    hour12: true,
  }).format(d);
}

function formatReferenceDate(date) {
  const d = date instanceof Date ? date : new Date(date || Date.now());
  return new Intl.DateTimeFormat('en-IN', {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  }).format(d);
}

function getWorkedMinutes(startIso, endIso) {
  if (!startIso || !endIso) return 0;
  return Math.max(0, Math.round((new Date(endIso).getTime() - new Date(startIso).getTime()) / 60000));
}

function formatDuration(minutes) {
  const safe = Math.max(0, minutes || 0);
  return `${Math.floor(safe / 60)}h ${safe % 60}m`;
}

function getPositionOnce(options) {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) {
      reject({ code: 0, message: 'Location services not supported' });
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (position) => resolve({
        latitude: Number(position.coords.latitude.toFixed(6)),
        longitude: Number(position.coords.longitude.toFixed(6)),
        accuracy: Math.round(position.coords.accuracy || 0),
        capturedAt: new Date().toISOString(),
        capturedAtMs: Date.now(),
      }),
      (err) => reject({ code: err?.code ?? 0, message: err?.message || 'Unable to access location' }),
      options
    );
  });
}

async function getGeolocationPermissionState() {
  try {
    if (!navigator?.permissions?.query) return 'unknown';
    const status = await navigator.permissions.query({ name: 'geolocation' });
    return status?.state || 'unknown';
  } catch {
    return 'unknown';
  }
}

const LOCATION_BLOCKED_MSG =
  'GPS / Location permission is blocked. Turn on Location and allow access in your browser/site settings (Mobile: Settings > Location Services / Safari Websites > Allow; Laptop: browser address bar lock/location icon > Allow).';

const LOCATION_GPS_OFF_MSG =
  'GPS is turned off or unavailable on your device. Please turn on GPS / Location Services (Mobile: Quick Settings > Location ON; Windows laptop: Settings > Privacy & security > Location ON; Mac: System Settings > Privacy & Security > Location Services ON) and try again.';

const LOCATION_TIMEOUT_MSG =
  'Unable to detect GPS location in time. Please make sure GPS / Location Services is turned ON on your mobile device or laptop and try again.';

const LOCATION_UNSUPPORTED_MSG =
  'Location services are not supported by this browser or device. Please use a GPS-enabled browser or device.';

function getGpsErrorMessage(code, fallbackMessage = '') {
  if (code === 1) return LOCATION_BLOCKED_MSG;
  if (code === 3) return LOCATION_TIMEOUT_MSG;
  if (code === 0) return LOCATION_UNSUPPORTED_MSG;
  if (code === 2) return LOCATION_GPS_OFF_MSG;
  return fallbackMessage || LOCATION_GPS_OFF_MSG;
}

async function getLocationWithStatus() {
  if (!navigator?.geolocation) {
    return { location: null, errorCode: 0, errorMessage: LOCATION_UNSUPPORTED_MSG };
  }
  try {
    // Invoke getCurrentPosition synchronously before any await so iOS Safari preserves tap gesture
    const loc = await getPositionOnce({ enableHighAccuracy: true, timeout: 8000, maximumAge: 0 });
    return { location: loc, errorCode: null, errorMessage: '' };
  } catch (firstErr) {
    const permState = await getGeolocationPermissionState();
    // Only bail immediately on PERMISSION_DENIED if Permissions API confirms explicit denial;
    // otherwise retry once with coarse network/Wi-Fi accuracy (handles iOS Precise Location off).
    if (firstErr?.code === 1 && permState === 'denied') {
      return {
        location: null,
        errorCode: 1,
        errorMessage: LOCATION_BLOCKED_MSG,
      };
    }
    try {
      const fallbackLoc = await getPositionOnce({ enableHighAccuracy: false, timeout: 6000, maximumAge: 60000 });
      return { location: fallbackLoc, errorCode: null, errorMessage: '' };
    } catch (secondErr) {
      const resolvedCode = secondErr?.code ?? firstErr?.code ?? 2;
      console.warn('Geolocation warning (permission or timeout):', secondErr?.message || secondErr);
      return {
        location: null,
        errorCode: resolvedCode,
        errorMessage: getGpsErrorMessage(resolvedCode, secondErr?.message || firstErr?.message),
      };
    }
  }
}

function isTodayRecord(recDate) {
  if (!recDate) return false;
  const now = new Date();
  const d1 = String(recDate).trim().toLowerCase();

  const day2 = String(now.getDate()).padStart(2, '0');
  const day1 = String(now.getDate());
  const monthNames = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'];
  const monthStr = monthNames[now.getMonth()];
  const yearStr = String(now.getFullYear());
  const localToday = todayKey();

  const t1 = `${day2} ${monthStr} ${yearStr}`.toLowerCase();
  const t2 = `${day1} ${monthStr} ${yearStr}`.toLowerCase();

  if (d1 === t1 || d1 === t2 || d1 === localToday) return true;

  try {
    const parsed = new Date(recDate);
    if (!isNaN(parsed.getTime())) {
      const y = parsed.getFullYear();
      const m = String(parsed.getMonth() + 1).padStart(2, '0');
      const d = String(parsed.getDate()).padStart(2, '0');
      return `${y}-${m}-${d}` === localToday;
    }
  } catch (e) { }

  return false;
}

export default function AttendancePunch({
  compact = false,
  autoOpen = null,
  onPunchSuccess,
  onClose,
  currentUser = null,
}) {
  const [state, setState] = React.useState(getInitialState);
  const [processing, setProcessing] = React.useState(null);
  const [feedback, setFeedback] = React.useState('');
  const [error, setError] = React.useState('');
  const [correctionCountdown, setCorrectionCountdown] = React.useState(0);
  const [correctionEligibleAtMs, setCorrectionEligibleAtMs] = React.useState(null);

  // Camera & Mobile Flow States
  const [cameraMode, setCameraMode] = React.useState(null); // 'checkIn' | 'checkOut' | 'recovery' | null
  const [cameraPhase, setCameraPhase] = React.useState('permission'); // 'permission' | 'preview' | 'captured' | 'error'
  const [flowStep, setFlowStep] = React.useState('camera'); // 'camera' | 'verifying' | 'success'
  const [verifyChecks, setVerifyChecks] = React.useState({
    photo: 'pending', // 'pending' | 'checking' | 'verified' | 'error'
    location: 'pending',
    time: 'pending',
  });
  const [successDetails, setSuccessDetails] = React.useState(null);
  const [facingMode, setFacingMode] = React.useState('user');

  // Synchronize body class punch-flow-active when camera/flow is active
  React.useEffect(() => {
    if (cameraMode) {
      document.body.classList.add('punch-flow-active');
    } else {
      document.body.classList.remove('punch-flow-active');
    }
    return () => {
      document.body.classList.remove('punch-flow-active');
    };
  }, [cameraMode]);

  const [capturedPhoto, setCapturedPhoto] = React.useState('');
  const [capturedLocation, setCapturedLocation] = React.useState(null);
  const [capturedGeoError, setCapturedGeoError] = React.useState(null);
  const [cameraError, setCameraError] = React.useState('');
  const [locationError, setLocationError] = React.useState('');
  const [modalNow, setModalNow] = React.useState(() => new Date());
  const [cardLightboxPhoto, setCardLightboxPhoto] = React.useState(null);
  const locationPromiseRef = React.useRef(null);

  React.useEffect(() => {
    if (!cardLightboxPhoto) return;
    const handleKeyDown = (e) => {
      if (e.key === 'Escape') setCardLightboxPhoto(null);
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [cardLightboxPhoto]);

  // Work Mode state
  const [selectedWorkMode, setSelectedWorkMode] = React.useState('OFFICE');
  const [selectedClientSiteId, setSelectedClientSiteId] = React.useState('');
  const [selectedClientSiteName, setSelectedClientSiteName] = React.useState('');
  const [allowedWorkModes, setAllowedWorkModes] = React.useState(['OFFICE', 'WFH', 'CLIENT_SITE']);
  const [allowedClientSites, setAllowedClientSites] = React.useState([]);
  const [permissionsLoaded, setPermissionsLoaded] = React.useState(false);
  const [activeWorkMode, setActiveWorkMode] = React.useState(null);
  const [activeClientSiteName, setActiveClientSiteName] = React.useState(null);

  // Live GPS tracking
  const [liveGps, setLiveGps] = React.useState({
    status: 'idle',
    label: 'Getting your location...',
    detail: 'Detecting GPS coordinates',
  });

  const detectLiveLocation = React.useCallback(async () => {
    if (!navigator.geolocation) {
      setLiveGps({
        status: 'error',
        label: 'Turn on GPS / Location',
        detail: LOCATION_UNSUPPORTED_MSG,
      });
      return;
    }
    setLiveGps({
      status: 'detecting',
      label: 'Getting your location...',
      detail: 'Detecting GPS coordinates',
    });

    const { location, errorCode, errorMessage } = await getLocationWithStatus();
    if (!location) {
      const msg = errorMessage || getGpsErrorMessage(errorCode);
      setLiveGps({
        status: 'error',
        label: errorCode === 1 ? 'Location permission off' : 'Turn on GPS / Location',
        detail: msg,
      });
      return;
    }

    const { latitude: lat, longitude: lon, accuracy, capturedAtMs } = location;
    let resolvedLabel = '';
    try {
      const geoRes = await api.reverseGeocode(lat, lon);
      const backendLoc = String(geoRes?.location || '').trim();
      if (backendLoc && !backendLoc.startsWith('GPS (')) {
        resolvedLabel = backendLoc;
      }
    } catch { /* fallback to browser Nominatim */ }

    if (!resolvedLabel) {
      try {
        const res = await fetch(`https://nominatim.openstreetmap.org/reverse?format=json&lat=${lat}&lon=${lon}`);
        if (res.ok) {
          const data = await res.json();
          const road = data.address?.road || '';
          const suburb = data.address?.suburb || data.address?.neighbourhood || data.address?.city_district || '';
          const city = data.address?.city || data.address?.town || data.address?.state_district || '';
          resolvedLabel = [road, suburb, city].filter(Boolean).join(', ') || data.display_name?.split(',').slice(0, 2).join(', ') || '';
        }
      } catch { /* fallback to raw GPS coordinates */ }
    }

    const coordText = `${lat.toFixed(4)}° N, ${lon.toFixed(4)}° E`;
    const approxSuffix = accuracy > 500 ? ` (±${(accuracy / 1000).toFixed(1)} km approx.)` : '';
    setLiveGps({
      status: 'detected',
      label: resolvedLabel || coordText,
      detail: `${resolvedLabel || coordText}${approxSuffix}`,
      lat,
      lon,
      accuracy,
      capturedAtMs,
    });
  }, []);

  React.useEffect(() => {
    let active = true;
    // Avoid un-gestured geolocation prompts on mount (iOS Safari/WebViews can auto-deny them);
    // pre-warm location on mount only if permission is already granted.
    getGeolocationPermissionState().then((permState) => {
      if (!active) return;
      if (permState === 'granted') {
        detectLiveLocation();
      } else if (permState === 'denied') {
        setLiveGps({
          status: 'error',
          label: 'Unable to access location',
          detail: 'Location permission denied',
        });
      } else {
        setLiveGps({
          status: 'idle',
          label: 'Location ready on punch',
          detail: 'GPS captured when punching',
        });
      }
    });
    return () => { active = false; };
  }, [detectLiveLocation]);

  const videoRef = React.useRef(null);
  const streamRef = React.useRef(null);
  const canvasRef = React.useRef(null);

  // Authenticated user resolution for dynamic header
  const getUserData = () => {
    try {
      const u =
        currentUser ||
        JSON.parse(localStorage.getItem('user') || 'null') ||
        JSON.parse(localStorage.getItem('userData') || 'null') ||
        JSON.parse(localStorage.getItem('manager_user') || 'null') ||
        {};
      const name =
        u.name ||
        u.fullName ||
        u.employee_name ||
        (u.first_name ? `${u.first_name} ${u.last_name || ''}`.trim() : '') ||
        localStorage.getItem('user_name') ||
        localStorage.getItem('name') ||
        'Employee';
      const rawPhoto =
        u.profile_image ||
        u.profileImage ||
        u.avatar ||
        u.avatar_url ||
        u.photo ||
        u.profile_picture ||
        localStorage.getItem('profile_image') ||
        localStorage.getItem('photo') ||
        null;
      const initials = (name || 'EM')
        .split(' ')
        .filter(Boolean)
        .map((p) => p[0])
        .join('')
        .slice(0, 2)
        .toUpperCase();
      return { name, photo: null, initials };
    } catch {
      return { name: 'Employee', photo: null, initials: 'EM' };
    }
  };

  const currentUserData = getUserData();
  const [mobImgFailed, setMobImgFailed] = React.useState(false);
  React.useEffect(() => {
    setMobImgFailed(false);
  }, [currentUserData.photo]);

  const syncAttendanceWithBackend = React.useCallback((fetchHistory = false) => {
    // Optimization: Skip routine polling if tab is hidden
    if (typeof document !== 'undefined' && document.hidden && !fetchHistory) {
      return Promise.resolve();
    }

    const currentToday = todayKey();

    const applyTodayRecord = (todayRec) => {
      const hasIn = Boolean(todayRec.checkIn && todayRec.checkIn !== '—' && todayRec.checkIn !== '-');
      const hasOut = Boolean(todayRec.checkOut && todayRec.checkOut !== '—' && todayRec.checkOut !== '-');

      if (hasIn && todayRec.work_mode) {
        setActiveWorkMode(todayRec.work_mode);
        setActiveClientSiteName(todayRec.client_site_name || null);
      }

      const corrStatus = todayRec.correction_status || (hasOut ? 'CORRECTION_PENDING' : 'NONE');
      const firstOutTime = todayRec.first_punch_out_time || todayRec.punch_out_time || '';
      const firstOutTimeDisplay = todayRec.first_punch_out_time_display || (firstOutTime ? formatTime(firstOutTime) : (todayRec.checkOut || ''));
      const eligibleAt = todayRec.correction_eligible_at || (firstOutTime ? new Date(new Date(firstOutTime).getTime() + 15 * 60 * 1000).toISOString() : '');
      const eligibleMs = eligibleAt ? new Date(eligibleAt).getTime() : null;
      const remSec = typeof todayRec.correction_remaining_seconds === 'number'
        ? todayRec.correction_remaining_seconds
        : (eligibleMs ? Math.max(0, Math.ceil((eligibleMs - Date.now()) / 1000)) : 0);
      const isAvail = Boolean(todayRec.correction_available || (corrStatus === 'CORRECTION_PENDING' && remSec === 0));

      setCorrectionEligibleAtMs(eligibleMs);
      setCorrectionCountdown(remSec);

      let inSelfie = todayRec.punch_in_image || '';
      let outSelfie = todayRec.punch_out_image || '';

      const cachedIn = getCachedPunchSelfie('in', currentToday);
      if (cachedIn && (!inSelfie || !inSelfie.startsWith('data:'))) {
        inSelfie = cachedIn;
      }
      const cachedOut = getCachedPunchSelfie('out', currentToday);
      if (cachedOut && (!outSelfie || !outSelfie.startsWith('data:'))) {
        outSelfie = cachedOut;
      }

      setState({
        date: currentToday,
        checkIn: hasIn ? todayRec.checkIn : '',
        checkOut: hasOut ? todayRec.checkOut : '',
        checkInIso: hasIn ? (todayRec.punch_in_time || new Date().toISOString()) : '',
        checkOutIso: hasOut ? (todayRec.punch_out_time || new Date().toISOString()) : '',
        firstPunchOutTime: firstOutTime,
        firstPunchOutTimeDisplay: firstOutTimeDisplay,
        correctionStatus: corrStatus,
        correctionEligibleAt: eligibleAt,
        correctionAvailable: isAvail,
        correctionRemainingSeconds: remSec,
        status: hasOut ? (todayRec.status ? todayRec.status.toLowerCase() : 'completed') : hasIn ? 'punched-in' : 'not-started',
        attendanceStatus: todayRec.status || '',
        originalCheckOut: firstOutTimeDisplay || '',
        originalCheckOutIso: firstOutTime || '',
        recoveryCheckIn: '',
        recoveryCheckInIso: '',
        checkInLocation: todayRec.punch_in_location || null,
        checkOutLocation: todayRec.punch_out_location || null,
        recoveryLocation: null,
        checkInSelfie: inSelfie,
        checkOutSelfie: outSelfie,
        recoverySelfie: '',
      });
    };

    const requests = [
      api.getTodayAttendance ? api.getTodayAttendance() : Promise.resolve(null),
    ];
    if (fetchHistory && api.getAttendanceRecords) {
      requests.push(api.getAttendanceRecords());
    }

    return Promise.allSettled(requests)
      .then(([todayRes, recordsRes]) => {
        const direct = todayRes && todayRes.status === 'fulfilled' ? todayRes.value : null;
        const records = recordsRes && recordsRes.status === 'fulfilled' && Array.isArray(recordsRes.value) ? recordsRes.value : [];
        let todayRec = Array.isArray(records) && records.length > 0 ? records.find((r) => isTodayRecord(r.date)) : null;

        if (direct && (direct.punched || direct.checkIn || direct.checkOut)) {
          todayRec = { ...(todayRec || {}), ...direct };
        } else if (!todayRec && direct) {
          todayRec = direct;
        }

        if (todayRec && (todayRec.checkIn || todayRec.checkOut || todayRec.punched)) {
          applyTodayRecord(todayRec);
        } else {
          clearAllPunchStorage();
          setActiveWorkMode(null);
          setActiveClientSiteName(null);
          setCorrectionCountdown(0);
          setCorrectionEligibleAtMs(null);
          setState({
            date: currentToday,
            checkIn: '',
            checkOut: '',
            checkInIso: '',
            checkOutIso: '',
            firstPunchOutTime: '',
            firstPunchOutTimeDisplay: '',
            correctionStatus: 'NONE',
            correctionEligibleAt: '',
            correctionAvailable: false,
            correctionRemainingSeconds: 0,
            originalCheckOut: '',
            originalCheckOutIso: '',
            recoveryCheckIn: '',
            recoveryCheckInIso: '',
            checkInLocation: null,
            checkOutLocation: null,
            recoveryLocation: null,
            checkInSelfie: '',
            checkOutSelfie: '',
            recoverySelfie: '',
            status: 'not-started',
          });
        }
      })
      .catch((err) => {
        console.warn('Attendance DB sync warning:', err.message);
      });
  }, []);

  React.useEffect(() => {
    try {
      // Create a lightweight state copy without heavy base64 strings for localStorage
      const lightweightState = { ...state };
      if (lightweightState.checkInSelfie && lightweightState.checkInSelfie.startsWith('data:')) {
        try {
          sessionStorage.setItem(`temp_selfie_in_${state.date || todayKey()}`, lightweightState.checkInSelfie);
        } catch (e) { }
        lightweightState.checkInSelfie = '';
      }
      if (lightweightState.checkOutSelfie && lightweightState.checkOutSelfie.startsWith('data:')) {
        try {
          sessionStorage.setItem(`temp_selfie_out_${state.date || todayKey()}`, lightweightState.checkOutSelfie);
        } catch (e) { }
        lightweightState.checkOutSelfie = '';
      }
      if (lightweightState.recoverySelfie && lightweightState.recoverySelfie.startsWith('data:')) {
        lightweightState.recoverySelfie = '';
      }

      localStorage.setItem(getStorageKey(), JSON.stringify(lightweightState));
    } catch (err) {
      console.warn('LocalStorage save warning (Quota exceeded), recovering:', err);
      // Clean up legacy keys and retry safely
      purgeStaleSelfieStorage();
      try {
        const minimalState = {
          date: state.date,
          checkIn: state.checkIn,
          checkOut: state.checkOut,
          status: state.status
        };
        localStorage.setItem(getStorageKey(), JSON.stringify(minimalState));
      } catch (retryErr) {
        console.warn('LocalStorage minimal write skipped');
      }
    }
  }, [state]);

  // 15-Minute Correction Buffer live countdown (1-second tick without spamming API)
  React.useEffect(() => {
    if (state.correctionStatus !== 'CORRECTION_PENDING' || !correctionEligibleAtMs) {
      return;
    }

    const tick = () => {
      const nowMs = Date.now();
      const remSec = Math.max(0, Math.ceil((correctionEligibleAtMs - nowMs) / 1000));
      setCorrectionCountdown(remSec);
      if (remSec === 0) {
        setState((prev) => ({ ...prev, correctionAvailable: true, correctionRemainingSeconds: 0 }));
        syncAttendanceWithBackend();
      }
    };

    tick();
    const interval = setInterval(tick, 1000);
    return () => clearInterval(interval);
  }, [state.correctionStatus, correctionEligibleAtMs, syncAttendanceWithBackend]);

  const [livePunchTime, setLivePunchTime] = React.useState(() => new Date());

  React.useEffect(() => {
    const timer = window.setInterval(() => setLivePunchTime(new Date()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  React.useEffect(() => {
    // Initial fetch loads both today punch card and history
    syncAttendanceWithBackend(true);

    const handleLightPoll = () => {
      if (typeof document !== 'undefined' && document.hidden) return;
      syncAttendanceWithBackend(false);
    };

    const handleFullSync = () => {
      syncAttendanceWithBackend(true);
    };

    // Smart polling: light check every 30s instead of hammering database
    const interval = setInterval(handleLightPoll, 30000);

    const handleVisibilityChange = () => {
      if (typeof document !== 'undefined' && !document.hidden) {
        handleFullSync();
      }
    };

    document.addEventListener('visibilitychange', handleVisibilityChange);
    window.addEventListener('focus', handleFullSync);
    window.addEventListener('attendance-updated', handleFullSync);
    window.addEventListener('punch-updated', handleFullSync);
    window.addEventListener('regularization-updated', handleFullSync);
    window.addEventListener('storage', handleFullSync);
    return () => {
      clearInterval(interval);
      document.removeEventListener('visibilitychange', handleVisibilityChange);
      window.removeEventListener('focus', handleFullSync);
      window.removeEventListener('attendance-updated', handleFullSync);
      window.removeEventListener('punch-updated', handleFullSync);
      window.removeEventListener('regularization-updated', handleFullSync);
      window.removeEventListener('storage', handleFullSync);
    };
  }, [syncAttendanceWithBackend]);

  React.useEffect(() => {
    api.getMyWorkLocationPermissions()
      .then((data) => {
        const modes = data?.allowed_modes || data?.allowed_work_modes;
        if (Array.isArray(modes) && modes.length > 0) {
          setAllowedWorkModes(modes);
          setSelectedWorkMode((current) => current || modes[0]);
        }
        if (data && Array.isArray(data.assigned_client_sites)) {
          setAllowedClientSites(data.assigned_client_sites);
          if (data.assigned_client_sites.length > 0) {
            setSelectedClientSiteId(String(data.assigned_client_sites[0].id));
            setSelectedClientSiteName(data.assigned_client_sites[0].name);
          }
        }
        setPermissionsLoaded(true);
      })
      .catch(() => setPermissionsLoaded(true));
  }, []);

  React.useEffect(() => () => stopCamera(), []);

  React.useEffect(() => {
    if (cameraPhase === 'preview' && !capturedPhoto && videoRef.current && streamRef.current) {
      if (videoRef.current.srcObject !== streamRef.current) {
        videoRef.current.srcObject = streamRef.current;
      }
      videoRef.current.play().catch(() => { });
    }
  }, [cameraPhase, capturedPhoto]);

  React.useEffect(() => {
    if (!cameraMode) return undefined;
    setModalNow(new Date());
    const timer = window.setInterval(() => setModalNow(new Date()), 1000);
    return () => window.clearInterval(timer);
  }, [cameraMode]);

  const checkedIn = Boolean(state.checkIn && state.checkIn !== '—' && state.checkIn !== '-');
  const checkedOut = Boolean(state.checkOut && state.checkOut !== '—' && state.checkOut !== '-');

  let workedMinutes = 0;
  let workedSeconds = 0;
  if (state.checkIn && state.checkOut && state.checkIn !== '—' && state.checkOut !== '—') {
    const inMin = parseTimeStringToMinutes(state.checkIn);
    const outMin = parseTimeStringToMinutes(state.checkOut);
    if (inMin !== null && outMin !== null) {
      workedMinutes = outMin >= inMin ? outMin - inMin : (outMin + 24 * 60) - inMin;
    } else if (state.checkInIso && state.checkOutIso) {
      workedMinutes = getWorkedMinutes(state.checkInIso, state.checkOutIso);
    }
  } else if (checkedIn && !checkedOut) {
    if (state.checkInIso) {
      const diffMs = Math.max(0, livePunchTime.getTime() - new Date(state.checkInIso).getTime());
      workedSeconds = Math.floor(diffMs / 1000);
      workedMinutes = Math.floor(workedSeconds / 60);
    } else {
      const inMin = parseTimeStringToMinutes(state.checkIn);
      const nowMin = livePunchTime.getHours() * 60 + livePunchTime.getMinutes();
      if (inMin !== null) {
        workedMinutes = Math.max(0, nowMin - inMin);
        workedSeconds = workedMinutes * 60 + livePunchTime.getSeconds();
      }
    }
  } else if (state.checkInIso && state.originalCheckOutIso) {
    workedMinutes = getWorkedMinutes(state.checkInIso, state.originalCheckOutIso);
  }

  const wasEarly = Boolean(checkedOut && workedMinutes < REQUIRED_MINUTES && state.correctionStatus === 'Early Checkout');
  const originalEarlyOut = Boolean(wasEarly && state.originalCheckOutIso);
  const recoveryCompleted = Boolean(state.correctionStatus === 'Corrected' || state.correctionStatus === 'CORRECTED');
  const statusLabel = recoveryCompleted
    ? 'Corrected'
    : checkedOut
      ? (state.attendanceStatus || (workedMinutes >= 540 ? 'Present' : (workedMinutes >= 300 ? 'Half Day' : 'Absent')))
      : checkedIn
        ? 'In Progress'
        : 'Not Present';

  function stopCamera() {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
    }
    if (videoRef.current) videoRef.current.srcObject = null;
  }

  async function startCameraStream(facing = facingMode) {
    stopCamera();
    setCameraError('');
    setCameraPhase('permission');

    try {
      if (!navigator.mediaDevices?.getUserMedia) {
        throw new Error('Camera access is not supported by this browser.');
      }
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: facing, width: { ideal: 1920 }, height: { ideal: 1080 } },
        audio: false,
      });
      streamRef.current = stream;
      setCameraPhase('preview');
      setTimeout(() => {
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
          videoRef.current.play().catch(() => { });
        }
      }, 0);
    } catch (cameraErr) {
      setCameraError(cameraErr?.name === 'NotAllowedError'
        ? 'Camera permission was denied. Please allow camera access and try again.'
        : cameraErr?.message || 'Unable to access the camera.');
      setCameraPhase('error');
    }
  }

  const toggleCameraFacing = async () => {
    const nextMode = facingMode === 'user' ? 'environment' : 'user';
    setFacingMode(nextMode);
    await startCameraStream(nextMode);
  };

  async function openCamera(mode) {
    if (processing) return;
    setError('');
    setFeedback('');
    setCameraError('');
    setLocationError('');
    setCapturedPhoto('');
    setCapturedLocation(null);
    setCapturedGeoError(null);
    setSuccessDetails(null);
    setFlowStep('camera');
    setVerifyChecks({ photo: 'pending', location: 'pending', time: 'pending' });
    setCameraMode(mode);

    const locPromise = getLocationWithStatus();
    locationPromiseRef.current = locPromise;
    locPromise
      .then((res) => {
        setCapturedLocation(res.location || null);
        setCapturedGeoError(res.location ? null : { code: res.errorCode, message: res.errorMessage });
      })
      .catch((err) => {
        setCapturedLocation(null);
        setCapturedGeoError({ code: 0, message: err?.message || 'Unable to capture location.' });
      });

    await startCameraStream(facingMode);
  }

  // Auto-open camera if autoOpen is provided (e.g. from Manager Portal direct punch button)
  React.useEffect(() => {
    if (autoOpen && !cameraMode) {
      openCamera(autoOpen);
    }
  }, [autoOpen]);

  function closeCamera() {
    stopCamera();
    setCameraMode(null);
    setCameraPhase('permission');
    setFlowStep('camera');
    setCapturedPhoto('');
    setCapturedLocation(null);
    setCapturedGeoError(null);
    locationPromiseRef.current = null;
    setCameraError('');
    setLocationError('');
    setError('');
    setSuccessDetails(null);
    onClose?.();
  }

  // Exact Mobile Flow: Triggered by Shutter Click
  async function handleMobileCapture() {
    const video = videoRef.current;
    const canvas = canvasRef.current;
    if (!video || !canvas || video.readyState < 2) {
      setCameraError('Camera preview is not ready yet. Please try again.');
      return;
    }
    // HD Sweet Spot: Max 800px dimension and 0.80 quality for crystal-clear clarity with lightweight ~190KB upload
    const rawWidth = video.videoWidth || 800;
    const rawHeight = video.videoHeight || 600;
    const maxDim = 800;
    let targetWidth = rawWidth;
    let targetHeight = rawHeight;
    if (rawWidth > maxDim || rawHeight > maxDim) {
      if (rawWidth > rawHeight) {
        targetWidth = maxDim;
        targetHeight = Math.round((rawHeight / rawWidth) * maxDim);
      } else {
        targetHeight = maxDim;
        targetWidth = Math.round((rawWidth / rawHeight) * maxDim);
      }
    }
    canvas.width = targetWidth;
    canvas.height = targetHeight;
    const context = canvas.getContext('2d');
    context.drawImage(video, 0, 0, targetWidth, targetHeight);
    const photoData = canvas.toDataURL('image/jpeg', 0.80);
    setCapturedPhoto(photoData);
    stopCamera();
    await proceedWithVerification(photoData);
  }

  // Fallback Camera Capture via Native Device Camera Intent (works when WebView getUserMedia is blocked)
  async function handleFallbackCapture(e) {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const reader = new FileReader();
      reader.onload = (event) => {
        const img = new Image();
        img.onload = async () => {
          const canvas = canvasRef.current || document.createElement('canvas');
          const maxDim = 800;
          let targetWidth = img.naturalWidth || img.width;
          let targetHeight = img.naturalHeight || img.height;
          if (targetWidth > maxDim || targetHeight > maxDim) {
            if (targetWidth > targetHeight) {
              targetWidth = maxDim;
              targetHeight = Math.round((targetHeight / targetWidth) * maxDim);
            } else {
              targetHeight = maxDim;
              targetWidth = Math.round((targetWidth / targetHeight) * maxDim);
            }
          }
          canvas.width = targetWidth;
          canvas.height = targetHeight;
          const ctx = canvas.getContext('2d');
          ctx.drawImage(img, 0, 0, targetWidth, targetHeight);
          const photoData = canvas.toDataURL('image/jpeg', 0.80);
          setCapturedPhoto(photoData);
          stopCamera();
          await proceedWithVerification(photoData);
        };
        img.src = event.target.result;
      };
      reader.readAsDataURL(file);
    } catch (err) {
      setCameraError('Unable to process photo. Please try again.');
    }
  }

  async function proceedWithVerification(photoData) {
    // ── STEP 2: Transition to Verification Screen ──
    setFlowStep('verifying');
    setVerifyChecks({ photo: 'checking', location: 'pending', time: 'pending' });

    // Step 2.1: Photo Verification
    await new Promise((r) => setTimeout(r, 400));
    if (!photoData || photoData.length < 50) {
      setCameraError('Photo capture was invalid. Please try again.');
      setVerifyChecks({ photo: 'error', location: 'pending', time: 'pending' });
      return;
    }
    setVerifyChecks({ photo: 'verified', location: 'checking', time: 'pending' });

    // Step 2.2: Fresh GPS Capture (with 2-minute liveGps fallback only if fresh read failed without permission denial)
    await new Promise((r) => setTimeout(r, 350));
    let loc = capturedLocation;
    let geoErr = capturedGeoError;

    if (!loc) {
      const res = locationPromiseRef.current
        ? await locationPromiseRef.current
        : await getLocationWithStatus();
      loc = res?.location || null;
      geoErr = loc ? null : { code: res?.errorCode, message: res?.errorMessage };

      if (!loc && geoErr?.code !== 1) {
        // Retry once cleanly if the initial camera-open attempt returned null due to transient issue
        const retryRes = await getLocationWithStatus();
        if (retryRes?.location) {
          loc = retryRes.location;
          geoErr = null;
        } else {
          geoErr = { code: retryRes?.errorCode, message: retryRes?.errorMessage };
        }
      }

      const hasFreshLiveGps = Boolean(
        liveGps.lat && liveGps.lon && liveGps.capturedAtMs && (Date.now() - liveGps.capturedAtMs) < 120000
      );
      if (!loc && hasFreshLiveGps) {
        const permState = await getGeolocationPermissionState();
        if (permState !== 'denied') {
          loc = { latitude: liveGps.lat, longitude: liveGps.lon, accuracy: liveGps.accuracy ?? null };
          geoErr = null;
        }
      }

      if (loc) {
        setCapturedLocation(loc);
        setCapturedGeoError(null);
      }
    }

    if (!loc || !loc.latitude || !loc.longitude) {
      setVerifyChecks({ photo: 'verified', location: 'error', time: 'pending' });
      setLocationError(
        geoErr?.message || getGpsErrorMessage(geoErr?.code)
      );
      return;
    }

    // Resolve Location Text
    let locDisplay = `GPS (${loc.latitude.toFixed(4)}, ${loc.longitude.toFixed(4)})`;
    if (selectedWorkMode === 'CLIENT_SITE' && selectedClientSiteName) {
      locDisplay = `${selectedClientSiteName} (${locDisplay})`;
    } else if (selectedWorkMode === 'WFH') {
      locDisplay = `Remote / Home (${locDisplay})`;
    }
    setVerifyChecks({ photo: 'verified', location: 'verified', time: 'checking' });

    // Step 2.3: Time Verification
    await new Promise((r) => setTimeout(r, 400));
    const now = new Date();
    const timestamp = formatTime(now);
    const iso = now.toISOString();
    setVerifyChecks({ photo: 'verified', location: 'verified', time: 'verified' });

    // Step 2.4: Real Backend Punch Call
    setProcessing(cameraMode);
    try {
      let currentUser = {};
      try {
        currentUser =
          JSON.parse(localStorage.getItem('user') || 'null') ||
          JSON.parse(localStorage.getItem('userData') || 'null') ||
          JSON.parse(localStorage.getItem('manager_user') || 'null') ||
          {};
      } catch (e) { }

      const empCode =
        currentUser.employeeId ||
        currentUser.employee_id ||
        currentUser.emp_code ||
        currentUser.id ||
        localStorage.getItem('emp_code') ||
        '';

      // ==============================================================================
      // COLLECT PUNCH INFORMATION (Selfie photo, location, and time)
      // ==============================================================================
      // This gathers everything needed to record your attendance:
      // 1. Whether you are checking in or checking out.
      // 2. The exact time right now.
      // 3. Where you are located (address and GPS numbers).
      // 4. The selfie photo taken by your webcam.
      // 5. Your employee ID number and email.
      // 6. Where you are working from today (Office, Home, or Client Site).
      // ==============================================================================
      const payload = {
        // Are we checking in or checking out
        type: cameraMode === 'checkIn' ? 'check_in' : cameraMode === 'checkOut' ? 'check_out' : 'recovery-in',
        // Direction ('in' or 'out')
        punchType: cameraMode === 'checkIn' ? 'in' : cameraMode === 'checkOut' ? 'out' : 'recovery-in',
        // Time right now
        timestamp: iso,
        // Clock time to show on screen (like "09:30 AM")
        displayTime: timestamp,
        // Name of the office or location address
        location: loc ? locDisplay : null,
        // GPS map location latitude
        latitude: loc?.latitude ?? null,
        // GPS map location longitude
        longitude: loc?.longitude ?? null,
        // How accurate the GPS reading is
        accuracy: loc?.accuracy ?? null,
        // The selfie photo taken by your webcam camera
        selfie: photoData,
        // Your employee ID code
        employee_id: empCode,
        employeeId: empCode,
        emp_code: empCode,
        // Registered email address
        email: currentUser.email || localStorage.getItem('loginEmail') || '',
        // Active work mode: 'OFFICE' | 'WFH' | 'CLIENT_SITE'
        work_mode: selectedWorkMode || 'OFFICE',
        // Client site ID if working offsite at a customer location
        client_site_id: selectedWorkMode === 'CLIENT_SITE' ? (selectedClientSiteId ? parseInt(selectedClientSiteId, 10) : null) : null,
        // Client site company/office name
        client_site_name: selectedWorkMode === 'CLIENT_SITE' ? (selectedClientSiteName || null) : null,
      };

      // Dispatch attendance registration request to backend server with smart auto-retry
      let res = null;
      try {
        res = await api.punchAttendance(payload);
      } catch (firstErr) {
        const isTimeoutOrNetwork = /timed out|network|fetch|abort/i.test(firstErr?.message || '');
        if (isTimeoutOrNetwork) {
          console.warn('[Attendance] Punch attempt 1 encountered network timeout. Auto-retrying once...', firstErr);
          await new Promise((r) => setTimeout(r, 1200));
          res = await api.punchAttendance(payload);
        } else {
          throw firstErr;
        }
      }
      // Resolve verified human-readable location returned by backend
      const resolvedLoc = res?.location || locDisplay;

      let finalWorkedHours = '0h 0m';
      setState((current) => {
        if (cameraMode === 'checkIn') {
          setActiveWorkMode(selectedWorkMode);
          setActiveClientSiteName(selectedWorkMode === 'CLIENT_SITE' ? selectedClientSiteName : null);
          saveCachedPunchSelfie('in', photoData, todayKey());
          return {
            ...current,
            checkIn: timestamp,
            checkInIso: iso,
            checkInLocation: resolvedLoc,
            checkInSelfie: photoData,
            status: 'punched-in',
          };
        }
        const isCorrectionPunch = Boolean(res?.is_correction || (current.checkOut && current.correctionStatus === 'CORRECTION_PENDING'));
        const nextCorrStatus = isCorrectionPunch ? 'CORRECTED' : (res?.correction_status || 'CORRECTION_PENDING');
        const firstOutIso = current.firstPunchOutTime || current.originalCheckOutIso || current.checkOutIso || iso;
        const firstOutDisplay = current.firstPunchOutTimeDisplay || current.originalCheckOut || current.checkOut || timestamp;
        const eligibleAt = isCorrectionPunch ? '' : (res?.correction_eligible_at || new Date(new Date(firstOutIso).getTime() + 15 * 60 * 1000).toISOString());
        const eligibleMs = eligibleAt ? new Date(eligibleAt).getTime() : null;
        const remSec = isCorrectionPunch ? 0 : (typeof res?.correction_remaining_seconds === 'number' ? res.correction_remaining_seconds : 15 * 60);

        setCorrectionEligibleAtMs(eligibleMs);
        setCorrectionCountdown(remSec);

        const finalStatus =
          res?.attendance_status ||
          res?.status ||
          (getWorkedMinutes(current.checkInIso, iso) >= 540 ? 'Present' : (getWorkedMinutes(current.checkInIso, iso) >= 300 ? 'Half Day' : 'Absent'));
        const totalMins = getWorkedMinutes(current.checkInIso, iso);
        finalWorkedHours = formatDuration(totalMins);

        saveCachedPunchSelfie('out', photoData, todayKey());
        return {
          ...current,
          originalCheckOut: firstOutDisplay,
          originalCheckOutIso: firstOutIso,
          firstPunchOutTime: firstOutIso,
          firstPunchOutTimeDisplay: firstOutDisplay,
          checkOut: timestamp,
          checkOutIso: iso,
          checkOutLocation: resolvedLoc,
          checkOutSelfie: photoData,
          correctionStatus: nextCorrStatus,
          correctionEligibleAt: eligibleAt,
          correctionAvailable: false,
          correctionRemainingSeconds: remSec,
          attendanceStatus: finalStatus,
          status: finalStatus.toLowerCase(),
        };
      });

      const isCorrectionPunch = Boolean(res?.is_correction || (state.checkOut && state.correctionStatus === 'CORRECTION_PENDING'));
      if (cameraMode === 'checkOut') {
        const totalMins = getWorkedMinutes(state.checkInIso, iso);
        finalWorkedHours = res?.hours || formatDuration(totalMins);
      }

      setSuccessDetails({
        mode: cameraMode,
        isCorrection: isCorrectionPunch,
        time: timestamp,
        date: formatReferenceDate(now),
        location: resolvedLoc,
        workedHours: res?.hours || finalWorkedHours,
        photo: photoData,
        workMode: selectedWorkMode || 'OFFICE',
        clientSiteName: selectedClientSiteName || null,
        employeeName: currentUser.name || currentUser.full_name || currentUser.username || 'Authorized User',
        empCode: empCode,
      });

      window.dispatchEvent(new CustomEvent('attendance-updated', { detail: payload }));
      window.dispatchEvent(new CustomEvent('punch-updated', { detail: payload }));
      try {
        localStorage.setItem('hrms_last_event', JSON.stringify({
          type: 'attendance-updated',
          payload,
          timestamp: Date.now()
        }));
      } catch (e) { }

      // ── STEP 3: Transition to 3D Success Screen ONLY AFTER BACKEND SUCCESS ──
      setFlowStep('success');
    } catch (err) {
      const message = err?.message || 'Unable to record punch. Please try again.';
      const isAlreadyPunched = /already punched in|already completed/i.test(message);
      if (isAlreadyPunched) {
        setFeedback(message);
        syncAttendanceWithBackend();
        onPunchSuccess?.();
        closeCamera();
        return;
      }
      // If 401 (expired/invalid token), clear storage and redirect to login
      const is401 = err?.status === 401 || /invalid.*token|expired.*token|not authenticated/i.test(message);
      if (is401) {
        // Clear all auth keys so next login generates a fresh token
        ['token', 'authToken', 'accessToken', 'access_token', 'manager_token',
          'user', 'userData', 'manager_user', 'emp_code', 'empCode', 'loginEmail'].forEach(k => {
          try { localStorage.removeItem(k); } catch { }
        });
        setError('Your session has expired. Please log in again.');
        setTimeout(() => { window.location.href = '/'; }, 1500);
        return;
      }
      setError(message);
      const isGpsError = /gps|location/i.test(message);
      setVerifyChecks((prev) => ({
        ...prev,
        location: isGpsError ? 'error' : prev.location,
        time: isGpsError ? 'pending' : 'error',
      }));
    } finally {
      setProcessing(null);
    }
  }

  const handleDone = () => {
    closeCamera();
    syncAttendanceWithBackend();
    onPunchSuccess?.();
    onClose?.();
  };

  const workModeLabels = {
    OFFICE: { label: 'Office', Icon: Building2 },
    WFH: { label: 'WFH', Icon: Home },
    CLIENT_SITE: { label: 'Client Site', Icon: Briefcase },
  };

  return (
    <div className={`punch-panel${compact ? ' punch-panel-compact' : ''}`}>
      {/* ═══════════════════════════════════════════════════════════════
          MOBILE ATTENDANCE CARD (Matches Reference Phone 1 & Phone 5)
          ═══════════════════════════════════════════════════════════════ */}
      <div className="mob-punch-card">
        {/* Mobile Header: Welcome, {Name} + Avatar */}
        <div className="mob-punch-header">
          <div className="mob-punch-user-info">
            <span className="mob-punch-greeting">Welcome,</span>
            <h2 className="mob-punch-user-name">{currentUserData.name}</h2>
          </div>
          <div className="mob-punch-avatar">
            <span>{currentUserData.initials}</span>
          </div>
        </div>

        {/* Section: Today's Attendance + Status Pill */}
        <div className="mob-punch-section-header">
          <span className="mob-punch-section-title">Today's Attendance</span>
          {checkedOut ? (
            <span className="mob-punch-status-badge badge-completed">
              <span className="mob-punch-status-dot green-dot" /> Completed
            </span>
          ) : checkedIn ? (
            <span className="mob-punch-status-badge badge-punched-in">
              <span className="mob-punch-status-dot pulsing-green-dot" /> Punched In
            </span>
          ) : (
            <span className="mob-punch-status-badge badge-not-punched-in">
              <span className="mob-punch-status-dot green-dot" /> Not Punched In
            </span>
          )}
        </div>

        {/* Work Mode Selector (Pills) — Before Punch In */}
        {!checkedIn && !checkedOut && (
          <div className="mob-work-mode-pills" role="tablist" aria-label="Select Work Mode">
            {(allowedWorkModes && allowedWorkModes.length > 0 ? allowedWorkModes : ['OFFICE', 'WFH', 'CLIENT_SITE']).map((mode) => {
              const upperKey = String(mode).toUpperCase();
              const cfg = workModeLabels[upperKey] || { label: mode, Icon: Building2 };
              const isSelected = String(selectedWorkMode).toUpperCase() === upperKey;
              return (
                <button
                  key={mode}
                  type="button"
                  role="tab"
                  aria-selected={isSelected}
                  className={`mob-work-mode-pill${isSelected ? ' is-selected' : ''}`}
                  onClick={() => setSelectedWorkMode(mode)}
                >
                  <cfg.Icon size={12} />
                  <span>{cfg.label}</span>
                </button>
              );
            })}
          </div>
        )}

        {/* Work Mode Active Label — Once Punched In */}
        {checkedIn && (
          <div className="mob-work-mode-active">
            <Building2 size={12} className="mob-work-mode-active-icon" />
            <span>
              Work mode: <strong>{workModeLabels[String(activeWorkMode || selectedWorkMode).toUpperCase()]?.label || activeWorkMode || 'Office'}</strong>
              {activeClientSiteName && <> &mdash; {activeClientSiteName}</>}
            </span>
          </div>
        )}

        {/* Dynamic Metric Cards */}
        {checkedOut ? (
          /* Phone 5 (Row 2): Completed Attendance */
          <div className="mob-punch-stats-wrap">
            <div className="mob-punch-stats-grid">
              <div className="mob-punch-stat-box">
                <span className="mob-stat-label">Check In</span>
                <strong className="mob-stat-val">{state.checkIn || '09:02 AM'}</strong>
              </div>
              <div className="mob-punch-stat-box">
                <span className="mob-stat-label">Check Out</span>
                <strong className="mob-stat-val">{state.checkOut || '06:15 PM'}</strong>
              </div>
            </div>
            <div className="mob-punch-stat-box mob-punch-stat-box-full">
              <span className="mob-stat-label">Total Hours</span>
              <strong className="mob-stat-val">{formatDuration(workedMinutes)}</strong>
            </div>
          </div>
        ) : checkedIn ? (
          /* Phone 5 (Row 1): Punched In */
          <div className="mob-punch-stats-grid">
            <div className="mob-punch-stat-box">
              <span className="mob-stat-label">Check In</span>
              <strong className="mob-stat-val">{state.checkIn}</strong>
            </div>
            <div className="mob-punch-stat-box">
              <span className="mob-stat-label">Working Hours</span>
              <strong className="mob-stat-val">{formatDuration(workedMinutes)}</strong>
            </div>
          </div>
        ) : (
          /* Phone 1: Not Punched In */
          <div className="mob-punch-stats-grid">
            <div className="mob-punch-stat-box">
              <div className="mob-stat-label-row">
                <span className="mob-stat-label">Working Hours</span>
                <span className="mob-stat-red-dot" />
              </div>
              <strong className="mob-stat-val">0h 0m</strong>
            </div>
            <div className="mob-punch-stat-box">
              <div className="mob-stat-label-row">
                <span className="mob-stat-label">Status</span>
                <span className="mob-stat-red-dot" />
              </div>
              <strong className="mob-stat-val text-not-present">Not Present</strong>
            </div>
          </div>
        )}

        {/* Mobile Captured Photo Showcase (Visible when Punched In or Completed) */}
        {(checkedIn || checkedOut) && (state.checkInSelfie || state.checkOutSelfie || getCachedPunchSelfie('in', state.date) || getCachedPunchSelfie('out', state.date)) && (
          <div className="mob-punch-photos-wrap">
            {(state.checkInSelfie || getCachedPunchSelfie('in', state.date)) && (
              <div
                className="mob-punch-photo-box"
                onClick={() => setCardLightboxPhoto({
                  url: resolveAvatarUrl(state.checkInSelfie) || getCachedPunchSelfie('in', state.date),
                  title: 'Punch In Photo',
                  time: state.checkIn ? `Punched in at ${state.checkIn}` : 'Punch In',
                })}
                role="button"
                tabIndex={0}
                title="Tap to enlarge punch-in photo"
              >
                <div className="desk-photo-fallback" style={{ fontSize: '10px' }}>
                  <Camera size={20} strokeWidth={1.5} />
                </div>
                <img
                  src={resolveAvatarUrl(state.checkInSelfie) || getCachedPunchSelfie('in', state.date)}
                  alt="Punch In Selfie"
                  className="mob-punch-photo-img"
                  onError={(e) => {
                    const cached = getCachedPunchSelfie('in', state.date);
                    if (cached && e.currentTarget.src !== cached) {
                      e.currentTarget.src = cached;
                      return;
                    }
                    e.currentTarget.style.display = 'none';
                  }}
                />
                <div className="mob-punch-photo-overlay">
                  <span className="mob-punch-photo-tag tag-in">In: {state.checkIn}</span>
                  <span className="mob-punch-photo-zoom"><ZoomIn size={11} /></span>
                </div>
              </div>
            )}
            {state.checkOutSelfie && (
              <div
                className="mob-punch-photo-box"
                onClick={() => setCardLightboxPhoto({
                  url: resolveAvatarUrl(state.checkOutSelfie) || getCachedPunchSelfie('out', state.date),
                  title: 'Punch Out Photo',
                  time: state.checkOut ? `Punched out at ${state.checkOut}` : 'Punch Out',
                })}
                role="button"
                tabIndex={0}
                title="Tap to enlarge punch-out photo"
              >
                <div className="desk-photo-fallback" style={{ fontSize: '10px' }}>
                  <Camera size={20} strokeWidth={1.5} />
                </div>
                <img
                  src={resolveAvatarUrl(state.checkOutSelfie) || getCachedPunchSelfie('out', state.date)}
                  alt="Punch Out Selfie"
                  className="mob-punch-photo-img"
                  onError={(e) => {
                    const cached = getCachedPunchSelfie('out', state.date);
                    if (cached && e.currentTarget.src !== cached) {
                      e.currentTarget.src = cached;
                      return;
                    }
                    e.currentTarget.style.display = 'none';
                  }}
                />
                <div className="mob-punch-photo-overlay">
                  <span className="mob-punch-photo-tag tag-out">Out: {state.checkOut}</span>
                  <span className="mob-punch-photo-zoom"><ZoomIn size={11} /></span>
                </div>
              </div>
            )}
          </div>
        )}

        {/* Action Buttons */}
        <div className="mob-punch-actions">
          {!checkedIn && !checkedOut && (
            <>
              <button
                type="button"
                className="mob-punch-btn-primary"
                onClick={() => openCamera('checkIn')}
                disabled={Boolean(processing) || Boolean(cameraMode)}
              >
                <Camera size={18} />
                <span>Punch In</span>
              </button>
              <button
                type="button"
                className="mob-punch-btn-disabled"
                disabled
              >
                <Camera size={18} />
                <span>Punch Out</span>
              </button>
            </>
          )}

          {checkedIn && !checkedOut && (
            <button
              type="button"
              className="mob-punch-btn-primary mob-punch-btn-out"
              onClick={() => openCamera('checkOut')}
              disabled={Boolean(processing) || Boolean(cameraMode)}
            >
              <Camera size={18} />
              <span>Punch Out</span>
            </button>
          )}

          {checkedOut && (
            <div className="mob-punch-completed-wrap">
              {state.correctionStatus === 'CORRECTION_PENDING' && (
                correctionCountdown > 0 ? (
                  <div className="mob-correction-card is-pending">
                    <div className="mob-punch-completed-bar">
                      <CheckCircle2 size={16} className="mob-completed-check" />
                      <span>Punch Out Completed</span>
                    </div>
                    <div className="mob-correction-timer-pill">
                      <Clock3 size={14} className="mob-correction-clock-icon" />
                      <span>Correction available in <strong className="mob-countdown-digits">{formatCountdown(correctionCountdown)}</strong></span>
                    </div>
                  </div>
                ) : (
                  <div className="mob-correction-ready-card">
                    <div className="mob-correction-ready-head">
                      <Sparkles size={14} className="mob-correction-sparkle-icon" />
                      <span className="mob-correction-ready-badge">Correction Available</span>
                    </div>
                    <p className="mob-correction-ready-text">
                      You can punch out again to correct an accidental early punch-out.
                    </p>
                    <button
                      type="button"
                      className="mob-punch-btn-primary mob-punch-btn-correction"
                      onClick={() => openCamera('checkOut')}
                      disabled={Boolean(processing) || Boolean(cameraMode)}
                    >
                      <RotateCcw size={16} />
                      <span>Punch Out Again</span>
                    </button>
                  </div>
                )
              )}

              {state.correctionStatus === 'CORRECTED' && (
                <div className="mob-punch-completed-bar mob-punch-corrected-bar">
                  <CheckCircle2 size={16} className="mob-completed-check" />
                  <span>Punch Out Updated Successfully</span>
                </div>
              )}

              {(!state.correctionStatus || state.correctionStatus === 'NONE') && (
                <div className="mob-punch-completed-bar">
                  <CheckCircle2 size={16} className="mob-completed-check" />
                  <span>Shift Attendance Completed</span>
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* ═══════════════════════════════════════════════════════════════
          DESKTOP CARD CONTAINER (Maintains Desktop Layout on >768px)
          ═══════════════════════════════════════════════════════════════ */}
      <div className="desk-punch-card">
        {/* 1. Card Header */}
        <div className="punch-heading">
          <div className="punch-heading-text">
            <div className="punch-eyebrow-row">
              <span className="punch-eyebrow">TODAY'S PUNCH</span>
              {checkedIn && !checkedOut && (
                <span className="punch-live-badge">
                  <span className="punch-live-dot" /> LIVE
                </span>
              )}
            </div>
            <h3 className="punch-title">{
              recoveryCompleted
                ? 'Attendance updated'
                : state.correctionStatus === 'CORRECTION_PENDING' && correctionCountdown <= 0
                  ? 'Correction available'
                  : state.correctionStatus === 'CORRECTION_PENDING'
                    ? 'Shift completed'
                    : checkedOut
                      ? (wasEarly ? 'Early punch-out recorded' : 'Shift completed')
                      : checkedIn
                        ? 'You are checked in'
                        : 'Ready to start your day?'
            }</h3>
          </div>
          <div className="punch-heading-actions">
            <span className={`punch-state ${recoveryCompleted || checkedOut ? 'done' : checkedIn ? 'active' : 'idle'}`}>
              <span className="punch-state-dot" />
              {statusLabel}
            </span>
          </div>
        </div>

        {/* 2. Desktop Work Mode Selection */}
        {!checkedIn && !checkedOut && (
          <div className="work-mode-section">
            <div className="work-mode-header">
              <span className="work-mode-label">WORK MODE</span>
              <span className="work-mode-subtext">Choose your work location today</span>
            </div>
            <div className="work-mode-segmented-control" role="tablist" aria-label="Select Work Mode">
              {(allowedWorkModes && allowedWorkModes.length > 0 ? allowedWorkModes : ['OFFICE', 'WFH', 'CLIENT_SITE']).map((mode) => {
                const upperKey = String(mode).toUpperCase();
                const cfg = workModeLabels[upperKey] || { label: mode || 'Office', Icon: Building2 };
                const isSelected = String(selectedWorkMode).toUpperCase() === upperKey;
                return (
                  <button
                    key={mode}
                    type="button"
                    role="tab"
                    aria-selected={isSelected}
                    className={`work-mode-segment${isSelected ? ' is-selected' : ''}`}
                    onClick={() => setSelectedWorkMode(mode)}
                  >
                    <cfg.Icon size={14} className="segment-icon" style={{ color: isSelected ? '#ffffff' : '#6d44f5' }} />
                    <span className="segment-title" style={{ color: isSelected ? '#ffffff' : '#1e293b', fontWeight: isSelected ? '700' : '600' }}>
                      {cfg.label}
                    </span>
                  </button>
                );
              })}
            </div>

            {String(selectedWorkMode).toUpperCase() === 'CLIENT_SITE' && allowedClientSites.length > 0 && (
              <div className="client-site-dropdown-wrap">
                <Briefcase size={14} className="client-site-icon" />
                <select
                  className="client-site-select"
                  value={selectedClientSiteId}
                  onChange={(e) => {
                    const site = allowedClientSites.find((s) => String(s.id) === e.target.value);
                    setSelectedClientSiteId(e.target.value);
                    setSelectedClientSiteName(site ? site.name : '');
                  }}
                >
                  {allowedClientSites.map((site) => (
                    <option key={site.id} value={String(site.id)}>
                      {site.name}{site.client_name ? ` — ${site.client_name}` : ''}
                    </option>
                  ))}
                </select>
                <ChevronDown size={14} className="client-site-chevron" />
              </div>
            )}
          </div>
        )}

        {/* Active Work Mode Pill */}
        {checkedIn && (
          <div className="work-mode-active-pill">
            <div className="active-pill-icon">
              {((activeWorkMode || 'OFFICE').toUpperCase() === 'OFFICE') && <Building2 size={13} />}
              {((activeWorkMode || '').toUpperCase() === 'WFH') && <Home size={13} />}
              {((activeWorkMode || '').toUpperCase() === 'CLIENT_SITE') && <Briefcase size={13} />}
            </div>
            <span className="active-pill-label">
              Working from <strong>{workModeLabels[(activeWorkMode || 'OFFICE').toUpperCase()]?.label || activeWorkMode || 'Office'}</strong>
              {activeClientSiteName && <> &mdash; {activeClientSiteName}</>}
            </span>
            <span className="active-pill-verified">Verified</span>
          </div>
        )}

        {/* 3. Action Buttons */}
        <div className="punch-actions">
          <button
            type="button"
            className={`punch-btn punch-btn-in ${checkedIn ? 'is-punched-in' : 'is-actionable'}`}
            onClick={() => openCamera('checkIn')}
            disabled={checkedIn || checkedOut || Boolean(processing) || Boolean(cameraMode)}
            aria-label={checkedIn ? `Punched in at ${state.checkIn}` : 'Punch in'}
          >
            {processing === 'checkIn' ? (
              <Loader2 size={16} className="spin" />
            ) : checkedIn ? (
              <CheckCircle2 size={16} />
            ) : (
              <LogIn size={16} />
            )}
            <span className="punch-btn-label">
              {processing === 'checkIn'
                ? 'Punching In…'
                : checkedIn
                  ? `In ${state.checkIn}`
                  : 'Punch In'}
            </span>
          </button>

          <button
            type="button"
            className={`punch-btn punch-btn-out ${checkedOut ? 'is-punched-out' : checkedIn ? 'is-actionable' : 'is-disabled'}`}
            onClick={() => openCamera('checkOut')}
            disabled={!checkedIn || checkedOut || Boolean(processing) || Boolean(cameraMode)}
            aria-label={checkedOut ? `Punched out at ${state.checkOut}` : 'Punch out'}
          >
            {processing === 'checkOut' ? (
              <Loader2 size={16} className="spin" />
            ) : checkedOut ? (
              <CheckCircle2 size={16} />
            ) : (
              <LogOut size={16} />
            )}
            <span className="punch-btn-label">
              {processing === 'checkOut'
                ? 'Punching Out…'
                : checkedOut
                  ? `Out ${state.checkOut}`
                  : 'Punch Out'}
            </span>
          </button>
        </div>

        {/* 3.1 Correction Buffer / Repunch Banner */}
        {checkedOut && (
          <div className="punch-correction-container">
            {state.correctionStatus === 'CORRECTION_PENDING' && (
              correctionCountdown > 0 ? (
                <div className="punch-correction-box is-pending">
                  <div className="punch-correction-icon-wrap pending-wrap">
                    <Clock3 size={16} />
                  </div>
                  <div className="punch-correction-content">
                    <div className="punch-correction-title-row">
                      <strong className="punch-correction-title">Punch Out Completed</strong>
                      <span className="punch-correction-badge badge-pending">Buffer Active</span>
                    </div>
                    <p className="punch-correction-desc">
                      Accidentally punched out early? Correction available in <strong className="punch-correction-timer">{formatCountdown(correctionCountdown)}</strong>
                    </p>
                  </div>
                </div>
              ) : (
                <div className="punch-correction-box is-available">
                  <div className="punch-correction-icon-wrap available-wrap">
                    <Sparkles size={16} />
                  </div>
                  <div className="punch-correction-content">
                    <div className="punch-correction-title-row">
                      <strong className="punch-correction-title">Correction Available</strong>
                      <span className="punch-correction-badge badge-active">Eligible Now</span>
                    </div>
                    <p className="punch-correction-desc">
                      You can punch out again to correct an accidental early punch-out. The latest punch-out will become effective.
                    </p>
                  </div>
                  <button
                    type="button"
                    className="punch-correction-action-btn"
                    onClick={() => openCamera('checkOut')}
                    disabled={Boolean(processing) || Boolean(cameraMode)}
                  >
                    <RotateCcw size={15} />
                    <span>Punch Out Again</span>
                  </button>
                </div>
              )
            )}

            {recoveryCompleted && (
              <div className="punch-correction-box is-corrected">
                <div className="punch-correction-icon-wrap corrected-wrap">
                  <CheckCircle2 size={16} />
                </div>
                <div className="punch-correction-content">
                  <div className="punch-correction-title-row">
                    <strong className="punch-correction-title">Punch Out Updated Successfully</strong>
                    <span className="punch-correction-badge badge-success">Corrected</span>
                  </div>
                  <p className="punch-correction-desc">
                    Effective punch-out: <strong>{state.checkOut}</strong> &bull; Total working hours recalculated automatically.
                  </p>
                </div>
              </div>
            )}
          </div>
        )}

        {/* Desktop Captured Photo Showcase (Visible when Punched In or Completed) */}
        {(checkedIn || checkedOut) && (state.checkInSelfie || state.checkOutSelfie || getCachedPunchSelfie('in', state.date) || getCachedPunchSelfie('out', state.date)) && (
          <div className="desk-punch-photos-wrap">
            <div className="desk-punch-photos-head">
              <span className="desk-punch-photos-title">CAPTURED ATTENDANCE PHOTOS</span>
              <span className="desk-punch-photos-hint">Click photo to inspect full size</span>
            </div>
            <div className="desk-punch-photos-grid">
              {(state.checkInSelfie || getCachedPunchSelfie('in', state.date)) && (
                <div
                  className="desk-punch-photo-card"
                  onClick={() => setCardLightboxPhoto({
                    url: resolveAvatarUrl(state.checkInSelfie) || getCachedPunchSelfie('in', state.date),
                    title: 'Punch In Photo',
                    time: state.checkIn ? `Punched in at ${state.checkIn}` : 'Punch In',
                  })}
                  role="button"
                  tabIndex={0}
                  title="Click to enlarge punch-in photo"
                >
                  <div className="desk-photo-fallback">
                    <Camera size={26} strokeWidth={1.5} />
                    <span>Punch In Selfie</span>
                  </div>
                  <img
                    src={resolveAvatarUrl(state.checkInSelfie) || getCachedPunchSelfie('in', state.date)}
                    alt="Punch In Selfie"
                    className="desk-punch-photo-img"
                    onError={(e) => {
                      const cached = getCachedPunchSelfie('in', state.date);
                      if (cached && e.currentTarget.src !== cached) {
                        e.currentTarget.src = cached;
                        return;
                      }
                      e.currentTarget.style.display = 'none';
                    }}
                  />
                  <div className="desk-punch-photo-overlay">
                    <span className="desk-photo-tag tag-in">Punch In: {state.checkIn}</span>
                    <span className="desk-photo-zoom"><ZoomIn size={12} /> Enlarge</span>
                  </div>
                </div>
              )}
              {state.checkOutSelfie && (
                <div
                  className="desk-punch-photo-card"
                  onClick={() => setCardLightboxPhoto({
                    url: resolveAvatarUrl(state.checkOutSelfie) || getCachedPunchSelfie('out', state.date),
                    title: 'Punch Out Photo',
                    time: state.checkOut ? `Punched out at ${state.checkOut}` : 'Punch Out',
                  })}
                  role="button"
                  tabIndex={0}
                  title="Click to enlarge punch-out photo"
                >
                  <div className="desk-photo-fallback">
                    <Camera size={26} strokeWidth={1.5} />
                    <span>Punch Out Selfie</span>
                  </div>
                  <img
                    src={resolveAvatarUrl(state.checkOutSelfie) || getCachedPunchSelfie('out', state.date)}
                    alt="Punch Out Selfie"
                    className="desk-punch-photo-img"
                    onError={(e) => {
                      const cached = getCachedPunchSelfie('out', state.date);
                      if (cached && e.currentTarget.src !== cached) {
                        e.currentTarget.src = cached;
                        return;
                      }
                      e.currentTarget.style.display = 'none';
                    }}
                  />
                  <div className="desk-punch-photo-overlay">
                    <span className="desk-photo-tag tag-out">Punch Out: {state.checkOut}</span>
                    <span className="desk-photo-zoom"><ZoomIn size={12} /> Enlarge</span>
                  </div>
                </div>
              )}
            </div>
          </div>
        )}

        {/* 4. Status Row */}
        <div className="punch-status-row">
          <div className="punch-status-block">
            <div className={`punch-status-icon-wrap ${checkedIn ? 'active' : ''}`}>
              <Clock3 size={15} />
            </div>
            <div className="punch-status-details">
              <span className="punch-status-title">Check-in</span>
              <strong className="punch-status-time">{state.checkIn || '—'}</strong>
              <span className="punch-status-subtext">
                {checkedIn ? 'Recorded today' : 'Not recorded'}
              </span>
            </div>
          </div>

          <div className="punch-status-divider" />

          <div className="punch-status-block">
            <div className={`punch-status-icon-wrap ${checkedOut ? 'active' : ''}`}>
              <Clock3 size={15} />
            </div>
            <div className="punch-status-details">
              <span className="punch-status-title">Check-out</span>
              <strong className="punch-status-time">{state.checkOut || '—'}</strong>
              <span className="punch-status-subtext">
                {checkedOut ? 'Shift ended' : (checkedIn ? 'In progress' : 'Not recorded')}
              </span>
            </div>
          </div>

          <div className="punch-status-divider" />

          <div
            className="punch-status-block location-block"
            onClick={() => { if (liveGps.status !== 'detected') detectLiveLocation(); }}
            style={liveGps.status !== 'detected' ? { cursor: 'pointer' } : undefined}
            title={liveGps.status !== 'detected' ? 'Tap to detect GPS location' : undefined}
          >
            <div className={`punch-status-icon-wrap ${liveGps.status === 'detected' || state.checkInLocation || state.checkOutLocation ? 'active' : ''}`}>
              <MapPin size={15} />
            </div>
            <div className="punch-status-details punch-status-details-gps">
              <span className="punch-status-title">GPS Location</span>
              {(() => {
                const locVal = state.checkInLocation || state.checkOutLocation;
                const hasValidLocVal = Boolean(
                  locVal &&
                  String(locVal).toLowerCase() !== 'location detected' &&
                  String(locVal).toLowerCase() !== 'none'
                );
                const headingText = hasValidLocVal
                  ? locVal
                  : liveGps.status === 'error'
                    ? (liveGps.label || 'Turn on GPS / Location')
                    : (liveGps.label && liveGps.label.toLowerCase() !== 'location detected')
                      ? liveGps.label
                      : (liveGps.detail && !liveGps.detail.includes('°'))
                        ? liveGps.detail
                        : String(selectedWorkMode).toUpperCase() === 'WFH'
                          ? 'Work from Home'
                          : String(selectedWorkMode).toUpperCase() === 'CLIENT_SITE'
                            ? (selectedClientSiteName || 'Client Site')
                            : 'Detecting location...';

                const subtext = hasValidLocVal
                  ? null
                  : liveGps.status === 'error'
                    ? (liveGps.detail || 'Turn on GPS / Location Services on your mobile device or laptop and tap to retry')
                    : String(selectedWorkMode).toUpperCase() === 'WFH'
                      ? (liveGps.detail || 'Remote / Home location')
                      : String(selectedWorkMode).toUpperCase() === 'CLIENT_SITE'
                        ? (selectedClientSiteName ? `Assigned: ${selectedClientSiteName}` : (liveGps.detail || 'Client office'))
                        : (liveGps.detail || 'Waiting for browser location');

                const showSubtext = Boolean(subtext && String(subtext).trim() !== String(headingText).trim());

                return (
                  <>
                    <strong className="punch-status-time punch-gps-heading">
                      {headingText}
                    </strong>
                    {showSubtext && (
                      <span className="punch-status-subtext punch-gps-subtext">
                        {subtext}
                      </span>
                    )}
                  </>
                );
              })()}
            </div>
          </div>
        </div>
      </div>

      <canvas ref={canvasRef} className="punch-hidden-canvas" />

      {/* ═══════════════════════════════════════════════════════════════
          EXACT MOBILE PUNCH FLOW MODAL (Phones 2, 3, 4)
          Rendered via Portal to document.body to ensure true 100vw x 100dvh fullscreen!
          ═══════════════════════════════════════════════════════════════ */}
      {cameraMode && ReactDOM.createPortal(
        <div className={`mob-flow-backdrop mob-flow-${flowStep}`} role="dialog" aria-modal="true">
          <div className={`mob-flow-container flow-${flowStep}`}>

            {/* ── STEP 1: CAMERA SCREEN (Phone 2) ── */}
            {flowStep === 'camera' && (
              <div className="mob-camera-screen">
                <div className="mob-camera-topbar">
                  <span className="mob-camera-instruction">Position your face in the frame</span>
                  <button
                    type="button"
                    className="mob-camera-close-btn"
                    onClick={closeCamera}
                    aria-label="Close"
                  >
                    <X size={20} />
                  </button>
                </div>

                {cameraPhase === 'error' ? (
                  <div className="mob-camera-error-view">
                    <AlertTriangle size={36} className="mob-camera-error-icon" />
                    <h3>Camera access needed</h3>
                    <p>{cameraError || 'Please allow camera permission to verify your face.'}</p>
                    <div className="mob-camera-error-actions" style={{ display: 'flex', flexDirection: 'column', gap: '10px', width: '100%', maxWidth: '300px', margin: '0 auto' }}>
                      <label
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'center',
                          cursor: 'pointer',
                          backgroundColor: '#6366f1',
                          color: '#ffffff',
                          fontWeight: '700',
                          padding: '12px 18px',
                          borderRadius: '12px',
                          textAlign: 'center',
                          gap: '8px',
                          boxShadow: '0 4px 14px rgba(99, 102, 241, 0.4)'
                        }}
                      >
                        <Camera size={18} />
                        <span>Take Photo with Camera</span>
                        <input
                          type="file"
                          accept="image/*"
                          capture="user"
                          style={{ display: 'none' }}
                          onChange={handleFallbackCapture}
                        />
                      </label>
                      <button
                        type="button"
                        className="mob-btn-retry"
                        onClick={() => startCameraStream(facingMode)}
                      >
                        Try Live Camera Again
                      </button>
                      <button
                        type="button"
                        className="mob-btn-secondary"
                        onClick={closeCamera}
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                ) : (
                  <>
                    <div className="mob-viewfinder-wrap">
                      <div className="mob-viewfinder-frame">
                        <video
                          ref={videoRef}
                          playsInline
                          autoPlay
                          muted
                          className="mob-camera-video"
                        />
                        {/* 4 White Corner Brackets from Reference */}
                        <div className="mob-bracket mob-bracket-tl" />
                        <div className="mob-bracket mob-bracket-tr" />
                        <div className="mob-bracket mob-bracket-bl" />
                        <div className="mob-bracket mob-bracket-br" />
                      </div>
                    </div>

                    <div className="mob-camera-bottom-bar">
                      <div className="mob-camera-bottom-spacer" />
                      <button
                        type="button"
                        className="mob-shutter-btn"
                        onClick={handleMobileCapture}
                        disabled={cameraPhase !== 'preview'}
                        aria-label="Take Photo"
                      >
                        <span className="mob-shutter-inner" />
                      </button>
                      <button
                        type="button"
                        className="mob-flip-btn"
                        onClick={toggleCameraFacing}
                        title="Flip Camera"
                        aria-label="Flip Camera"
                      >
                        <RefreshCw size={20} />
                      </button>
                    </div>
                  </>
                )}
              </div>
            )}

            {/* ── STEP 2: VERIFICATION SCREEN (Phone 3) ── */}
            {flowStep === 'verifying' && (
              <div className="mob-verify-screen">
                <div className="mob-verify-badge-wrap">
                  <div className="mob-verify-ring">
                    <div className="mob-verify-circle">
                      <Check size={38} strokeWidth={3.5} className="mob-verify-check-icon" />
                    </div>
                  </div>
                </div>

                <h2 className="mob-verify-title">Verifying your details...</h2>

                {/* 3 Real Verification Checks */}
                <div className="mob-verify-checklist">
                  {[
                    { key: 'photo', label: 'Photo verification', status: verifyChecks.photo },
                    { key: 'location', label: 'Location check', status: verifyChecks.location },
                    { key: 'time', label: 'Time verification', status: verifyChecks.time },
                  ].map((item) => {
                    const cls =
                      item.status === 'verified' ? 'is-verified' :
                      item.status === 'error' ? 'is-error' :
                      item.status === 'checking' ? 'is-checking' : 'is-pending';
                    return (
                      <div className="mob-verify-item" key={item.key}>
                        <div className={`mob-check-icon-box ${cls}`}>
                          {item.status === 'verified' ? (
                            <Check size={14} strokeWidth={3} />
                          ) : item.status === 'error' ? (
                            <X size={14} strokeWidth={3} />
                          ) : item.status === 'checking' ? (
                            <Loader2 size={13} className="spin" />
                          ) : (
                            <span className="mob-check-pending-dot" />
                          )}
                        </div>
                        <span className="mob-check-label">{item.label}</span>
                      </div>
                    );
                  })}
                </div>

                {/* Error handling during verification */}
                {(locationError || cameraError || error) && (
                  <div className="mob-verify-error-banner">
                    <div className="mob-verify-error-head">
                      <AlertTriangle size={20} className="mob-verify-error-icon" />
                      <strong className="mob-verify-error-title">Unable to complete punch</strong>
                    </div>
                    <span className="mob-verify-error-msg">{locationError || cameraError || error || 'Verification failed. Please try again.'}</span>
                    <div className="mob-verify-error-buttons">
                      <button
                        type="button"
                        className="mob-btn-retry"
                        onClick={() => {
                          setError('');
                          setLocationError('');
                          setCameraError('');
                          setCapturedLocation(null);
                          setCapturedGeoError(null);
                          const locPromise = getLocationWithStatus();
                          locationPromiseRef.current = locPromise;
                          locPromise.then((res) => {
                            setCapturedLocation(res.location || null);
                            setCapturedGeoError(res.location ? null : { code: res.errorCode, message: res.errorMessage });
                          });
                          setFlowStep('camera');
                          startCameraStream(facingMode);
                        }}
                      >
                        Try Again
                      </button>
                      <button
                        type="button"
                        className="mob-btn-secondary"
                        onClick={closeCamera}
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                )}
              </div>
            )}

            {/* ── STEP 3: LIVE 3D SUCCESS SCREEN (Phone 4) ── */}
            {flowStep === 'success' && successDetails && (
              <AttendanceSuccessAnimation
                type={successDetails.mode === 'checkOut' ? 'punch-out' : 'punch-in'}
                attendance={successDetails}
                onDone={handleDone}
              />
            )}

          </div>
        </div>,
        document.body
      )}
      {/* ═══════════════════════════════════════════════════════════════
          ACCESSIBLE LIGHTBOX MODAL FOR INSPECTING CARD PHOTOS
          ═══════════════════════════════════════════════════════════════ */}
      {cardLightboxPhoto && ReactDOM.createPortal(
        <div
          className="asa-lightbox-backdrop"
          onClick={() => setCardLightboxPhoto(null)}
          role="dialog"
          aria-modal="true"
          aria-label="Attendance photo preview"
        >
          <div className="asa-lightbox-content" onClick={(e) => e.stopPropagation()}>
            <div className="asa-lightbox-header">
              <div className="asa-lightbox-header-text">
                <span className="asa-lightbox-badge">{cardLightboxPhoto.title}</span>
                <span className="asa-lightbox-timestamp">{cardLightboxPhoto.time}</span>
              </div>
              <button
                type="button"
                className="asa-lightbox-close"
                onClick={() => setCardLightboxPhoto(null)}
                aria-label="Close enlarged preview"
              >
                <X size={20} />
              </button>
            </div>
            <div className="asa-lightbox-img-box">
              <img
                src={cardLightboxPhoto.url}
                alt={cardLightboxPhoto.title}
                className="asa-lightbox-full-img"
              />
            </div>
            <div className="asa-lightbox-footer">
              <div className="asa-lightbox-meta">
                <ShieldCheck size={14} style={{ color: '#10b981' }} />
                <span className="asa-meta-text">Verified Attendance Selfie</span>
              </div>
            </div>
          </div>
        </div>,
        document.body
      )}
    </div>
  );
}
