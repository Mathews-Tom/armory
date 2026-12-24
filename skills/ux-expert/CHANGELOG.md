# Changelog

## 1.1.1 — 2026-12-24

- Wait for transitions and animations to finish before measuring colors, so a half-faded state is not reported as a contrast failure.

## 1.1.0 — 2026-12-24

- Add a ninth audit dimension, Accessibility, Forms & Feedback, with a sourced rule reference.
- Report checks that need the rendered page as "Not checked" when only code was read, and never claim WCAG compliance.

## 1.0.1 — 2026-10-26

- Route throwaway switchable UI variant prototypes to `prototype` in the description.
