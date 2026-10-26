# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Static HTML with separate CSS and JS files (vanilla, no build step), served by the FastAPI backend in `app/main.py` (`/` serves `web/index.html`, `/static` mounts `web/`). Backend API and WebSocket log are fixed; the UI consumes them.

## Users

One person: the owner of a Vinhomes Resident account at Vinhomes Smart City who plays badminton. Uses the tool on a laptop at their desk, typically setting it up the evening before or shortly before the 08:30 slot opening, then glancing at it while it waits and fires. Vietnamese-speaking; the UI is in Vietnamese.

## Product Purpose

Book a badminton court (utility 78) on the owner's own account the instant the next day's slots open, so the good time slots are not lost to faster manual bookers. Success: the owner logs in, picks the court area, the day and the hours they want, arms the tool, and later sees a clear "booked" or "failed, and why".

## Positioning

A personal "sniper": it measures the server clock offset, resolves live court availability at T-0, and fires a rate-limit-aware burst of booking requests at the opening moment. The official app requires a human to tap at 08:30; this does it on time, unattended.

## Operating Context

- Slots open daily at 08:30 (VN time) for the next day; booking at most 1 day ahead; 1 court per account per day.
- Booking endpoint budget: 3 POSTs per 60s; the tool caps at 3 per session.
- Flow: log in early (token lasts ~24h and is reused) → choose areas, date, hours in priority order → START arms a schedule that survives restarts → countdown → fire → result in the realtime log → STOP cancels.
- Known server outcomes in the log: success, 930 "hết chỗ", 1102 quota used, 1321 "thao tác bất thường", 1059 API not yet open.

## Capabilities and Constraints

- Endpoints: `GET/POST /api/config`, `POST /api/login`, `GET /api/token-status` (local JWT read, free), `POST /api/token-check` (real API call, costs a request), `POST /api/start`, `POST /api/stop`, `GET /api/status`, WebSocket `/ws` (plain-text log lines).
- Areas known in the UI: Tonkin, S1, S2, Masteri, MIK (substring match). Hours: 06:00, 08:00, 10:00, 14:00, 16:00, 18:00, 20:00 (2-hour slots).
- Owner's usual target: Tonkin (one court, VHSMC_CL06).
- Primary controls: login, area, date, hours. Secondary (kept but tucked away): preferred court codes, opening time, live token check.
- Password is stored encrypted locally; never displayed.

## Brand Commitments

Name: Goodminton. Vietnamese UI copy.

## Evidence on Hand

Real log history in `sniper_runs.log` (outcome vocabulary above). No users other than the owner; no claims to make.

## Product Principles

1. The four essentials (login, area, date, hours) are the whole first impression; everything else is secondary.
2. Always show the armed state truthfully: what will fire, when, for which day, and whether the token is valid.
3. Never spend a real API request without the owner asking for it.
4. The result of a run must be unmistakable at a glance, with the raw log available for detail.
