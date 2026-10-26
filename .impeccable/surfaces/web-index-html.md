---
version: 1
slug: "web-index-html"
primary_target: "web/index.html"
related_targets: ["web/app.css","web/app.js"]
---

# Surface brief: web/index.html (control screen)

Scope: the single control screen of Goodminton (web/index.html + web/app.css + web/app.js). Mode: Operate.
Audience: the owner, on a laptop at their desk. Job: log in, pick area, day, hours (in priority order), arm the schedule, watch it fire, read the outcome.
Constraints: backend API unchanged; static files served from /static; Vietnamese copy; secondary settings (court codes, open time, live token check) tucked under "Nâng cao".
Memorable moment: arming prints the queue ticket; at 08:30 the ticket is "called" and stamps its outcome.
Unresolved: none.

## Direction contract

THESIS: Arming the sniper is taking a number. A printed thermal queue ticket holds your place until 08:30 calls it. Refuses the category default: dark dashboard with neon accent and a raw console as hero.

OWN-WORLD: thermal-paper ground #F2F1EC, ink #16181B in three values, 1px hairline rules, radius ≤2px, no shadows. Kiosk blue #1D3F94 is the only action colour (top bar, primary button, selected cells). Call red #E5372A only for the countdown and failure; green #1E7A46 for token OK and success. Be Vietnam Pro for UI, Barlow Condensed for printed ticket figures, Roboto Mono only for log lines. Raises: action colour only on pressable things (warm-app); three ink values + hairlines (centre-rail); only the armed ticket carries full colour (Saville); days and hours as cells in one strict grid (doujin).

STORY: The owner sees at once whether they are logged in, what is selected, when it will fire and for which day; presses "Hẹn giờ đặt sân"; the ticket prints; they leave it; they come back to an unmistakable result.

FIRST VIEWPORT: 56px kiosk-blue bar (wordmark, location, live clock, token pill, log dot). Left column: "Lịch đặt sân" header, sections Đăng nhập / Khu sân / Ngày chơi (7 cells) / Giờ chơi (7 cells, #1 #2 tags) / Nâng cao (collapsed). Right 520px: printer slot + ticket with huge fire time, play date, area, hours, countdown in red, status; primary button under it. Full-width log strip below.

FORM: queue-number ticket kiosk (phiếu số thứ tự), my grounded list position 5, seed key 84c4c84a. Signature interaction: the ticket prints out of the slot (clip reveal downward) on arm, shows a draft state when unarmed, and stamps ĐÃ ĐẶT / KHÔNG ĐẶT ĐƯỢC on outcome.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
