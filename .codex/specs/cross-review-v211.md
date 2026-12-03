# Independent Cross-Review Request: BaokuanRadar v2.11.0 (Build 61)

You are an **independent code & contract reviewer** (`codex` / `gpt-6.2-sol` / `high`). You did NOT author the implementation or frontend. Perform a thorough, read-only audit of the workspace `/Users/m3air/Downloads/工具` (`git diff f123040..HEAD`)!

## Strict Scope
- **READ-ONLY audit**: Do NOT modify files, touch `/Users/m3air/Desktop/爆款雷达.app`, or touch `/Users/m3air/Library/Application Support/BaokuanRadar`.
- Compare `runtime/ui/studio-*.js`, `runtime/ui/studio.html`, `runtime/ui/studio-design.css` against `runtime/*.py` and `bundle/Info.plist`.

## Review Checklist
1. **Frontend-Backend Contract Accuracy**:
   - Verify every `fetch` / `api(...)` endpoint, query param, request JSON body key, HTTP method (`PATCH`/`DELETE` -> `_method`), and response field access across `studio-core.js`, `studio-hot.js`, `studio-breakdown.js`, `studio-home.js`, and `studio-research.js` matches `runtime/server.py`, `runtime/studio_api.py`, `runtime/studio_analytics.py`, `runtime/video_breakdown.py`, `runtime/track_hot.py`, `runtime/own_account.py`, `runtime/today_recommendations.py`, and `runtime/workbench.py`.
2. **Security & Isolation**:
   - Check CSP in `studio.html`, XSS escaping (`esc()` everywhere user/external strings render), path traversal protection in `server.py` static asset handler, zip-bomb & XML safety in `own_account.py` stdlib Excel parser, and command injection safety in macOS `osascript` notification delivery.
3. **Universal Multi-Track & Data Honesty**:
   - Verify switching off `legacy` to another vertical IP cleanly disables automotive-only exclusions in `track_hot.py`, injects full persona fields into breakdown & recommendation regeneration, computes real local analytics in `studio_analytics.py`, and NEVER fabricates `views`, `finish_rate`, or missing follower numbers.
4. **Tests & Integrity**:
   - Run `/Users/m3air/.local/share/uv/python/cpython-3.12.15-macos-aarch64-none/bin/python3.12 -m unittest discover -s tests -v` in an isolated manner and verify exact pass/fail results (confirm zero new regressions beyond the 6 pre-existing legacy DB-snapshot/v2.9 assertions on baseline `f123040`).

## Output Format via `worker_done`
Report:
- Exact verdict: `APPROVED` or `CHANGES_REQUIRED`
- Any **Blocking (P0)** or **Important (P1)** defects with exact file paths, line numbers, and reproducible failure scenario
- Exact unit test counts observed
- `git rev-parse HEAD` reviewed

Placement: this machine (local), the user named it.
