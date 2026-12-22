# CLOAK design tokens

> Since the theme work, these are the values of the default **Cloak** theme. All 35
> themes and the 9 widget styles live in `services/cloak/data/themes.json`; the shell
> applies them through `Theme.apply()`.


Source of truth in code: `shell/design/Theme.qml`. Change both together.

| Token | Value | Use |
| --- | --- | --- |
| background | #0B0B0C | Screen background (not pure black: avoids IPS smearing) |
| card | #151517 | Cards, sheets, dock |
| raised | #1E1E21 | Controls, selected rows, user chat bubbles |
| pressed | #26262A | Touch feedback |
| divider | #2A2A2E | Lines, slider tracks, off toggles |
| textPrimary | #EDEDEF | Main text |
| textSecondary | #A1A1A6 | Supporting text |
| textMuted | #6B6B70 | Placeholders, attribution |
| accent | #C9CACE | The single accent (silver): primary buttons, selection |
| good / warning / critical | #6FBF8E / #D9B45A / #E0705F | Status only |

Type: Inter; sizes 96 display (clock), 48 hero, 28 title, 20 heading, 16 body, 13 small,
tabular figures everywhere. Spacing on a 4-point grid (4, 8, 12, 16, 24, 32, 48).
Card radius 20, control radius 12. Touch targets at least 48 px. Motion: 150 ms taps,
250 ms panels, ease-out; zero when "Reduce motion" is on. No glows, gradients or shadows.

Components (`shell/design/`): CText, Icon, Card, CButton (primary, secondary, quiet,
danger), IconButton, Toggle, CSlider, Field, ListRow, Sheet, Toast, PinPad.
Icons (`shell/icons/`) are original 24-px line drawings, 1.6 stroke.
