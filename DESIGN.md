---
name: Goodminton
description: A personal court-booking sniper whose control screen is a queue-number ticket kiosk.
colors:
  thermal-paper: "#F2F1EC"
  ticket-white: "#FFFFFF"
  ink: "#16181B"
  ink-mid: "#484C52"
  ink-faint: "#6B6D6B"
  hairline: "#D6D4CB"
  hairline-strong: "#BDBAAE"
  kiosk-blue: "#1D3F94"
  kiosk-blue-deep: "#16327A"
  kiosk-blue-pressed: "#0F2560"
  kiosk-blue-wash: "#E4E9F5"
  call-red: "#E5372A"
  call-red-ink: "#B8261B"
  booked-green: "#1E7A46"
  waiting-amber: "#A8640A"
typography:
  ticket-display:
    fontFamily: "'Barlow Condensed', 'Arial Narrow', sans-serif"
    fontSize: "132px"
    fontWeight: 600
    lineHeight: 0.82
    letterSpacing: "-0.015em"
    fontFeature: "tnum"
  ticket-countdown:
    fontFamily: "'Barlow Condensed', 'Arial Narrow', sans-serif"
    fontSize: "58px"
    fontWeight: 600
    lineHeight: 0.9
    letterSpacing: "0.005em"
    fontFeature: "tnum"
  ticket-figure:
    fontFamily: "'Barlow Condensed', 'Arial Narrow', sans-serif"
    fontSize: "23px"
    fontWeight: 600
    lineHeight: 1.05
    fontFeature: "tnum"
  ticket-row:
    fontFamily: "'Barlow Condensed', 'Arial Narrow', sans-serif"
    fontSize: "18px"
    fontWeight: 600
    lineHeight: 1.2
    fontFeature: "tnum"
  ticket-caption:
    fontFamily: "'Barlow Condensed', 'Arial Narrow', sans-serif"
    fontSize: "13px"
    fontWeight: 500
    lineHeight: 1.2
    letterSpacing: "0.12em"
  headline:
    fontFamily: "'Be Vietnam Pro', system-ui, sans-serif"
    fontSize: "21px"
    fontWeight: 600
    lineHeight: 1.2
    letterSpacing: "-0.01em"
  body:
    fontFamily: "'Be Vietnam Pro', system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.45
  body-small:
    fontFamily: "'Be Vietnam Pro', system-ui, sans-serif"
    fontSize: "12.5px"
    fontWeight: 400
    lineHeight: 1.45
  label:
    fontFamily: "'Be Vietnam Pro', system-ui, sans-serif"
    fontSize: "11px"
    fontWeight: 600
    lineHeight: 1.3
    letterSpacing: "0.12em"
  log:
    fontFamily: "'Roboto Mono', ui-monospace, monospace"
    fontSize: "12.5px"
    fontWeight: 400
    lineHeight: "21px"
    fontFeature: "tnum"
rounded:
  none: "0px"
  hair: "1px"
  sm: "2px"
spacing:
  xs: "6px"
  sm: "8px"
  md: "16px"
  lg: "24px"
  xl: "32px"
  gutter: "56px"
components:
  button-primary:
    backgroundColor: "{colors.kiosk-blue}"
    textColor: "{colors.ticket-white}"
    rounded: "{rounded.sm}"
    height: "52px"
  button-primary-hover:
    backgroundColor: "{colors.kiosk-blue-deep}"
  button-primary-active:
    backgroundColor: "{colors.kiosk-blue-pressed}"
  button-primary-disabled:
    backgroundColor: "{colors.hairline}"
    textColor: "{colors.ink-mid}"
  button-secondary:
    backgroundColor: "transparent"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    padding: "0 20px"
    height: "46px"
  button-secondary-hover:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.thermal-paper}"
  chip:
    backgroundColor: "{colors.ticket-white}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    padding: "0 18px"
    height: "38px"
  chip-selected:
    backgroundColor: "{colors.kiosk-blue}"
    textColor: "{colors.ticket-white}"
  grid-cell:
    backgroundColor: "{colors.ticket-white}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    padding: "0 10px 10px"
    height: "70px"
  grid-cell-selected:
    backgroundColor: "{colors.kiosk-blue}"
    textColor: "{colors.ticket-white}"
  grid-cell-unavailable:
    backgroundColor: "transparent"
    textColor: "{colors.ink-faint}"
  input-field:
    backgroundColor: "{colors.ticket-white}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    padding: "19px 12px 5px"
    height: "46px"
  kiosk-bar:
    backgroundColor: "{colors.kiosk-blue}"
    textColor: "{colors.ticket-white}"
    padding: "0 32px"
    height: "56px"
  status-pill:
    backgroundColor: "{colors.thermal-paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    padding: "0 12px"
    height: "30px"
  ticket:
    backgroundColor: "{colors.ticket-white}"
    textColor: "{colors.ink}"
    typography: "{typography.ticket-row}"
    rounded: "{rounded.none}"
    padding: "18px 24px"
---

# Design System: Goodminton

## Overview

**Creative North Star: "The Queue Ticket Kiosk"**

Arming the booking sniper is taking a number. The screen is a service-counter kiosk printed on thermal paper: a kiosk-blue header bar, a form of hairline-ruled sections on the left, and on the right a printer slot from which a white queue ticket (phiếu số thứ tự) emerges with a huge fire time, the booking details, a countdown, and a status. When the moment arrives the ticket is "called", and on the outcome it is stamped like a rubber-stamped receipt.

The world is paper, ink and one action colour. Three ink values and 1px hairlines do almost all structural work; corners stay at 2px or square; there is no elevation. Kiosk blue marks only what can be pressed or what is selected. Call red and booked green are reserved for the ticket's time-critical and outcome states, so colour arriving on the ticket means something has changed. Density is that of a working desk tool: compact 12.5–14px UI text, figures set big only on the ticket.

This system refuses the category default of a dark dashboard with neon accents and a raw console as the hero. The log is present, but as a quiet monospaced strip below the work, never the focal point.

**Key Characteristics:**
- Thermal-paper ground, white ticket and fields, ink in three values.
- 1px hairline rules for structure; dashed rules mean "not yet" or "unavailable".
- Kiosk blue is the single action and selection colour.
- Condensed printed figures (Barlow Condensed) on the ticket and in grid cells; Be Vietnam Pro for every UI word.
- Flat: no elevation shadows anywhere.
- The ticket prints, waits, gets called, and is stamped; state is told through the ticket.

## Colors

A warm-paper, ink-on-thermal palette with one institutional blue for action and two signal colours held back for the ticket.

### Primary
- **Kiosk Blue** (kiosk-blue): the top bar, the primary button, and selected chips and grid cells. Nothing that is not pressable or selected wears it.
- **Kiosk Blue Deep** (kiosk-blue-deep): hover on blue surfaces (primary button, selected chip/cell).
- **Kiosk Blue Pressed** (kiosk-blue-pressed): active/pressed primary button.
- **Kiosk Blue Wash** (kiosk-blue-wash): background of priority/day tags on unselected cells, so the tag stays legible as blue-on-wash.

### Secondary
- **Call Red** (call-red): the armed and firing countdown figure, the fire time while firing, and the armed status dot. The ticket's "your number is being called" colour.
- **Call Red Ink** (call-red-ink): failure in small text: failed status, failure stamp, error lines in status rows and the log.

### Tertiary
- **Booked Green** (booked-green): token OK, success status, the success stamp and success log lines.
- **Waiting Amber** (waiting-amber): the "pending/checking" dot in status pills only.

### Neutral
- **Thermal Paper** (thermal-paper): page ground, and the inverse text on ink-filled hover.
- **Ticket White** (ticket-white): the printed ticket, inputs, chips, cells, and the log panel.
- **Ink** (ink): primary text, section header rule, secondary button stroke, printer slot.
- **Ink Mid** (ink-mid): secondary text, field labels, ticket captions and notes.
- **Ink Faint** (ink-faint): placeholders, timestamps, the draft fire time, unavailable cells, idle dots.
- **Hairline** (hairline): section dividers, field/chip/cell strokes, disabled primary fill.
- **Hairline Strong** (hairline-strong): hover stroke on fields, dashed draft and unavailable outlines, disabled secondary stroke.

### Named Rules
**The One Action Colour Rule.** Kiosk blue appears only on the bar, on things you can press, and on what is selected. Informational emphasis uses ink weight, never blue.

**The Called Ticket Rule.** Red and green belong to the ticket's state and to outcome text. The form on the left stays ink and blue; colour arriving on the ticket is the signal.

**The Figure-Size Red Rule.** Call red (#E5372A) is legible only at figure size (18px+ bold). Any small red text uses call-red-ink.

## Typography

**Display Font:** Barlow Condensed (with Arial Narrow, sans-serif)
**Body Font:** Be Vietnam Pro (with system-ui, sans-serif)
**Label/Mono Font:** Roboto Mono (with ui-monospace), log lines only

**Character:** Be Vietnam Pro carries every UI word with full Vietnamese diacritic support; Barlow Condensed is the thermal printer, used for anything that reads as printed on the ticket or stamped as a number. All figures use tabular numerals.

### Hierarchy
- **Ticket Display** (600, 132px; 112px under 1180px; 88px under 640px; line-height 0.82): the fire time on the ticket. One per screen.
- **Ticket Countdown** (600, 58px; 48px on mobile; 0.9): the countdown, coloured by state.
- **Ticket Figure** (600, 23px, 1.05): the day/hour number inside grid cells.
- **Ticket Row** (600, 18px, 1.2): ticket detail values; ticket header at 700 16px with 0.14em tracking; captions at 500 12.5–13px, 0.12–0.14em tracking, uppercase.
- **Headline** (600, 21px, 1.2, -0.01em): the single page title over the ink rule.
- **Body** (400, 14px, 1.45): inputs, buttons (600), chips (500, 13.5px).
- **Body Small** (400, 12.5px): hints, status lines, bar text, pill text.
- **Label** (600, 11px, 0.12em, uppercase): form section legends and the log header, with an optional sentence-case 12px ink-mid gloss beneath.
- **Log** (400, 12.5px / 21px, Roboto Mono): log lines only.

### Named Rules
**The Printed Figures Rule.** Numbers that belong to the ticket or to a selectable time/day are set in Barlow Condensed with tabular numerals; UI prose never is.

**The Mono Is For Machines Rule.** Roboto Mono appears only on raw log lines.

## Layout

A two-column desk layout under a sticky 56px bar: a fluid work column of form sections and a fixed ticket column (520px; 440px under 1180px), separated by a 56px gutter (36px under 1180px), max width 1440px, page padding 26px top and 32px sides. The ticket column is sticky (top 82px). The log spans both columns beneath.

Each form section is a two-column grid: a 150px legend column and a fluid control column, 24px gap, 18px vertical padding, divided by hairlines. Days and hours are cells in one strict 7-column grid with 6px gaps; chips wrap with 6px gaps. Advanced settings live in a collapsed disclosure indented to the control column (174px).

Responsive: under 960px the layout becomes one column and the ticket centers at max 560px, non-sticky. Under 640px legends stack above controls, the login row stacks, the day/hour grid becomes 4 columns, the ticket's details wrap, actions stack, and the clock and log connection text hide.

Spacing rhythm: 6px inside grids, 8px between controls, 16px within groups, 24px between label and control, 32px page edge, 56px column gutter.

## Elevation & Depth

Flat. There are no elevation shadows anywhere; depth is conveyed by paper colour (white ticket and fields on thermal-paper ground), hairline strokes, and the printer-slot metaphor: a 12px ink bar the ticket appears to feed out of, with a saw-tooth torn bottom edge on the ticket. The only box-shadow in the system is the 1px inset stroke that thickens a focused input's border.

### Named Rules
**The Paper Not Shadow Rule.** Separate surfaces by paper tone and 1px rules, never by drop shadow.

## Shapes

Square-cornered and printed. Radius tops out at 2px (buttons, fields, chips, cells, pill, log panel, stamp) and 1px for small inline tags; the ticket itself has no radius. Status dots are the only circles (8px). Dashed 1px strokes mean "not yet printed" (draft ticket) or "not available" (unavailable cell); a 5px-dash rule (ink-faint) is the ticket's tear/cut line. The outcome stamp is a 3px double-ruled box rotated -6deg.

## Components

### Buttons
Blunt and printed: full-height, 2px corners, no shadow.
- **Shape:** near-square (2px).
- **Primary:** kiosk-blue fill, white 600 15.5px text, 52px tall, fills its row. Carries an inline kiosk key: a small 1px outlined Barlow Condensed tag (e.g. "LẤY SỐ") at 11px, 0.12em tracking.
- **Hover / Active:** deep blue, then pressed blue; 0.15s colour transition. Focus: 2px kiosk-blue outline, 2px offset (global).
- **Disabled:** hairline fill, ink-mid text.
- **Secondary:** transparent with 1px ink stroke, 600 14px, 46px tall (52px beside the primary). Hover inverts to ink fill with paper text; disabled softens stroke to hairline-strong.
- **Link:** small ink-mid text with a hairline-strong underline offset 3px; hover darkens text and underline.

### Chips
- **Style:** white, 1px hairline stroke, 38px tall, 500 13.5px.
- **State:** hover strokes ink-mid; selected (aria-pressed) fills kiosk blue with white text; selected hover goes deep blue.

### Grid Cells (signature)
Days and hours as one strict grid of 70px cells, content bottom-aligned: a small 11px label over (or under) a 23px Barlow Condensed figure. Selection mirrors chips. Unavailable cells go transparent with a dashed hairline-strong stroke and ink-faint text. A corner tag (Barlow Condensed 700 11px, 1px radius) marks priority order (#1, #2) or "MAI": blue on wash when unselected, blue on white when selected.

### Cards / Containers
- **Corner Style:** 2px (log panel); sections themselves are open, divided by hairlines.
- **Background:** ticket white on thermal paper.
- **Shadow Strategy:** none (see Elevation & Depth).
- **Border:** 1px hairline.
- **Internal Padding:** 16px horizontal in the log; 38px header row with hairline underneath.

### Inputs / Fields
- **Style:** white, 1px hairline stroke, 2px radius, 46px tall, with the label set inside the field (11px ink-mid, top-left) and the value below it; tabular numerals.
- **Hover:** stroke to hairline-strong.
- **Focus:** stroke to kiosk blue plus a 1px inset blue stroke (2px total); no outer glow.
- **Disabled:** transparent background, ink-mid text.

### Navigation (Kiosk Bar)
A sticky 56px kiosk-blue bar: Barlow Condensed 700 25px wordmark, a location note behind a translucent white 1px divider, live clock in tabular Barlow Condensed, a paper-coloured status pill (2px radius, 8px state dot: green ok, red bad, amber waiting, faint idle), and a live-connection dot. Location and clock drop away as width shrinks.

### Queue Ticket (signature)
The ticket is the system's state display. It hangs under a 12px ink printer slot, white, no radius, 18px 24px padding, with a saw-tooth torn bottom edge (16px teeth). Sections are separated by dashed cut lines.
- **Draft:** not yet printed; transparent with a dashed hairline-strong outline and no torn edge, fire time in ink-faint.
- **Armed:** prints out of the slot (clip reveal downward with a 40px drop, 1.1s, ease cubic-bezier(.16,1,.3,1)); countdown and status in call red.
- **Firing:** fire time also turns red; the status dot blinks in two steps (0.6s).
- **Success / Failed / Cancelled:** the countdown is replaced by a rotated double-ruled stamp (green, red-ink, or ink-mid) that lands with a 0.28s scale-in.
All motion collapses under prefers-reduced-motion.

## Do's and Don'ts

### Do:
- **Do** keep kiosk blue (#1D3F94) to the bar, pressable controls, and selected states.
- **Do** separate surfaces with 1px hairlines (#D6D4CB) and paper tone; keep corners at 2px or less.
- **Do** set ticket numbers and time/day figures in Barlow Condensed with tabular numerals.
- **Do** express run state on the ticket (draft dashed, armed red countdown, outcome stamp) rather than with banners or toasts.
- **Do** use call-red-ink (#B8261B) for any red text smaller than 18px bold.
- **Do** use dashed strokes to mean "not yet" or "not available", and nothing else.

### Don't:
- **Don't** build a dark dashboard with neon accents or make the raw console the hero.
- **Don't** add drop shadows or elevation; the only shadow is the 1px inset focus stroke.
- **Don't** use blue for emphasis on non-interactive content.
- **Don't** put red or green on the form column except in status lines that report a result.
- **Don't** use Roboto Mono outside log lines, or Barlow Condensed for UI prose.
