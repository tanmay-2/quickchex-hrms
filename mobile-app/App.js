/**
 * File: mobile-app/App.js
 * Purpose: Root Expo React Native application component managing navigation, session restore, and OTA updates.
 * Connected files: index.js, src/services/authService.js, src/screens/*.
 */
// UI Components:
//   • <TAB_SCREENS />
//   • <App />
// Key Functions & Handlers:
//   • checkForUpdates()
//   • restoreSession()
//   • handleLogin()
//   • handleOtpRequired()
//   • handleOtpSuccess()
//   • handleLogout()
//   • navigate()
//   • goBack()
//   • ... and 2 more handlers
// ==============================================================================

import React, { useState, useEffect } from 'react';
import {
  StyleSheet, View, ActivityIndicator, TouchableOpacity,
  Text, Platform, StatusBar, Alert,
} from 'react-native';
import * as Updates from 'expo-updates';
import authService from './src/services/authService';
import { COLORS, ROLE_NAV, normalizeRole } from './src/theme/tokens';
import { triggerHaptic } from './src/components/ModernUI';

// 1:1 Website Clone Wrapper
import WebCloneScreen from './src/screens/WebCloneScreen';

// Auth screens
import LoginScreen from './src/screens/LoginScreen';
import OtpScreen from './src/screens/OtpScreen';

// Shared screens (all roles)
import HomeScreen from './src/screens/HomeScreen';
import AttendanceScreen from './src/screens/AttendanceScreen';
import LeaveScreen from './src/screens/LeaveScreen';
import SalaryScreen from './src/screens/SalaryScreen';
import TasksScreen from './src/screens/TasksScreen';
import RegularizationScreen from './src/screens/RegularizationScreen';
import DirectoryScreen from './src/screens/DirectoryScreen';
import PoliciesScreen from './src/screens/PoliciesScreen';
import TicketsScreen from './src/screens/TicketsScreen';
import HolidaysScreen from './src/screens/HolidaysScreen';
import ProfileScreen from './src/screens/ProfileScreen';

// Role-specific screens
import AdminDashboardScreen from './src/screens/AdminDashboardScreen';
import ManagerDashboardScreen from './src/screens/ManagerDashboardScreen';
import LeaveApprovalsScreen from './src/screens/LeaveApprovalsScreen';
import AllAttendanceScreen from './src/screens/AllAttendanceScreen';
import GeoLocationScreen from './src/screens/GeoLocationScreen';
import ReportsScreen from './src/screens/ReportsScreen';

// Tab screens (show bottom nav)
const TAB_SCREENS = new Set([
  'home', 'attendance', 'regularization', 'leaves', 'salary',
  'adminDashboard', 'managerDashboard', 'teamDashboard', 'profile',
  'allAttendance', 'leaveApprovals', 'teamAttendance',
]);

function getDefaultScreen(role) {
  const r = normalizeRole(role);
  if (r === 'admin') return 'adminDashboard';
  if (r === 'manager' || r === 'teamleader') return 'managerDashboard';
  return 'home';
}

export default function App() {
  const [appMode, setAppMode] = useState('native'); // 'native' (pure native screens) | 'web' (1:1 clone of website)
  const [session, setSession] = useState(null);
  const [appLoading, setAppLoading] = useState(true);
  const [authStep, setAuthStep] = useState('login'); // 'login' | 'otp'
  const [otpEmail, setOtpEmail] = useState('');
  const [currentScreen, setCurrentScreen] = useState('home');

  useEffect(() => {
    restoreSession();
    checkForUpdates();
  }, []);

  const checkForUpdates = async () => {
    if (__DEV__) return;
    try {
      const update = await Updates.checkForUpdateAsync();
      if (update.isAvailable) {
        await Updates.fetchUpdateAsync();
        Alert.alert(
          '🚀 Update Available',
          'A new version with the latest features and improvements has been downloaded. Restart now to apply?',
          [
            { text: 'Later', style: 'cancel' },
            {
              text: 'Restart Now',
              onPress: async () => {
                await Updates.reloadAsync();
              },
            },
          ]
        );
      }
    } catch (e) {
      console.warn('OTA update check error:', e);
    }
  };

  const restoreSession = async () => {
    try {
      const s = await authService.getSession();
      if (s) {
        setSession(s);
        setCurrentScreen(getDefaultScreen(s.role));
      }
    } catch {}
    setAppLoading(false);
  };

  const handleLogin = async () => {
    const s = await authService.getSession();
    setSession(s);
    if (s) {
      setCurrentScreen(getDefaultScreen(s.role));
    }
  };

  const handleOtpRequired = (email) => {
    setOtpEmail(email);
    setAuthStep('otp');
  };

  const handleOtpSuccess = async () => {
    const s = await authService.getSession();
    setSession(s);
    if (s) {
      setCurrentScreen(getDefaultScreen(s.role));
    }
    setAuthStep('login');
  };

  const handleLogout = async () => {
    await authService.logout();
    setSession(null);
    setCurrentScreen('home');
    setAuthStep('login');
  };

  const navigate = (screen) => setCurrentScreen(screen);
  const goBack = () => setCurrentScreen(getDefaultScreen(session?.role));

  // ── Web Clone View (1:1 Website Clone & Real-Time Sync) ──
  if (appMode === 'web') {
    return <WebCloneScreen onExitClone={() => setAppMode('native')} />;
  }

  // ── App Loading ──
  if (appLoading) {
    return (
      <View style={s.center}>
        <StatusBar barStyle="light-content" backgroundColor={COLORS.bg} />
        <ActivityIndicator size="large" color={COLORS.blueLight} />
      </View>
    );
  }

  // ── Auth Flow ──
  if (!session) {
    if (authStep === 'otp') {
      return <OtpScreen email={otpEmail} onOtpSuccess={handleOtpSuccess} onBack={() => setAuthStep('login')} />;
    }
    return (
      <View style={{ flex: 1 }}>
        <TouchableOpacity style={s.topWebBadge} onPress={() => setAppMode('web')}>
          <Text style={s.topWebBadgeText}>🌐 Open 1:1 Website Clone Portal</Text>
        </TouchableOpacity>
        <LoginScreen onLoginSuccess={handleLogin} onOtpRequired={handleOtpRequired} />
      </View>
    );
  }

  const role = normalizeRole(session.role);

  // ── Screen Renderer ──
  const renderScreen = () => {
    const shared = { session, onBack: goBack };
    const withNav = { ...shared, onNavigate: navigate };

    switch (currentScreen) {
      // ─── SHARED ───
      case 'home':         return <HomeScreen {...withNav} />;
      case 'attendance':   return <AttendanceScreen {...withNav} />;
      case 'leaves':       return <LeaveScreen {...shared} />;
      case 'salary':       return <SalaryScreen {...shared} />;
      case 'tasks':        return <TasksScreen {...shared} />;
      case 'regularization': return <RegularizationScreen {...shared} />;
      case 'directory':    return <DirectoryScreen onBack={goBack} />;
      case 'policies':     return <PoliciesScreen onBack={goBack} />;
      case 'tickets':      return <TicketsScreen {...shared} />;
      case 'holidays':     return <HolidaysScreen onBack={goBack} />;
      case 'profile':      return <ProfileScreen {...shared} onLogout={handleLogout} />;

      // ─── ADMIN ───
      case 'adminDashboard':  return <AdminDashboardScreen {...shared} onNavigate={navigate} />;
      case 'allAttendance':   return <AllAttendanceScreen {...shared} />;
      case 'geoLocation':     return <GeoLocationScreen onBack={goBack} />;
      case 'reports':         return <ReportsScreen onBack={goBack} />;

      // ─── MANAGER / TL ───
      case 'managerDashboard': return <ManagerDashboardScreen {...shared} onNavigate={navigate} />;
      case 'teamDashboard':    return <ManagerDashboardScreen {...shared} onNavigate={navigate} />;
      case 'teamAttendance':   return <AllAttendanceScreen {...shared} />;
      case 'leaveApprovals':   return <LeaveApprovalsScreen {...shared} />;

      default: return <HomeScreen {...withNav} />;
    }
  };

  // Role-based bottom tabs
  const bottomTabs = ROLE_NAV[role] || ROLE_NAV.employee;
  const isTabScreen = TAB_SCREENS.has(currentScreen);

  return (
    <View style={s.root}>
      <StatusBar barStyle="dark-content" backgroundColor={COLORS.surface} />

      {/* Screen content */}
      <View style={{ flex: 1 }}>
        {renderScreen()}
      </View>

      {/* Switch to Web Clone Floating Button */}
      <TouchableOpacity
        style={s.floatingSwitchBtn}
        onPress={() => setAppMode('web')}
        activeOpacity={0.85}
      >
        <Text style={s.floatingSwitchText}>🌐 Switch to 1:1 Web Portal</Text>
      </TouchableOpacity>

      {/* Bottom Navigation (Floating Curved Dock) */}
      {isTabScreen && (
        <View style={s.bottomBar}>
          {bottomTabs.map(tab => {
            const active = currentScreen === tab.id;
            return (
              <TouchableOpacity
                key={tab.id}
                style={s.navItem}
                onPress={() => {
                  triggerHaptic('selection');
                  setCurrentScreen(tab.id);
                }}
                activeOpacity={0.75}
              >
                {active && <View style={s.navActiveLine} />}
                <View style={[s.navIconWrap, active && s.navIconWrapActive]}>
                  <Text style={s.navEmoji}>{tab.icon}</Text>
                </View>
                <Text style={[s.navLabel, active && s.navLabelActive]}>{tab.label}</Text>
              </TouchableOpacity>
            );
          })}
        </View>
      )}
    </View>
  );
}

const s = StyleSheet.create({
  root: { flex: 1, backgroundColor: COLORS.bg },
  center: { flex: 1, backgroundColor: COLORS.bg, justifyContent: 'center', alignItems: 'center' },
  topWebBadge: {
    backgroundColor: '#4f46e5',
    paddingVertical: 8,
    alignItems: 'center',
    justifyContent: 'center',
    zIndex: 99,
  },
  topWebBadgeText: {
    color: '#ffffff',
    fontSize: 12,
    fontWeight: '700',
  },
  floatingSwitchBtn: {
    position: 'absolute',
    top: Platform.OS === 'ios' ? 44 : 32,
    right: 14,
    backgroundColor: '#4f46e5',
    paddingHorizontal: 12,
    paddingVertical: 6,
    borderRadius: 20,
    zIndex: 100,
    shadowColor: '#4f46e5',
    shadowOffset: { width: 0, height: 3 },
    shadowOpacity: 0.35,
    shadowRadius: 5,
    elevation: 8,
  },
  floatingSwitchText: {
    color: '#ffffff',
    fontSize: 11,
    fontWeight: '700',
  },
  bottomBar: {
    flexDirection: 'row',
    backgroundColor: '#ffffff',
    marginHorizontal: 16,
    marginBottom: Platform.OS === 'ios' ? 24 : 12,
    borderRadius: 24,
    paddingTop: 8,
    paddingBottom: Platform.OS === 'ios' ? 12 : 8,
    shadowColor: '#0f172a',
    shadowOffset: { width: 0, height: 6 },
    shadowOpacity: 0.12,
    shadowRadius: 16,
    elevation: 12,
    borderWidth: 1,
    borderColor: '#f1f5f9',
  },
  navItem: { flex: 1, alignItems: 'center', paddingVertical: 2 },
  navIconWrap: {
    width: 44, height: 28, borderRadius: 14,
    alignItems: 'center', justifyContent: 'center',
  },
  navIconWrapActive: {
    backgroundColor: COLORS.primarySubtle,
    shadowColor: COLORS.primary,
    shadowOpacity: 0.15,
    shadowRadius: 4,
    shadowOffset: { width: 0, height: 2 },
  },
  navEmoji: { fontSize: 18 },
  navLabel: { fontSize: 10, color: COLORS.textMuted, marginTop: 3, fontWeight: '600' },
  navLabelActive: { color: COLORS.primary, fontWeight: '800' },
  navActiveLine: {
    position: 'absolute',
    top: 0,
    width: 24,
    height: 3,
    borderRadius: 2,
    backgroundColor: COLORS.primary,
  },
});
