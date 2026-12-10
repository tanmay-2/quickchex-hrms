# JSON Files Explained

JSON files cannot contain comments (`//` or `#`), so each JSON configuration file in the repository is documented here key by key without modifying the JSON files themselves.

---

## `package.json` (Root Workspace)
- **Purpose:** Defines workspace-level convenience npm scripts that delegate commands into `Frontend/hrms-frontend`, `mobile-app`, and `Attendance-portal/backend`.
- **Connects to:** `Frontend/hrms-frontend/package.json`, `mobile-app/package.json`, `migrate_postgres.bat`, and `Attendance-portal/backend/app/main.py`.

| Key | What it does |
|---|---|
| `name` | Identifier for the root npm workspace (`quickchex-workspace`). |
| `version` | Semantic version of the workspace package manifest (`1.0.0`). |
| `description` | Human-readable summary describing the consolidated Frontend, Mobile, and Backend repo. |
| `private` | Prevents accidental publishing of this monorepo root to npm. |
| `scripts.install:all` | Installs npm dependencies for both `Frontend/hrms-frontend` and `mobile-app`. |
| `scripts.dev:frontend` | Starts the Vite local development server for the React web portal. |
| `scripts.build:frontend` | Builds the production Vite static bundle for the web portal. |
| `scripts.preview:frontend` | Serves the built web portal locally for production preview. |
| `scripts.dev:mobile` | Starts the Expo / React Native Metro bundler inside `mobile-app`. |
| `scripts.mobile:android` | Builds and launches the React Native mobile app on Android. |
| `scripts.mobile:ios` | Builds and launches the React Native mobile app on iOS. |
| `scripts.migrate:postgres` | Runs the root Windows batch script `migrate_postgres.bat` to migrate data to PostgreSQL. |
| `scripts.start:backend` | Changes into `Attendance-portal/backend` and starts the FastAPI Uvicorn server with auto-reload on port `8000`. |
| `keywords` | Search tags describing the project tech stack. |
| `author` | Optional package maintainer metadata (currently blank). |
| `license` | Software license identifier (`ISC`). |

---

## `Frontend/hrms-frontend/package.json`
- **Purpose:** Defines npm scripts, React/UI/chart/utility runtime dependencies, ESLint/Vite/Tailwind build tools, and React resolution overrides for the web portal.
- **Connects to:** `Frontend/hrms-frontend/vite.config.js`, `Frontend/hrms-frontend/eslint.config.js`, `Frontend/hrms-frontend/src/main.jsx`, and root `package.json`.

| Key | What it does |
|---|---|
| `name` | Package name for the React frontend (`hrms-frontend`). |
| `private` | Prevents accidental publishing of this app to npm. |
| `version` | Semantic version of the frontend package (`0.0.0`). |
| `type` | Marks `.js` files in this folder as ES modules (`module`). |
| `scripts.dev` | Starts the Vite dev server and opens `/login` in the browser. |
| `scripts.build` | Builds the production static bundle into `dist/`. |
| `scripts.lint` | Runs ESLint across all files in `Frontend/hrms-frontend`. |
| `scripts.preview` | Serves the built `dist/` folder locally to preview production behavior. |
| `dependencies.axios` | HTTP client used alongside `apiClient.js` for backend requests. |
| `dependencies.lucide-react` | Icon set rendered in sidebars, headers, cards, and portals. |
| `dependencies.react` | Core React UI library (`^18.3.1`). |
| `dependencies.react-datepicker` | Date picker widget dependency. |
| `dependencies.react-dom` | DOM renderer for React components. |
| `dependencies.react-hot-toast` | Toast notifications shown after API actions and errors. |
| `dependencies.react-icons` | Additional UI icon packs. |
| `dependencies.react-router-dom` | Client-side router for Admin, Manager, and Employee portals. |
| `dependencies.recharts` | Charting library used in analytics and dashboard views. |
| `dependencies.three` | 3D graphics library installed in frontend dependencies. |
| `dependencies.xlsx` | Excel spreadsheet reader/exporter for reports and bulk sheets. |
| `devDependencies.@eslint/js` | Core ESLint JavaScript ruleset. |
| `devDependencies.@types/react` | TypeScript editor/type definitions for React. |
| `devDependencies.@types/react-dom` | TypeScript editor/type definitions for React DOM. |
| `devDependencies.@vitejs/plugin-react` | Vite plugin enabling React JSX transform and Fast Refresh. |
| `devDependencies.autoprefixer` | PostCSS plugin adding vendor CSS prefixes during builds. |
| `devDependencies.eslint` | Linter executable for JS/JSX code checks. |
| `devDependencies.eslint-plugin-react-hooks` | Enforces React Hooks dependency and call rules. |
| `devDependencies.eslint-plugin-react-refresh` | Warns when exports break Vite React Fast Refresh. |
| `devDependencies.globals` | Browser global variable definitions for ESLint. |
| `devDependencies.postcss` | CSS processing tool used with Tailwind and Autoprefixer. |
| `devDependencies.tailwindcss` | Tailwind CSS framework (`^4.3.3`). |
| `devDependencies.vite` | Frontend dev server and production bundler (`^8.0.1`). |
| `overrides.react` | Pins nested dependencies to the app's single `react` version. |
| `overrides.react-dom` | Pins nested dependencies to the app's single `react-dom` version. |

---

## `Frontend/hrms-frontend/vercel.json`
- **Purpose:** Configures Vercel single-page application (SPA) routing for the frontend deployment.
- **Connects to:** `Frontend/hrms-frontend/index.html` and `Frontend/hrms-frontend/src/App.jsx`.

| Key | What it does |
|---|---|
| `rewrites` | Array of Vercel URL rewrite rules evaluated before serving static routes. |
| `rewrites[0].source` | Matches all incoming URL paths (`/(.*)`). |
| `rewrites[0].destination` | Serves `/index.html` so React Router handles client-side navigation without 404 errors on refresh. |
