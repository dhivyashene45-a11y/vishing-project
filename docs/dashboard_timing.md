# Dashboard speed: before and after (2026-12-10)

Measured with `backend/tests/perf/dashboard_timing.py`. It runs the real backend and the real PHP pages,
with the real Firestore client connected to the **Firestore emulator on this PC**, not to the live database.
The emulator holds synthetic data: 12 users sharing with the investigator (8 accepted, 2 pending,
1 declined, 1 no longer sharing), with 25 call logs each. Firebase Auth is a local table, so Auth time is
not included here, but every Auth round trip is still counted.

Each value is the median of 5 page views. "Cold" means the backend's dashboard cache was emptied first.
"Warm" means the cache was already filled. Each page records its own timing in its footer
(`templates/footer.php`), using the backend's `Server-Timing` header (`backend/app/core/timing.py`).

| Page | Page ms | Backend ms | Firestore ms (round trips) | Auth round trips |
|---|---|---|---|---|
| index.php [cold] | 872 → 222 | 835 → 200 | 753 (31) → 187 (21) | 11 → 1 |
| index.php [warm] | 92 → 36 | 58 → 27 | 23 (3) → 13 (3) | 0 → 0 |
| calls.php [cold] | 698 → 217 | 672 → 207 | 594 (31) → 195 (21) | 11 → 1 |
| calls.php [warm] | 76 → 42 | 46 → 18 | 19 (3) → 9 (3) | 0 → 0 |
| permissions.php [cold] | 588 → 202 | 580 → 188 | 521 (28) → 184 (18) | 11 → 1 |
| permissions.php [warm] | 13 → 7 | 6 → 4 | 0 (0) → 0 (0) | 0 → 0 |
| cases.php [cold] | 130 → 44 | 122 → 39 | 114 (17) → 36 (7) | 11 → 1 |
| cases.php [warm] | 121 → 44 | 114 → 41 | 106 (17) → 38 (7) | 11 → 1 |
| forensics.php (one call) [cold] | 171 → 84 | 161 → 75 | 147 (20) → 67 (10) | 11 → 1 |
| forensics.php (one call) [warm] | 162 → 90 | 152 → 85 | 138 (20) → 76 (10) | 11 → 1 |
| case.php (one case) [cold] | 673 → 428 | 655 → 411 | 576 (55) → 389 (35) | 22 → 2 |
| case.php (one case) [warm] | 188 → 122 | 171 → 103 | 138 (27) → 82 (17) | 11 → 1 |
| blocklist.php [cold] | 30 → 36 | 22 → 28 | 18 (4) → 24 (4) | 0 → 0 |
| blocklist.php [warm] | 38 → 33 | 30 → 26 | 25 (4) → 21 (4) | 0 → 0 |
| audit.php [cold] | 101 → 84 | 89 → 76 | 78 (4) → 66 (4) | 0 → 0 |
| audit.php [warm] | 126 → 78 | 106 → 66 | 90 (4) → 57 (4) | 0 → 0 |

PHP's own time was 4 to 25 ms before and 2 to 9 ms after. Almost all of a page's time is spent in the
backend, and almost all of the backend's time is spent waiting for Firestore.

**What was slow.** To build the list of sharing users, the backend did the following one user at a time:
it looked up the user's account in Firebase Auth, read their investigator decision, and then ran two
call-log queries for each accepted user. Access checks on call and case pages are not cached, on purpose,
so they repeated the per-user lookups on every view.

**What changed.**
- All accounts are fetched in one Auth call (`auth.get_users`).
- All decisions are read in one Firestore call (`get_all`).
- The call logs of all accepted users are read in parallel (8 threads).
- Access checks still read Firestore on every request. They now need about 3 round trips instead of 2 per user.
- The cache can live longer while the real-time listeners are running (see `DESIGN_CHANGE_VOIP.md`), so warm views are more common.

The blocklist and audit pages were not changed. Their differences come from run-to-run variation.

**Live system.** These numbers come from a local emulator. On the live system, every Firestore and Auth
round trip goes over the Internet to Google, so each round trip removed saves more time than it does here.
The round-trip counts above are the same on the live system. Each live dashboard page shows its own
measured times at the bottom right.
