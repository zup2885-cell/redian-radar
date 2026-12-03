# Follow-Up Verification Review (Rework Cycle 1/1): BaokuanRadar v2.11.0 (Build 61)

Verify all 8 P0/P1 findings from the prior review (`39b503a`) have been fixed cleanly at current `HEAD` in `/Users/m3air/Downloads/工具`, and check for any new regressions.

## Strict Scope
- **READ-ONLY verification**: Do NOT modify files, touch `/Users/m3air/Desktop/爆款雷达.app`, or touch `/Users/m3air/Library/Application Support/BaokuanRadar`.

## 8 Fixes to Verify
1. **[P0] `runtime/server.py` (`_send_macos_notification`)**: Terminates `osascript` options with `'--'` before `text` (`-probe` safe).
2. **[P1] `runtime/server.py` (`JOB`, `start_job`, `search_work`), `runtime/studio_api.py` (`/grab`), `runtime/ui/studio-core.js` (`pollGrab`)**: Exceptions in background jobs propagate `JOB['error']` and `error` field on `/api/studio/grab`, rendering error toast instead of success toast.
3. **[P1] `runtime/own_account.py` (`bind`, `sync_public_profile`)**: Rebinding `homepage_url` clears stale `followers`, `recent_7d_posts`, `public_synced_at`, and `'抖音公开主页'` snapshot; incomplete `sync_public_profile` responses never fabricate `recent_7d_posts = 0`.
4. **[P1] `runtime/today_recommendations.py` (`regenerate_for_profile`)**: Checks both bare numbers and number+unit pairs (`2 步` cannot be rewritten as `2 万播放`).
5. **[P1] `runtime/studio_analytics.py` (`_likelihood`)**: Returns strictly `ratio >= 1.5` (`likely_hit`) and `ratio <= 0.7` (`likely_flop`) without falling back to `1.0×` samples.
6. **[P1] `runtime/car_comments.py` (`_resolve_pid`, `material`, `get`, `generate`), `runtime/workbench.py`, `runtime/server.py`**: Prefers active profile / non-auto scope when a video is shared between `legacy` and another IP, without breaking existing `legacy` report hashes.
7. **[P1] `runtime/ui/studio-home.js` (`renderRecommendationFeed`)**: Uses `rf.items` directly without falling back to unfiltered `all.topics` when `rf.items` is `[]`.
8. **[P1] `runtime/ui/studio-core.js` & `runtime/ui/studio-home.js` (`S.ownAccount` / `S.accountSnapshots`)**: Tags cached account data with `_profileId` and resets cache on IP switch or creation.

## Verification
- Inspect `git diff 39b503a..HEAD` and current files.
- Run `/Users/m3air/.local/share/uv/python/cpython-3.12.15-macos-aarch64-none/bin/python3.12 -m unittest tests/test_v211_features.py -v` and full `/Users/m3air/.local/share/uv/python/cpython-3.12.15-macos-aarch64-none/bin/python3.12 -m unittest discover -s tests -v`.
- Return verdict (`APPROVED` or `CHANGES_REQUIRED`), reviewed `git rev-parse HEAD`, and observed test counts via `worker_done`.

Placement: this machine (local), the user named it.
