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
