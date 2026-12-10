// ==============================================================================
// QUICKCHEX HRMS WEB FRONTEND - TOPRIGHTMENU.JSX
// Path: Frontend/hrms-frontend/src/components/TopRightMenu.jsx
// Purpose: Header utility bar displaying the current date, user avatar/initials
//          trigger, and a profile dropdown menu with logout action.
// Connected Styles, Utilities & Consumers:
//   • Styles: ./TopRightMenu.css
//   • Utilities: handleGlobalLogout from ../utils/authUtils
//   • Consumers: pages/Dashboard/TopHeader.jsx, pages/Profile/Profile.jsx,
//                pages/TeamLeader/TLDashboard.jsx
// UI Components:
//   • <TopRightMenu />
// Key Functions & Handlers:
//   • handleClick()
//   • getInitials()
//   • handleLogout()
// ==============================================================================

import { useState, useRef, useEffect } from "react";
import { useNavigate } from "react-router-dom";
import { 
  PiBellDuotone, PiUserCircleDuotone, PiSlidersHorizontalDuotone, 
  PiUserGearDuotone, PiBookOpenDuotone, PiSignOutDuotone,
  PiCalendarBlankDuotone, PiCaretDownBold, PiCaretUpBold
} from "react-icons/pi";
import "./TopRightMenu.css";
import { handleGlobalLogout } from "../utils/authUtils";

// Component: TopRightMenu
// Purpose: Renders the top-right header date indicator and clickable user avatar with a profile dropdown.
// Props: profileImage (string), fullName (string), email (string),
//        headerCollapsed (unused prop), setHeaderCollapsed (unused prop).
// Outputs: JSX container with date button and avatar dropdown menu.
function TopRightMenu({ profileImage, fullName, email, headerCollapsed, setHeaderCollapsed }) {
  // Dropdown visibility state and container ref for outside-click detection.
  const [open, setOpen] = useState(false);
  const ref = useRef();
  const navigate = useNavigate();

  // ── CLOSE ON OUTSIDE CLICK ──
  useEffect(() => {
    const handleClick = (e) => {
      if (ref.current && !ref.current.contains(e.target)) {
        setOpen(false);
      }
    };

    document.addEventListener("mousedown", handleClick);
    return () => document.removeEventListener("mousedown", handleClick);
  }, []);

  // Helper: extracts up to 2 uppercase initials from the user's full name (or '?' if empty).
  const getInitials = (n) =>
    n ? n.trim().split(" ").filter(Boolean).map(w => w[0]).slice(0, 2).join("").toUpperCase() : "?";

  // Signs the user out via the shared logout utility and redirects via router navigate.
  const handleLogout = () => {
    handleGlobalLogout({ navigate });
  };

  // Dynamic date calculation
  const today = new Date();
  const formattedDate = `${String(today.getDate()).padStart(2, "0")}-${String(today.getMonth() + 1).padStart(2, "0")}-${today.getFullYear()}`;

  // Track broken avatar image URLs and reset error state when profileImage prop changes.
  const [imgError, setImgError] = useState(false);

  useEffect(() => {
    setImgError(false);
  }, [profileImage]);

  return (
    <div className="top-right-menu" ref={ref} style={{ display: 'flex', alignItems: 'center', gap: '15px' }}>

      {/* Date button */}
      <button className="de-header-btn de-date-btn" style={{ display: 'flex', alignItems: 'center', gap: '8px', background: 'transparent', border: 'none', color: '#6b7280', fontWeight: '500', fontSize: '14px', cursor: 'pointer' }}>
        <PiCalendarBlankDuotone />
        <span>{formattedDate}</span>
      </button>

      {/* AVATAR WRAPPER */}
      <div className="de-profile-wrapper-header" style={{ position: 'relative' }}>
        {/* Avatar button: shows profile photo when available, otherwise user initials */}
        <div 
          className="de-header-avatar" 
          onClick={() => setOpen(!open)}
          style={{ cursor: 'pointer' }}
        >
          {profileImage && !imgError ? (
            <img src={profileImage} alt="" onError={() => setImgError(true)} />
          ) : (
            <span>{getInitials(fullName)}</span>
          )}
        </div>

        {/* DROPDOWN */}
        {open && (
          <div className="de-profile-dropdown" style={{ position: 'absolute', right: 0, top: 'calc(100% + 10px)', zIndex: 100 }}>
            {/* User identity summary inside dropdown */}
            <div className="de-dropdown-user">
              <div className="de-dropdown-avatar">
                {profileImage && !imgError ? (
                  <img src={profileImage} alt="" onError={() => setImgError(true)} />
                ) : (
                  <span>{getInitials(fullName)}</span>
                )}
              </div>
              <div>
                <p className="de-dropdown-name">{fullName || "—"}</p>
                <p className="de-dropdown-email">{email || "—"}</p>
              </div>
            </div>

            <div className="de-dropdown-divider" />

            {/* Navigation and logout menu options */}
            <ul className="de-dropdown-menu">
              <li className="de-dropdown-item"><PiUserCircleDuotone className="de-di-icon"/> My Profile</li>
              <li className="de-dropdown-item"><PiSlidersHorizontalDuotone className="de-di-icon"/> Settings</li>
              <li className="de-dropdown-item"><PiUserGearDuotone className="de-di-icon"/> My Account</li>
              <li className="de-dropdown-item"><PiBookOpenDuotone className="de-di-icon"/> Knowledge Base</li>
              <li className="de-dropdown-item de-danger" onClick={handleLogout} style={{ cursor: 'pointer' }}>
                <PiSignOutDuotone className="de-di-icon"/> Logout
              </li>
            </ul>
          </div>
        )}
      </div>

    </div>
  );
}

export default TopRightMenu;