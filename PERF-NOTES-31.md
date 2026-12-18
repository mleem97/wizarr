# Performance notes for issue #31 – "App loads really slow after 2026.9.1"

Source: https://github.com/mleem97/wizarr/issues/31 (imported from
wizarrrr/wizarr#1476, author @NightHawkATL).

The reporter upgraded from 2026.9.0 to 2026.9.1 and the UI "came to a crawl":
the container took tens of minutes to be ready, the login screen loaded, but a
login took "quite a few minutes", and the UI stayed slow in 2026.10.0 and
2026.10.1 as well. Their deployment is TrueNAS + Dockhand.

## Root cause of the 2026.9.1 regression: session chmod retry

`uv.lock` between the two releases:

| release | cachelib |
| --- | --- |
| 2026.9.0 (`f74a56b47`) | 0.13.0 |
| 2026.9.1 (`f2272a16c`) | 0.17.0 (dependency bulk update `50291bdcf`) |

The current `dev` lock file still pins cachelib 0.17.0, so the problem is still
in the tree that this branch is based on.

Wizarr stores sessions as files on the data volume
(`RobustFileSystemCache` in `app/utils/session_cache.py`, configured in
`app/config.py`). In cachelib 0.13.0 `_run_safely()` retried a
`PermissionError` **only on Windows**; on Linux the error was raised at once.
cachelib 0.17.0 retries **on all platforms** with exponential backoff for up to
10 seconds:

```
while total_sleep_time < max_sleep_time:      # max_sleep_time = 10.0
    try:
        output = fn(*args, **kwargs)
    except PermissionError:
        sleep(wait_step)
        ...
```

The reporter's volume refuses `chmod` (`EPERM`), as their own 2026.9.0 log
shows repeatedly:

```
PermissionError: [Errno 1] Operation not permitted: '/data/database/sessions/<hash>'
  File ".../cachelib/file.py", line 268, in set
    self._run_safely(os.chmod, filename, self._mode)
```

Typical cause is an SMB/CIFS mount with `noperm`, or a bind mount whose
permissions are managed by the host. With cachelib 0.13 that cost one failed
syscall; with 0.17 it costs 10 seconds **per call**. Every request with a
non-empty session writes the session file and the count file
(`SESSION_REFRESH_EACH_REQUEST` is true by default), so each page or HTMX poll
paid the retry two times before the session was stored.

That explains every symptom:

- Login takes minutes: the login GET/POST, the redirect and the first admin
  page are several requests, each with a session write.
- The UI crawls: `admin/home.html` polls `/now-playing-cards` every 10 s,
  `/accepted-invites-card` every 30 s and `/server-health-card` every 45 s.
  With one gunicorn worker and four threads, a few 10–20 s requests occupy all
  threads.
- Nothing appears in the logs after 2026.9.1, because 0.17 swallows the
  `PermissionError` after the retry loop.

**Fix in this branch:** `RobustFileSystemCache._run_safely()` no longer
retries `os.chmod`. The file is created by `mkstemp` with mode 0600, so a
refused chmod cannot make it more readable. Other file operations keep the
retry, because the documented SMB/CIFS race is real for `os.replace`/`open`.
Test: `tests/test_session_cache.py::test_set_does_not_wait_for_a_chmod_that_the_filesystem_refuses`.

Measured on this machine with a chmod that always raises `EPERM`:

| code | one `set()` |
| --- | --- |
| cachelib 0.17 `FileSystemCache` | **16.4 s** |
| `RobustFileSystemCache` with this fix | **0.0001 s** |

So before the fix, every request with a non-empty session paid 16 seconds on
such a volume, and four gthreads were exhausted by four requests.

## Aggravating factor: one gthread worker instead of four processes

2026.9.1 also changed `gunicorn.conf.py` (commit `bbfb97d60`):

```diff
-workers = int(os.getenv("GUNICORN_WORKERS", "4"))
-worker_class = "sync"
+workers = int(os.getenv("GUNICORN_WORKERS", "1"))
+threads = int(os.getenv("GUNICORN_THREADS", "4"))
+worker_class = "gthread"
```

Four sync worker *processes* became one process with four threads. A blocking
request now stops a thread of the only worker instead of one of four
processes, and CPU-bound work (Jinja rendering) shares one GIL. In 2026.9.0
the four workers masked blocking calls; from 2026.9.1 on they were fatal.
`GUNICORN_WORKERS` can still be raised, but with file sessions and SQLite the
default stayed at one.

## Startup work that used to block the only worker

At 2026.9.1 `create_app()` still ran `scan_all_server_libraries()`
synchronously inside the app factory (`app/__init__.py` at `f2272a16c`), i.e.
in the gunicorn worker before it accepted requests. With a slow media server
and one worker, the app was unavailable until the scan finished; the four
workers of 2026.9.0 hid that. The startup log shows the step
("📚 Scanning media server libraries") but the scan was skipped only while the
entrypoint ran migrations (`FLASK_SKIP_SCHEDULER=true`).

Current `dev` already fixes this (commit `a79a2edad`, "perf: reduce database,
network and asset work across the app"): the scan runs in a daemon thread in
the elected background leader (`app/background.py:326-341`), and the
activity monitor/scheduler run in one process only.

## Evidence from the four attached logs

- `2026.9.0_logs.txt`: 64 `PermissionError` tracebacks from
  `cachelib/file.py` `os.chmod`, several per second. The app still answered
  because each failure was immediate.
- `2026.9.1_logs.txt`: normal startup (1.4 s), migrations ~20 s. No session
  warnings any more – cachelib 0.17 now retries them silently.
- `2026.10.0_logs.txt`: the container fails during `alembic upgrade`:
  `sqlite3.IntegrityError: FOREIGN KEY constraint failed` on
  `DROP TABLE media_server` (batch alter of `media_server`). Docker restarts
  the container, which looks like "the container never becomes ready".
- `2026.10.1_logs.txt`: migrations continue past that revision, gunicorn ready
  ~23 s after start. The startup itself is not slow in these logs, which
  points at request handling (the session writes), not at boot.

A smaller startup cost remains in `RobustFileSystemCache.__init__`:
`_cleanup_stale_files()` stats and reads the header of every session file when
the process starts (`app/utils/session_cache.py:234-272`). With the default
threshold of 10 000 files on network storage this adds time to each worker
start. It predates 2026.9.0 and is not the regression, but it is worth knowing
when the session directory is large.

## Request-path review of the current `dev`

Already addressed by `a79a2edad` (verified in this tree): eager loading and
pagination for the users/invitations tables, parallel now-playing/health
fetches with short timeouts and caches, pooled HTTP sessions, one background
leader, cached settings reads, static asset hashing/compression.

What is left, in priority order:

1. **Blocking media-server calls inside request handlers** (bounded by
   timeouts, but they occupy gthreads):
   - `/hx/users/sync` is fired automatically 2 s after the Users tab loads
     (`app/templates/admin/users.html:174`). It calls
     `sync_users()` (`app/services/media/service.py:968-1027`) in the request;
     the HTTP timeout is `(5, 60)` (`app/services/media/client_base.py:40`).
     After a restart, or 5 minutes after the last sync, the first visit blocks
     a thread for every server.
   - The Servers tab pings every server on load
     (`app/templates/settings/servers.html:58-61` → `ping_server`,
     `app/blueprints/media_servers/routes.py:373-389`), again with the 60 s
     read timeout.
   - `/cinema-posters` fetches posters from the media server in the request
     (`app/blueprints/public/routes.py:486-502`), cached 30 min in process
     memory only.
   - `/image-proxy` fetches each image synchronously (`timeout=(5, 15)`,
     `app/blueprints/public/routes.py:1009-1015`). A table with 20 images
     from an unreachable server is 20 blocking requests and can starve four
     threads.
2. **Two slow card endpoints run one after the other**:
   `/server-health-card` calls `get_all_server_health()` and then
   `get_now_playing_all_servers()` (`app/blueprints/admin/routes.py:1529-1531`).
   Each has a 15 s deadline, so a cold request can hold a thread ~30 s.
   Both values are cached (30 s / 12 s) and are also fetched by the other
   cards every 10/45 s.
3. **`/users/table` groups in Python**: it loads every matching user row
   (`User.id, identity_id, email, expires`) on each table render
   (`app/blueprints/admin/routes.py:588-631`), including every 300 ms search
   keystroke. Fine for thousands, linear for very large installs.
4. **N+1 in the REST API**: `GET /api/invitations` iterates all invitations and
   lazily loads `invitation.servers` and `db.session.get(MediaServer, ...)` per
   row (`app/blueprints/api/api_routes.py:663-700`).
5. **Small repeated work**:
   - The admin dashboard reads the manifest twice and the last-fetch key once
     per render (`app/blueprints/admin/routes.py:78-80` →
     `app/services/update_check.py:12-49`).
   - The invite creation POST loads all invitations into `invitations`, which
     the modal template never uses (`app/blueprints/admin/routes.py:226`).
   - The user modal runs one `Library` query per linked account
     (`app/blueprints/admin/routes.py:744-751`).
   - Each wizard step render loads the whole `Settings` table
     (`app/blueprints/wizard/routes.py:147-161`).

## Recommendations

- Ship the `_run_safely` chmod fix (done here) – it removes the 10 s penalty on
  every session write on such volumes.
- On slow or unreliable media servers, keep the network work out of request
  paths or make the auto-sync optional. At minimum, do not start the sync
  automatically on each Users visit.
- Parallelize the two card fetches in `/server-health-card`, or reuse the
  cached now-playing value that the 10 s poll already fills.
- If more request parallelism is needed, `GUNICORN_WORKERS` can be raised;
  SQLite writes serialize anyway, but CPU-bound template rendering would use
  the extra processes. Keep the background leader election in mind (one
  process runs the jobs).
- For very large user tables, group in SQL instead of loading every row into
  Python on each keystroke.
