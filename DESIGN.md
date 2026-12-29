---
version: alpha
name: Home platform
description: The Raspberry Pi's own console — its services, journal, boots and health on one quiet screen.
colors:
  highlight: "#8bc136"
  on-highlight: "oklch(0.2 0 0)"
  primary: "#8bc136"
  on-primary: "oklch(0.2 0 0)"
  chart-2: "oklch(0.55 0.18 255)"
  chart-3: "oklch(0.65 0.16 55)"
  chart-4: "oklch(0.55 0.22 310)"
  chart-5: "oklch(0.6 0.1 200)"
  light:
    background: "oklch(1 0 0)"
    foreground: "oklch(0.145 0 0)"
    card: "oklch(1 0 0)"
    secondary: "oklch(0.96 0 0)"
    muted: "oklch(0.97 0 0)"
    muted-foreground: "oklch(0.5 0 0)"
    border: "oklch(0.92 0 0)"
    input: "oklch(0.88 0 0)"
    sidebar: "oklch(0.985 0 0)"
    destructive: "oklch(0.55 0.21 27)"
    level-error: "oklch(0.49 0.19 27)"
    level-warning: "oklch(0.49 0.11 60)"
    level-debug: "oklch(0.5 0 0)"
    row-error: "oklch(0.94 0.03 20)"
    row-warning: "oklch(0.96 0.06 95)"
    kind-action: "oklch(0.55 0.18 255)"
    kind-alert: "oklch(0.6 0.22 350)"
    kind-power: "oklch(0.55 0.22 300)"
  dark:
    background: "oklch(0.145 0 0)"
    foreground: "oklch(0.985 0 0)"
    card: "oklch(0.195 0 0)"
    secondary: "oklch(0.269 0 0)"
    muted: "oklch(0.25 0 0)"
    muted-foreground: "oklch(0.72 0 0)"
    border: "oklch(1 0 0 / 10%)"
    input: "oklch(1 0 0 / 15%)"
    sidebar: "oklch(0.18 0 0)"
    destructive: "oklch(0.7 0.18 25)"
    level-error: "oklch(0.72 0.17 25)"
    level-warning: "oklch(0.84 0.15 80)"
    level-debug: "oklch(0.72 0 0)"
    row-error: "oklch(0.26 0.06 22)"
    row-warning: "oklch(0.27 0.05 85)"
    kind-action: "oklch(0.72 0.145 255)"
    kind-alert: "oklch(0.72 0.19 350)"
    kind-power: "oklch(0.72 0.17 300)"
typography:
  page-title:
    fontFamily: "system-ui, sans-serif"
    fontSize: 1.5rem
    fontWeight: 600
    lineHeight: 1.33
  section-title:
    fontFamily: "system-ui, sans-serif"
    fontSize: 1.125rem
    fontWeight: 600
    lineHeight: 1.55
  metric:
    fontFamily: "system-ui, sans-serif"
    fontSize: 1.5rem
    fontWeight: 600
    lineHeight: 1.33
    fontFeature: '"tnum"'
  body:
    fontFamily: "system-ui, sans-serif"
    fontSize: 0.875rem
    fontWeight: 400
    lineHeight: 1.43
  label:
    fontFamily: "system-ui, sans-serif"
    fontSize: 0.875rem
    fontWeight: 500
    lineHeight: 1.43
  caption:
    fontFamily: "system-ui, sans-serif"
    fontSize: 0.75rem
    fontWeight: 400
    lineHeight: 1.33
rounded:
  sm: 0.375rem
  md: 0.5rem
  lg: 0.625rem
  xl: 0.875rem
  full: 9999px
spacing:
  xs: 0.25rem
  sm: 0.5rem
  md: 0.75rem
  lg: 1rem
  xl: 1.5rem
  2xl: 2rem
  header: 3rem
  sidebar: 16rem
motion:
  state-change:
    duration: 150ms
    delay: 0ms
    timingFunction: cubic-bezier(0.4, 0, 0.2, 1)
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.on-primary}"
    typography: "{typography.label}"
    rounded: "{rounded.md}"
    height: 2.25rem
    padding: 0 0.625rem
  input:
    rounded: "{rounded.md}"
    height: 2.25rem
    padding: 0.25rem 0.625rem
  card:
    rounded: "{rounded.xl}"
    padding: 1.5rem
  card-sm:
    rounded: "{rounded.xl}"
    padding: 1rem
  badge:
    typography: "{typography.caption}"
    rounded: "{rounded.full}"
    height: 1.25rem
    padding: 0.125rem 0.5rem
  nav-item-active:
    backgroundColor: "{colors.highlight}"
    textColor: "{colors.on-highlight}"
---

# Design System: Home platform

## Overview

**Creative North Star: "The Instrument Panel"**

The platform UI is the operator's own console for one Raspberry Pi: whether every unit
is up, what the journal said, how the last boot ended, and how the hardware is holding.
Its one reader knows the system and comes to it to check, scan and act, often from a
phone, so it reads like a well-labelled instrument panel, not a product page. Neutral
surfaces carry the data, and colour is spent only where it carries a state.

The system is shadcn-svelte's `vega` style on its `neutral` base, kept close to stock,
with one lime highlight for where the reader is and what the primary action is. It
follows the OS between light and dark, uses the device's own `system-ui` face with no web
font, and is built to look current rather than to be noticed. It refuses the AI-dashboard
defaults: no gradient hero, no glass, no decorative charts, no metric tiles that say
nothing.

**Key Characteristics:**

- Neutral greys with a single lime highlight; meaning colours only for a state.
- Dense, scannable data: tabular numerals, short labels, the journal as a grid.
- Light and dark follow `prefers-color-scheme`, with no toggle.
- System type, sentence case, no ornament.

## Colors

A grey scale carries every surface, and the few hues each mean one thing.

### Primary

- **Signal Lime** (#8bc136): the active navigation item, the primary button, a boot
  boundary in the journal and the first chart series. Text on it is **Graphite**
  (oklch(0.2 0 0)), never white.

### Neutral

- **Paper / Night** (`background`): pure white in light, near-black (oklch(0.145 0 0))
  in dark.
- **Ink** (`foreground`): near-black in light, near-white in dark.
- **Card** and **Sidebar**: the sidebar one tonal step off the background in both
  schemes; a card a step lighter in dark, and in light the same white, set off by its
  ring.
- **Quiet Grey** (`muted-foreground`): timestamps, units, labels in a `dl`, empty states.
- **Hairline** (`border`, `input`): every rule and field edge; a translucent white in
  dark.

### Meaning

- **Level** (`level-error`, `level-warning`, `level-debug`): the journal's priority, as
  text colour, with `row-error` and `row-warning` as the row's tint.
- **Kind** (`kind-action`, `kind-alert`, `kind-power`): a journal record's source, as a
  3px inset marker on the row's left edge.
- **Destructive**: an action that removes or stops something, as a 10% tint with
  coloured text, never a solid red fill.
- **Charts** (`chart-2` to `chart-5`): further series after the lime one, each a hue of
  its own at matched lightness.

### Named Rules

**The One Lime Rule.** Lime marks where the reader is or the one action that moves
things forward; a screen with two lime buttons has one too many.

**The Hue Is a State Rule.** A hue appears only to carry a level, a kind, a series or a
destructive action; nothing is coloured to decorate.

## Typography

**All roles:** `system-ui, sans-serif`, the platform's own face, so the console reads as
part of the device and costs no download.

### Hierarchy

- **Page title** (600, 1.5rem): one `h1` per page, `text-balance`.
- **Section title** (600, 1.125rem): each `h2` over a group of cards or a table.
- **Metric** (600, 1.5rem, tabular numerals): a count in a summary card.
- **Body** (400, 0.875rem): every table cell, card body and description; inputs grow to
  1rem below the `md` breakpoint so a phone does not zoom.
- **Label** (500, 0.875rem): buttons, a unit's name, a field label.
- **Caption** (400, 0.75rem): badges, a unit's details, a service's last message.

**The Tabular Numbers Rule.** Every number that sits in a column or updates in place —
times, counts, readings — sets `tabular-nums`.

## Layout

A sidebar of 16rem (18rem as a sheet on a phone) holds the navigation; the content sits
right of it under a 3rem header with the sidebar trigger. A page is one column with 1rem
padding, 1.5rem from `md`, and its sections stack 2rem apart. Groups of cards use a
0.75rem gap, in one column on a phone, two from `sm` and three from `xl`. A definition
list pairs a muted term with its value in an `auto 1fr` grid.

The journal is the densest view: on a phone a record is time, level and unit on one line
with the message below it; from `md` it is four columns (23ch, 7ch, 16ch, the rest), and
the scroller keeps its place while records arrive.

## Elevation & Depth

Flat, with tonal layering. A card is the background tone a step lighter in dark, with a
1px ring at 10% of the foreground and at most `shadow-xs`; nothing floats higher except
the popover, the sheet and the toast, which take the library's own shadow. A row lifts on
hover by a 6% foreground wash, not a shadow.

## Shapes

Gently rounded from one base radius (0.625rem): inputs and buttons at `md` (0.5rem),
cards at `xl` (0.875rem), badges fully round. Borders are hairlines; no element carries a
thick or coloured border except a journal row's kind marker and boot line.

## Motion & Micro-interaction

Motion is feedback only. A button or input eases its colour and ring over the library's
default 150ms, a pressed button drops by 1px, and the sheet fades and slides in over
200ms by `tw-animate-css`. Nothing loops and nothing moves on load. A live update
replaces text in place, without a flash.

## Voice & Content Strategy

- **Tone of voice:** plain, exact and calm, as a log would say it; no exclamation marks.
- **Capitalization:** sentence case everywhere, headings, buttons and labels included.
- **Terminology:** the system's own words — unit, service, boot, journal, bus — and a
  unit's name exactly as systemd writes it, marked `translate="no"`.
- **Empty, loading and error states:** an empty state says what has not happened yet
  ("No service has reported its status yet."); loading is a skeleton of the final shape.
- **Numbers, dates and units:** tabular numerals; a journal timestamp as
  `YYYY-MM-DD HH:MM:SS.mmm` in 24 hours, every other moment and count in the reader's
  locale, and relative time where recency matters more than the moment.

## Components

The stock shadcn-svelte components under `frontend/src/lib/components/ui/`, used as they
come.

- **Buttons:** 2.25rem high, `md` radius, a `label` face. Primary is lime with graphite
  text, hover at 80%; outline, secondary and ghost stay neutral; destructive is a red
  tint. Focus is a 3px ring at half the ring colour; disabled is 50% opacity.
- **Inputs and selects:** 2.25rem high, `md` radius, a hairline `input` border; invalid
  turns the border and ring destructive.
- **Cards:** `xl` radius, 1.5rem padding, 1rem in the `sm` size the dashboard uses.
- **Badges:** 1.25rem high, fully round, caption face.
- **Navigation:** the sidebar's active item is lime with graphite text; the others are
  neutral and take the accent tone on hover.
- **Journal row (signature):** a grid of time, level, unit and message, the level's
  colour on its text and its tint on the row, a kind marker on the left edge, and a lime
  rule at a boot boundary.

## Do's and Don'ts

### Do:

- **Do** take every colour from a `layout.css` token, in both light and dark.
- **Do** keep lime for the active item and the one primary action on a screen.
- **Do** set `tabular-nums` on every number in a column or a live value.
- **Do** keep text at WCAG AA against its surface in both schemes.

### Don't:

- **Don't** add a web font, a theme toggle or a `.dark` class; the OS decides.
- **Don't** use a gradient, glass, glow or a coloured card background; the sheet's
  stock overlay blur is the one exception.
- **Don't** colour a row, badge or icon unless it carries a level, kind or series.
- **Don't** put white text on lime.
