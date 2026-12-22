# ONCA shell design system

Status: normative UI specification. `ui/theme.py` holds every color token,
`ui/stylesheet.py` turns them into one application-wide QSS sheet, and widgets
that paint themselves read the same tokens. Widget code must not introduce raw
colors.

## Visual direction

ONCA Midnight is a calm, content-first shell in deep blue-graphite. A soft
periwinkle accent marks focus, selection, and the jaguar identity without
tinting web content. Decorative planes and glow appear only on the new tab page.

The visual hierarchy is created with spacing, typography, and subtle surface
contrast. Web content remains the brightest and most important area.

## Color tokens

| Token | Midnight | Use |
|---|---:|---|
| `chrome` | `#11131c` | Title bar and tab strip |
| `toolbar` | `#181b26` | Address bar row, bookmarks bar |
| `bg` | `#141620` | Internal pages |
| `sidebar` | `#151720` | Settings navigation |
| `surface` | `#1b1d29` | Cards |
| `surface_raised` | `#222534` | Menus, popups |
| `surface_hover` | `#282b3b` | Pointer hover |
| `input` | `#12151e` | Address and search fields |
| `border`, `border_strong` | `#303342`, `#3b4053` | Dividers and outlines |
| `text_primary` | `#e8eaf3` | Primary content |
| `text_secondary` | `#b0b4c5` | Labels and icons |
| `text_muted` | `#8a90a3` | Metadata and placeholders |
| `accent`, `accent_dim` | theme color | Focus, selection and its background |
| `on_accent` | `#12141f` | Text on the accent color |
| `success`, `warning`, `danger` | `#8fd0b0`, `#e0c07a`, `#ee8a96` | Status |

Periwinkle is the default. Glacier, Mint, Silver, and the other dark themes share
these surfaces and change the accent; Graphite Light replaces the whole scale.
Every theme must keep 4.5:1 for text and 3:1 for the accent, which
`tests/test_ui_shell.py` checks.

## Typography

- UI family: `Inter`, then `Segoe UI`, then system sans-serif.
- Monospace: `Cascadia Code`, then `Consolas`, then system monospace.
- Base shell text: 13 px / 18 px line height.
- Compact metadata: 12 px / 16 px; never smaller in interactive controls.
- Page title: 29 px, semibold. New tab headline: 42–66 px, set by window width.
- Section title: 15 px / 22 px, semibold.
- Use sentence case. Avoid all caps except short technical badges.
- Do not encode state with weight alone.

## Geometry

The spacing scale is `4, 8, 12, 16, 24, 32` px. Controls are aligned to this
scale even when Qt platform metrics require a one-pixel optical adjustment.

| Element | Size |
|---|---:|
| Tab strip and title bar | 46 px high |
| Address bar row | 50 px high |
| Settings navigation | 284 px wide |
| Standard icon button | 32 × 32 px |
| Address field | 36 px high |
| New tab search field | 67 px high |
| Smallest window | 960 × 640 px |

Click targets are at least 32 × 32 px in the desktop shell and never smaller than
the visible glyph plus 8 px padding on every side.

## Elevation and borders

- Base shell surfaces are flat.
- One-pixel borders separate the toolbar, bookmarks bar, content, and side panel.
- Popovers use one border and a restrained shadow; nested shadows are forbidden.
- The selected tab uses a raised surface. A selected settings section uses the
  dim accent background and a 3 × 23 px accent bar.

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

Internal ONCA pages, including the new tab, are native widgets built from the
shared controls in `ui/controls.py` and rows in `ui/rows.py`.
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
