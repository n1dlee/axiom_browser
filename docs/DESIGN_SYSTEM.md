# ONCA shell design system

Status: normative UI specification. The current QSS should migrate to these
semantic tokens incrementally; widget code must not introduce new raw colors.

## Visual direction

ONCA uses a calm, content-first graphite shell. Deep oxblood communicates focus,
selection, and the jaguar identity without tinting browsing content. Sparse curved
contours are permitted only on browser chrome and native internal surfaces.

The visual hierarchy is created with spacing, typography, and subtle surface
contrast. Web content remains the brightest and most important area.

## Semantic color tokens

| Token | Default | Use |
|---|---:|---|
| `color.canvas` | `#0C0C0E` | Window background |
| `color.surface` | `#121214` | Toolbars and panels |
| `color.surface.raised` | `#19191C` | Menus, active tab, cards |
| `color.surface.hover` | `#222226` | Pointer hover |
| `color.border` | `#303035` | Structural dividers |
| `color.border.subtle` | `#242428` | Low-emphasis separators |
| `color.text.primary` | `#F4F1EE` | Primary content |
| `color.text.secondary` | `#B8B3AF` | Labels and metadata |
| `color.text.muted` | `#85807D` | Disabled and tertiary text |
| `color.accent` | `#8F2029` | Focus and primary selection |
| `color.accent.hover` | `#B53A43` | Accent hover |
| `color.accent.subtle` | `#29171A` | Selected background |
| `color.success` | `#43C59E` | Completed and protected |
| `color.warning` | `#E6B45D` | Recoverable warning |
| `color.danger` | `#F06B7A` | Destructive action and error |

Themes may override semantic values but must preserve meaning and contrast. A
secondary accent cannot replace the focus color in only part of the shell.

## Typography

- UI family: `Segoe UI Variable`, then `Segoe UI`, then system sans-serif.
- Monospace: `Cascadia Code`, then `Consolas`, then system monospace.
- Base shell text: 13 px / 18 px line height.
- Compact metadata: 12 px / 16 px; never smaller in interactive controls.
- Page title: 20 px / 28 px, semibold.
- Section title: 15 px / 22 px, semibold.
- Use sentence case. Avoid all caps except short technical badges.
- Do not encode state with weight alone.

## Geometry

The spacing scale is `4, 8, 12, 16, 24, 32` px. Controls are aligned to this
scale even when Qt platform metrics require a one-pixel optical adjustment.

| Element | Size |
|---|---:|
| Tab strip | 40 px high |
| Command bar row | 48 px high |
| Workspace rail | 48 px wide |
| Standard icon button | 32 × 32 px |
| Primary field | 36 px high |
| Context panel | 320 px default width |
| Corner radius, control | 8 px |
| Corner radius, panel/card | 10 px |

Click targets are at least 32 × 32 px in the desktop shell and never smaller than
the visible glyph plus 8 px padding on every side.

## Elevation and borders

- Base shell surfaces are flat.
- One-pixel borders separate the rail, toolbar, content, and side panel.
- Popovers use one border and a restrained shadow; nested shadows are forbidden.
- Selected tabs use a raised surface and a 2 px accent indicator. Do not combine
  this with a glow, heavy border, and bold text simultaneously.

## Iconography

- Use one vector icon family with a 1.5 px optical stroke at 16 or 18 px.
- Provide explicit normal, hover, disabled, and destructive colors via tokens.
- Emoji and arbitrary Unicode glyphs are not production icons.
- Icon-only controls always have an accessible name and tooltip.
- Badges are supplemental; the underlying state must also be announced to
  assistive technology.

## Component states

Every interactive component implements:

`default → hover → pressed → focused → disabled`

Selection, loading, success, warning, and error are orthogonal states. Focus uses
a 2 px accent outline with at least 2 px visual separation from the control edge.
Keyboard focus is never removed because a mouse hover style looks cleaner.

## Motion

- Hover/focus color transitions: 100–140 ms.
- Panel open/close: 160–200 ms.
- No continuous decorative animation in the browser shell.
- Loading indicators stop when the operation completes or fails.
- Reduced-motion mode disables panel translation and nonessential interpolation.

Qt widgets that cannot animate without layout instability should change state
immediately. Responsiveness is more important than transition fidelity.

## Accessibility and input

- Target WCAG 2.2 AA: 4.5:1 for normal text and 3:1 for large text and essential
  component boundaries.
- Color never carries status alone; pair it with an icon, label, or shape.
- Tab order follows visual order and does not enter hidden panels.
- Escape closes the topmost transient surface. Enter activates the focused primary
  action. Space toggles focused toggle buttons.
- Tooltips do not contain essential information unavailable elsewhere.
- Zoom at 125%, 150%, and 200% must not clip labels or hide primary actions.

## Native and web surfaces

Special ONCA pages and the HTML new-tab page share exported token values, spacing,
and component naming with QSS. They do not duplicate independent color systems.
Native controls own window-level navigation and permissions; web surfaces own page
content. Extension surfaces inherit host tokens and may not override global QSS.

## Review checklist

- No raw color or font constant was added outside the token module.
- No production button uses an emoji or font-dependent glyph as its icon.
- All controls expose accessible names and tooltips where needed.
- Hover, pressed, focus, disabled, loading, and error states were exercised.
- The feature works at supported DPI scales and with reduced motion.
- Empty, long-text, offline, permission-denied, and malformed-data states exist.
- The feature has a keyboard path and does not trap focus.
