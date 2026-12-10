// ==============================================================================
// QUICKCHEX HRMS WEB FRONTEND - MAIN.JSX
// Path: Frontend/hrms-frontend/src/main.jsx
// Purpose: Application entry point that loads theme stylesheets in cascade order
//          and mounts the React tree into the DOM #root container.
// Connected Modules & Styles:
//   • ./theme/tokens.css (base CSS custom properties)
//   • ./App.jsx (root router and page components)
//   • ./theme/app-theme.css & ./styles/dashboard-theme.css (theme overrides)
//   • ./theme/ThemeProvider (theme context provider)
// ==============================================================================

import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";

// 1. Tokens first - defines every colour, size and shadow.
import "./theme/tokens.css";

// 2. App (and with it, every page stylesheet).
import App from "./App.jsx";

// 3. Retrofit layer LAST so it overrides the old hardcoded page colours.
import "./theme/app-theme.css";
import "./styles/dashboard-theme.css";

import { ThemeProvider } from "./theme/ThemeProvider";

// Mount the root React application wrapped in ThemeProvider (theme state) and BrowserRouter (client routing).
ReactDOM.createRoot(document.getElementById("root")).render(
  <ThemeProvider>
    <BrowserRouter>
      {/* Root application router and page layout */}
      <App />
    </BrowserRouter>
  </ThemeProvider>
);

