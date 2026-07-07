# Repository Guidelines

## Project Structure & Module Organization

This repository contains the MC4ROS2 web pipeline for ROS2 formal-verification preparation. Main product code lives in `mc4ros2-web/`: `backend/app/` is the FastAPI service, split into `routers/`, `models/`, `stages/`, `services/`, `artifacts/`, `export/`, `llm/`, and `ws/`; `backend/tests/` contains pytest coverage. `frontend/src/` is the Vite React app, organized by `api/`, `components/`, `stages/StageA` through `StageD`, `store/`, `types/`, and `ws/`. ROS2 helper scripts are in `scripts/`. External or vendored analysis tools are under `tools/`; avoid changing them unless the task explicitly targets tool integration.

## Build, Test, and Development Commands

Run backend commands from `mc4ros2-web/backend`:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
pytest
```

Run frontend commands from `mc4ros2-web/frontend`:

```bash
npm install
npm run dev
npm run build
npm test
```

For containerized local deployment, run `docker compose up --build` from `mc4ros2-web/`; the frontend is exposed on port `8080`.

## Coding Style & Naming Conventions

Backend code uses Python modules with snake_case filenames and functions, Pydantic models for API data, and async FastAPI routes where I/O is involved. Keep stage-specific logic in `app/stages/` and route wiring in `app/routers/`. Frontend code uses TypeScript, React function components, PascalCase component files, and camelCase hooks/utilities. Prefer existing Tailwind patterns and shared API clients over ad hoc fetch calls.

## Testing Guidelines

Backend tests use pytest and follow `backend/tests/test_*.py`. Add focused tests beside existing stage, parser, artifact, and registry tests when changing pipeline behavior. Frontend tests use Vitest; place new tests near the code under test using `*.test.ts` or `*.test.tsx`. Run `pytest`, `npm test`, and `npm run build` before submitting changes that affect both layers.

## Commit & Pull Request Guidelines

No usable local Git history is present in this checkout, so use concise Conventional Commit-style messages such as `feat: add Stage B trace preset validation` or `fix: preserve QoS overrides`. Pull requests should describe the user-visible change, list verification commands, link related requirements from `MC4ROS2_Pipeline_Requirements.md`, and include screenshots for UI changes.

## Security & Configuration Tips

Do not commit secrets from `backend/.env` or local ROS2 paths. Keep generated sessions, traces, caches, `node_modules/`, virtualenvs, and `__pycache__/` out of review. ROS2 tracing and performance workflows may require system packages such as LTTng and Babeltrace2; document any new host-level dependency in `TOOLS_DESCRIPTION.md` or deployment docs.
