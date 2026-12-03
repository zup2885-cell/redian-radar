# Task Specification: Backend v2.11.0 Universal Multi-Track & Full Analytics

You are implementing the backend upgrades for **爆款雷达 (BaokuanRadar) v2.11.0 (Build 61)** inside an isolated Orca child worktree of `/Users/m3air/Downloads/工具`.

## Strict Boundaries & File Scope
- **ONLY modify**: `runtime/*.py`, `runtime/config/*`, `runtime/schemas/*`, `bundle/*`, `tests/*.py`.
- **DO NOT modify**: `runtime/ui/*` (frontend is being rewritten in parallel on the main branch; zero file overlap is mandatory).
- **DO NOT touch** `/Users/m3air/Desktop/爆款雷达.app` or `/Users/m3air/Library/Application Support/BaokuanRadar` (all tests must use isolated temp dirs or read-only DB copies).
- Python binary to run tests: `/Users/m3air/.local/share/uv/python/cpython-3.12.15-macos-aarch64-none/bin/python3.12`.
- Keep all existing public functions and schema compatibility intact unless explicitly extended below so existing regression tests continue to pass.

---

## Required Changes & Exact Contracts

### 1. Version, Static Asset Serving & Dead Code Cleanup (`runtime/desktop_service.py`, `runtime/server.py`, `runtime/studio_api.py`, `bundle/Info.plist`)
1. Update `VERSION = '2.11.0'` in `runtime/desktop_service.py` and `runtime/server.py` (`/api/health`), and update `bundle/Info.plist` (`CFBundleShortVersionString` = `2.11.0`, `CFBundleVersion` = `61`).
2. In `runtime/server.py` `Handler.do_GET`:
   - Keep `/` and `/index.html` serving `studio.html` and `/legacy`, `/workbench.html` serving `workbench.html`.
   - Allow safely serving any existing file inside `UI` directory with extension in `{'.html', '.css', '.js', '.woff2', '.ttf', '.svg', '.png', '.json'}` (strictly validate `target = (UI / rel).resolve()` and `target.parent == UI.resolve()` or `UI.resolve() in target.parents`, and `target.is_file()`). Set `Cache-Control: no-store` on `.html`, `.css`, `.js` responses.
3. In `runtime/server.py` `Handler.post_api` for `/api/studio/*`:
   - Remove hardcoded automotive rejections (`NON_AUTO_EXCLUSIONS` check on `/track-hot/videos/search`) when `not track_hot.is_auto_profile(db, pid)`. Update job names/messages to reflect the active IP track instead of hardcoding `汽车三方向` / `车圈热点` when in non-auto mode.
   - Add `POST /api/studio/recommendations/regenerate`: starts background job via `start_job('按当前人设重生成推荐拍法', ...)` calling `today_recommendations.regenerate_for_profile(connection, pid)`, returning `202` (`{'ok': True, 'running': True, 'name': ...}`) or `409` if busy.
   - Add `POST /api/studio/own-account/sync-public`: starts background job via `start_job('同步本人公开主页数据', ...)` calling `own_account.sync_public_profile(connection, pid)`, returning `202` or `409`.
4. In `runtime/studio_api.py`:
   - Remove the duplicate obsolete `all_data(db, pid)` definition around lines 208–220 (keep the complete one below).
   - Remove the unreachable dead code block at lines 583–610 after `/monitor/refresh`.
   - Update `POST /api/studio/monitor/refresh` to return `dict(ok=True, monitor=own_metrics(db, pid))`.
   - In `/home` `mutate`: add `elif action == 'delete':` deleting from `studio_notes where id=? and profile_id=?` (raise `ValueError('找不到这条待办')` if `rowcount == 0`), returning `home(db, pid)`.
   - In `mutate`: handle `route.startswith('/accounts/') and method == 'DELETE'` by calling `monitor.delete_creator(db, ident, pid)` and returning `dict(ok=True)`.
   - In `PATCH /api/studio/accounts/<id>`: also accept optional `'followers'` (int `>= 0` or `None`) and `'signature'` (str `<= 300`), persisting directly into `monitored_creators`.

### 2. Zero External Machine Path Hardcoding & Stdlib `.xlsx` Parser (`runtime/own_account.py`, `runtime/aliyun.py`, `runtime/video_breakdown.py`, `runtime/radar.py`)
1. Add helper `find_ffmpeg()` (e.g. in `video_breakdown.py` / `aliyun.py` using `shutil.which('ffmpeg')` falling back to `~/.local/bin/ffmpeg`, `/opt/homebrew/bin/ffmpeg`, `/usr/local/bin/ffmpeg`, `/usr/bin/ffmpeg`) so `/Users/m3air` is never hardcoded.
2. Rewrite `own_account.parse(body)` in **pure Python stdlib** (`zipfile` + `xml.etree.ElementTree`):
   - Validate base64 decode & byte size (`<= 120_000`), verify zip uncompressed total size `<= 5_000_000` (zip-bomb guard).
   - Parse `xl/sharedStrings.xml` (if present), `xl/styles.xml` (or detect date serial column 0 cleanly), and the first worksheet (`xl/worksheets/sheet1.xml` or resolved via `xl/workbook.xml` + `xl/_rels/workbook.xml.rels`).
   - Support both inline strings (`t="inlineStr"`), shared strings (`t="s"`), direct strings (`t="str"`), and numeric/date serials (Excel 1900 epoch `datetime(1899, 12, 30) + timedelta(days=int(round(serial)))` for column 0 when numeric, and `int(float(val))` for integer count columns).
   - Verify exact headers `['日期', '总粉丝量', '粉丝净增', '吸粉量', '脱粉量', '回访粉丝量']` and `col 7` empty, `1 <= rows <= 366`, raising `ValueError('请选择数据中心「粉丝数据」导出的 Excel，作品数据表不适用')` on mismatch.
   - **Never invoke** `~/Library/Application Support/TzFilmDouyin/venv/bin/python`! Also keep `test_today_recommendations.py` passing (`test_07` generates an `.xlsx` using openpyxl or stdlib; make sure `test_07` works even if `TzFilmDouyin` venv isn't present or keep compatibility).
3. In `own_account.py`:
   - `bind(db, pid, body)` accepts optional `homepage_url` (validate with `monitor.normalize_creator_url` if provided and non-empty).
   - Implement `sync_public_profile(db, pid, reader=None)` which reads `homepage_url` from `binding(db, pid)`, enforces Douyin read guard (`search_gap_minutes` / login status), reads creator page via `(reader or radar.dy)('creator', homepage_url, 1, int(time.time() - 30 * 86400), timeout=150)`, updates `followers` and `recent_7d_posts` in `own_account:<pid>`, writes `studio_account_snapshots` for `radar.today()` when `followers` is an integer, and returns a concise status message.

### 3. macOS Native Local Notification Delivery (`runtime/server.py`)
- Implement `check_due_notifications(db, now_dt=None, notifier=None)`:
  - Scans all profiles' `studio_notes` where `day == today and remind == 1 and done == 0`.
  - Due condition: `(publish_time and hhmm >= publish_time) or (not publish_time and hhmm >= '09:00')`.
  - Deduplicates per day using `settings['notified_notes:' + today]` (list of note IDs).
  - Calls `(notifier or _send_macos_notification)(note['text'])` where `_send_macos_notification` runs `subprocess.run(['/usr/bin/osascript', '-e', 'on run argv\ndisplay notification (item 1 of argv) with title "爆款雷达 · 今日提醒"\nend run', text], timeout=5, check=False)`.
  - Call `check_due_notifications` periodically from `collection_worker` when `os.environ.get('BAOKUAN_DISABLE_NOTIFICATIONS') != '1'`.

### 4. Universal Multi-Track Engine & Full 14-Field Persona Integration
1. **Persona Structure (`runtime/studio_api.py`, `runtime/workbench.py`)**:
   - `studio_api.identity(db, pid)` returns all 15 persona keys cleanly (`id`, `IP名称`, `一句话定位`, `身份背景`, `目标受众`, `内容支柱`, `表达风格`, `视频形式`, `时长偏好`, `口吻样本`, `常用标题句式`, `禁区`, `变现方式`, `适合的选题`, `雷达关键词`, `主页链接`), plus `pillars: list[str]` and `is_auto_track: bool`.
   - Helper `is_auto_profile(db, pid)`: returns `True` if `pid == 'legacy'` AND custom pillars haven't been changed to non-automotive, OR if the profile's `field`/`keywords`/`pillars` match automotive terms and contain no non-automotive domain override. Otherwise `False`.
   - Inject non-empty full persona fields (`identity_bg`, `audience`, `pillars`, `style`, `voice_sample`, `title_patterns`, `constraints`, `monetization`, `fit_topics`) into:
     - `evidence.analyze(db, pid, row, comments)`
     - `video_breakdown.profile_signature(db, pid)` (include full persona fields in digest so editing persona marks old breakdowns stale!)
     - `workbench.material(db, pid, ids)` / `workbench.run_comparison`
2. **Regenerate Personalized Recommendations (`runtime/today_recommendations.py`)**:
   - Implement `regenerate_for_profile(db, pid, model=None)`:
     - Reads current `setup(db, pid)` and full `studio_api.identity(db, pid)`.
     - Takes current matching items from `build()` (up to 12 items).
     - Calls `(model or (lambda p: radar.model_json(db, p, ...)))` (note: create `runtime/schemas/recommendations_regen.json` if using `radar.model_json`! Remember `radar.model_json` requires a schema file in `runtime/schemas/`!) to rewrite `opening` and `angle` tailored to the new `目标受众`, `表达风格`, `口吻样本`, `禁区` while preserving source facts and avoiding unverified numbers.
     - Saves results in `settings['regenerated_recommendations:' + pid]` keyed by `profile_hash` + `item['id']`.
     - In `today_recommendations.build(...)`: merge regenerated `opening` / `angle` when `profile_hash` matches current persona/setup, expose `regenerated: bool` and `regenerated_at: str`, and update `message` to `'已按当前人设与目标观众生成专属开场与拍法'` when regenerated (keep existing message `'已按确认的来源和关键词筛选历史资料，尚未按新受众重新生成拍法。'` when not yet regenerated, preserving backwards compatibility!).
3. **Universal Hot Tracks (`runtime/track_hot.py`)**:
   - Preserve `is_automotive_text(...)` and automotive 3-direction behavior when `is_auto_profile(db, pid)` is `True` (so all tests in `test_track_hot.py` continue to pass).
   - When `is_auto_profile(db, pid)` is `False`:
     - Build dynamic `directions` from IP's `内容支柱` (IDs `pillar_0..pillar_3`), falling back to `[{'id':'industry_news','short':'行业动态','label':'行业热点与新风向','desc':'赛道最新动态、产品与平台变化'}, {'id':'methodology','short':'实操干货','label':'方法论与实操拆解','desc':'步骤教程、效率工具与实战案例'}, {'id':'pitfalls','short':'痛点避坑','label':'对比评测与常见避坑','desc':'选型对比、常见误区与真实体验'}]`.
     - Fetch `douyin_hot`, `ithome_rss`, `mydrivers_rss`, `ifanr_rss`, AND `bili_hot` (from `platforms.bili_hot()`), plus merge any rows in DB `hot` table for today; DO NOT apply `NON_AUTO_EXCLUSIONS` or reject AI/phone/tech/gaming/drama topics!
     - Score relevance using IP's `一句话定位`, `内容支柱`, `雷达关键词`, `适合的选题`: matched items get `track_match=True`, top hot items still included with `track_match=False` (`跨界参考`) if matched items are sparse (`< 8`).
     - Classify events into dynamic `directions` and generate dynamic `angles` + `search_keyword` + `suggested_queries` using IP's `雷达关键词` & event nouns.
     - In `search_videos(db, pid, query, ...)` and `_clean_track_items`: when `not is_auto_profile(db, pid)`, do NOT reject queries with `NON_AUTO_EXCLUSIONS` and do NOT filter out videos with `is_automotive_text`! Store results keyed by `(pid, track_key)` (`'汽车'` when auto, `'general'` when non-auto, or read from active track key cleanly in `videos_payload`).
     - In `build(db, pid)`: include `'track_name'`, `'is_auto_track'`, `'directions'`, `'suggested_queries'`, `'events'`, `'videos'`, etc.
4. **Universal Comment Mining & Intent Breakdown (`runtime/car_comments.py`, `runtime/today_recommendations.py`)**:
   - Keep `rules_version='car-questions-2'` in `car_comments.material()` so existing DB cached reports stay valid (`status == 'done'`).
   - Expand `FACETS` with universal dimensions (`method_step`, `cost_value`, `compare_choice`, `pitfall_risk`, `effect_proof`, `resource_tool`, `audience_fit`) alongside existing car facets.
   - Update `candidate(comment)`: match `facets(text)` OR (`len(re.sub(r'\W','',text)) >= 4` and regex `[？?]|怎么|如何|为什么|多少|哪个|区别|对比|推荐|避坑|值不值|值得|缺点|问题|教程|链接|求|请问`).
   - In `generate(db, vid, ...)`: detect owning `pid` (`monitored_creators` -> `research_refs` -> `studio_api.current(db)`). If `is_auto_profile(db, pid)`, keep automotive prompt; otherwise prompt LLM with IP's `field` and `audience` to extract real audience questions (using same schema `car-comments.json`, `vehicle_context` holds <=40-char topic/product context). Also in `validate` / `prune_groups`, if `not is_auto_profile(db, pid)`, do not enforce strict car-only facet intersection when question and comment share universal facets or meaningful overlap/question tokens.
   - In `today_recommendations.comment_insights(video)`: add deterministic `intent_breakdown` (`question`, `praise`, `critique`, `other`, `total`, `question_pct`, `praise_pct`, `critique_pct`) and `facet_counts` (`[{'facet': k, 'label': v, 'count': n}]`).
5. **Dynamic Video Categories (`runtime/studio_api.py`)**:
   - Add `available_categories(db, pid)`: if `is_auto_profile(db, pid)`, return `['选车建议','实车试驾','用车知识','车型介绍','观点讨论','其他']`; otherwise combine IP's `pillars` + `['干货教程','案例拆解','观点讨论','测评对比','行业热点','故事复盘','其他']` + existing saved categories for `pid` (deduped).
   - In `/videos/category`: if `is_auto_profile(db, pid)`, allow `available_categories(db, pid)` + `''` (so `test_studio_live.py` passing `'bad'` still raises `ValueError`); for non-auto profiles, allow `''`, any item in `available_categories`, or any clean custom category string `<= 30` chars (rejecting control chars or `'bad'`? Wait: allow clean Chinese/text `<= 30` chars, or accept `custom: true` or any non-ASCII/multi-word valid label). Include `available_categories` in `all_data()` and `research` payload.

### 5. Full Analytics Engine (`runtime/dy_worker.py`, `runtime/monitor.py`, new `runtime/studio_analytics.py`, `runtime/studio_api.py`)
1. `runtime/dy_worker.py` `creator_profile()`: extract `'followers': counter(user.get('follower_count') or user.get('mplatform_followers_count'))` and `'signature': str(user.get('signature') or '').strip()[:300]`.
2. `runtime/monitor.py`:
   - In `init_schema(db)`: add columns `followers integer` and `signature text not null default ''` to `monitored_creators` via `pragma table_info`.
   - Auto-backfill `monitored_creators.followers` from `max(v.followers)` for tracked videos (where `v.followers > 0` and `monitored_creators.followers is null`) inside `creators(db, pid)` or `init_schema(db)`.
   - Save `followers` and `signature` in `scan_creator` / `latest.accept_many` when `profile` contains them.
   - Implement `delete_creator(db, ident, pid)`: verifies ownership, deletes from `monitored_portraits`, `latest_creator_slots`, `monitored_videos`, `monitored_creators`, commits.
3. Create `runtime/studio_analytics.py` and wire into `GET /api/studio/research?range=0|7|30|60` (preserving existing keys `accounts`, `videos`, `comparisons`, `job`, `run`, plus new keys):
   - **Account Metrics (`accounts`)**:
     - `fans`: `monitored_creators.followers` (fallback `max(v.followers)` > 0 else `None`).
     - `signature`: `monitored_creators.signature`.
     - `median_likes`: median of `likes` across creator's videos when `>= 3` videos have integer `likes >= 0` (else `None`), plus `avg_likes` when `>= 1` video.
     - `viral_threshold`: `round(median_likes * 2.0, 1)` when `median_likes` exists.
     - `viral_count`, `viral_rate` (`round(viral_count / len * 100, 1)` when `>= 3` samples, else `None`), `high_count` (`>= 1.5x`).
     - `weekly_freq`: computed from `published_epoch` span (`count / max(1.0, (max_ep - min_ep) / (7 * 86400))`) when `>= 2` videos with valid dates, rounded to 1 decimal.
     - `works_in_range`: count of creator's videos matching `range_days`.
     - `creator_videos`: list of creator's videos sorted newest-first, each with `id`, `title`, `pub`, `published_epoch`, `dur`, `play`, `like`, `cmt`, `fav`, `shares`, `finish_rate`, `ratio` (likes / creator `median_likes`, rounded 2 decimals), `category` (manual or rule-inferred `inferred_category`), `category_source` (`'manual'` or `'auto'`), `title_pattern`, `has_transcript`, `has_report`, `sample_count`, `hook`, `report`, `car_comments`, `comment_insights`, `transcript`, `idea_checks`, `url`, `source_note`.
   - **Per-Creator Deep Report (`creator_reports`: dict keyed by `creator_id`)**:
     - `period_compare`: compares latest (or selected) video vs previous video (`prev_video`) and creator `median_likes` (`likes_diff_pct`, `comments_diff_pct`, `duration_diff_s`, `prev_title`, `prev_hook`, `curr_hook`).
     - `top_videos`: top 10 videos of this creator sorted by `(ratio or 0, likes or 0)` descending.
     - `audience_portrait`: aggregates all comment samples across this creator's videos (`total_samples`, `intent_breakdown`, `top_facets`, `top_quotes`).
     - `category_stats`: groups all videos of this creator by effective category (`count`, `avg_likes`, `max_ratio`, `best_title`).
     - `high_low_pair`: when `>= 2` videos exist, pairs highest-performing (`high`) and lowest-performing (`low`) video with metric ratios, title length/question/number/tag-only comparison, duration difference, opening hooks, and factual difference bullets.
     - `rhythm_trends`: monthly counts & avg likes (`by_month`), weekday counts (`by_weekday`), and time-of-day bucket counts (`by_hour_bucket`: 早06-11 / 午11-14 / 下午14-18 / 晚18-23 / 深夜23-06 in CST).
   - **Cross-Account Summary (`summary_analytics`)** aggregated over enabled creators' videos matching `range_days`:
     - `overview`: `creator_count`, `video_count`, `comment_count`, `overall_median_likes`, `viral_count`, `range_days`.
     - `likely_hit`: top performing works (`ratio >= 1.5` or top 25% when ratios exist, max 8) + observed common traits (`avg_title_len`, `question_ratio_pct`, `top_duration_bucket`, `top_categories`).
     - `likely_flop`: lowest performing works (`ratio <= 0.7` or bottom 25%, max 8) + observed traits (`tag_only_count`, `avg_title_len`, `short_or_sparse_traits`, explicit observation disclaimer).
     - `all_categories`: aggregated by effective category across enabled creators.
     - `title_patterns`: classifies titles into `疑问设问`, `数字量化`, `对比抉择`, `痛点避坑`, `常规/纯标签`, reporting `count`, `avg_likes`, `avg_ratio`, `examples`.
     - `duration_buckets`: `<60秒`, `1–3分钟`, `3–8分钟`, `8分钟+`, `未知`, reporting `count`, `avg_likes`, `avg_ratio`.
     - `topic_trends`: monthly aggregation (`month`, `count`, `avg_likes`, `top_keywords`).
     - `update_frequency`: per-creator `name`, `works`, `weekly_freq`, `avg_gap_days`, `latest_pub`.
     - `publish_timing`: `by_hour_bucket` and `by_weekday` with `count` and `avg_likes`.
     - `account_growth`: per-creator `id`, `name`, `fans`, `median_likes`, `like_fan_ratio_pct`, `viral_rate`, `position`, `works`.
   - Also include `'weekly_current': weekly.summary(db, pid, 'current')`, `'weekly_previous': weekly.summary(db, pid, 'previous')`, and `'available_categories': available_categories(db, pid)` in `/api/studio/research`.

### 6. Tests
- Keep all existing tests passing (if `test_studio_live.py` has snapshot-count assertions coupled to an old 4-video DB, check why and handle carefully or report honestly if pre-existing snapshot mismatch; do NOT relax real assertions).
- Update `test_today_recommendations.py` `test_07` only if needed? Wait: `test_07` builds a synthetic xlsx using `TzFilmDouyin/venv/bin/python` to feed `own_account.parse()` — that's fine for generating the fixture if that python exists, OR generate the fixture in `test_v211_features.py` with pure stdlib zipfile so tests have zero external dependency! Do not break `test_07`.
- Add comprehensive `tests/test_v211_features.py` testing:
  1. Pure stdlib `.xlsx` parser (valid rows, date serials, invalid header rejection, zip-size guard, zero external python subprocess calls).
  2. Non-automotive IP switching (e.g. `AI效率工具` profile): `track_hot` dynamic directions, no `NON_AUTO_EXCLUSIONS` rejection of `AI`/`手机`/`MacBook`, `car_comments` universal candidate & prompt support, `comment_insights` `intent_breakdown` + `facet_counts`, dynamic `available_categories`.
  3. `studio_analytics`: followers extraction & backfill, `median_likes`, `viral_rate`, `period_compare`, `high_low_pair`, `title_patterns`, `duration_buckets`, `publish_timing`, `range` filtering, and zero hallucinated metrics when data is absent.
  4. `DELETE /api/studio/accounts/<id>` & `POST /api/studio/home` `action='delete'`.
  5. `check_due_notifications` time check & same-day deduplication.
  6. `recommendations/regenerate` caching & `today_recommendations.build` integration.
  7. Static asset path traversal protection in `server.py`.

## Deliverable & Verification
When finished:
1. Run full unit tests: `/Users/m3air/.local/share/uv/python/cpython-3.12.15-macos-aarch64-none/bin/python3.12 -m unittest discover -s tests -v`.
2. Verify `git diff --name-only` only touches allowed backend/test/bundle files and never touches `runtime/ui/`.
3. Commit your changes in your child worktree branch and report exact files changed, branch/commit SHA, and exact test pass/fail output via `worker_done`.

Placement: this machine (local), the user named it.
