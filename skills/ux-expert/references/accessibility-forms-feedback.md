# Accessibility, Forms & Feedback — Rule Reference

Rules for audit dimension 2.9 in `audit-methodology.md`. They cover web interfaces; native iOS and Android apps follow their platform's own guidelines.

Contents: [How to use these rules](#how-to-use-these-rules) · [Names and structure](#names-and-structure) · [Keyboard and focus](#keyboard-and-focus) · [Seeing, pointing and motion](#seeing-pointing-and-motion) · [Forms](#forms) · [Feedback and recovery](#feedback-and-recovery) · [Where sources disagree](#where-sources-disagree)

## How to use these rules

**Source.** A number such as `1.4.3 AA` is a WCAG 2.2 success criterion and its level. Everything else is design guidance: cite it as a recommendation, never as a WCAG failure. Where a rule lists both, only the part the criterion covers is a WCAG matter. The rules are shortened, so open the linked page and check its exceptions before reporting a WCAG failure.

**Evidence.** Each rule names where its proof comes from:

- **Code**: reading the components is enough.
- **Page**: needs the rendered page, a keyboard or a measurement. Without one, list the rule under "Not checked" with what would settle it. Do not guess a contrast ratio or a target size. Let transitions and animations finish before measuring, because a color read partway through a hover, press or theme change can look like a contrast failure. If a measured color does not match the stylesheet value, measure again. For an animation that never ends, pause it and measure at its lowest-contrast point, or list the rule under "Not checked".
- **Both**: code can prove a failure, but only the page can prove a pass. If you read only the code and found no failure, list the rule under "Not checked" too.

**Severity.** Rate the effect on the user's task, not the WCAG level. A Level A gap on a decorative icon can be Minor; a Level AA gap that hides the only submit error can be Critical.

**Claims.** This is a design review of selected rules. It cannot establish WCAG conformance, so never report a page as compliant or accessible on the strength of it.

## Names and structure

| ID | Rule | Evidence | Source |
|---|---|---|---|
| N1 | Every control exposes a name, a role and its current state. Icon-only buttons and custom widgets are the usual gaps. | Code | [4.1.2 A](https://www.w3.org/WAI/WCAG22/Understanding/name-role-value.html) |
| N2 | A control's accessible name contains its visible label, so voice users can say what they see. | Code | [2.5.3 A](https://www.w3.org/WAI/WCAG22/Understanding/label-in-name.html) |
| N3 | Charts, icons and images that carry meaning have a text equivalent; decorative ones are hidden from assistive technology. | Code | [1.1.1 A](https://www.w3.org/WAI/WCAG22/Understanding/non-text-content.html) |
| N4 | Headings, lists, table headers and field groups use real markup, not just styling. | Code | [1.3.1 A](https://www.w3.org/WAI/WCAG22/Understanding/info-and-relationships.html) |
| N5 | The page title, headings and labels say what they are for. | Code | [2.4.2 A](https://www.w3.org/WAI/WCAG22/Understanding/page-titled.html), [2.4.6 AA](https://www.w3.org/WAI/WCAG22/Understanding/headings-and-labels.html) |

## Keyboard and focus

| ID | Rule | Evidence | Source |
|---|---|---|---|
| K1 | Every action works from the keyboard, including row actions, menus and anything shown on hover. Input that depends on the path of a movement, such as freehand drawing, is exempt. | Both | [2.1.1 A](https://www.w3.org/WAI/WCAG22/Understanding/keyboard.html) |
| K2 | The user can always leave a component with the keyboard. A modal counts as leavable because it can be closed. | Both | [2.1.2 A](https://www.w3.org/WAI/WCAG22/Understanding/no-keyboard-trap.html) |
| K3 | Focus moves in an order that matches the meaning of the page. | Both | [2.4.3 A](https://www.w3.org/WAI/WCAG22/Understanding/focus-order.html) |
| K4 | The focused element is visibly marked. An outline removed without a replacement is a failure. | Both | [2.4.7 AA](https://www.w3.org/WAI/WCAG22/Understanding/focus-visible.html) |
| K5 | Sticky headers, footers and banners never completely cover the focused element. | Page | [2.4.11 AA](https://www.w3.org/WAI/WCAG22/Understanding/focus-not-obscured-minimum.html) |
| K6 | There is a way past blocks repeated on every page. Landmarks or section headings can meet this; a skip link is a recommendation because it also helps keyboard users without a screen reader. | Both | [2.4.1 A](https://www.w3.org/WAI/WCAG22/Understanding/bypass-blocks.html) |
| K7 | A modal takes focus when it opens, keeps Tab inside, closes on Escape, has a visible close or cancel button, and returns focus to whatever opened it. If that element is gone, focus goes to the next logical place. | Both | [ARIA APG: modal dialog](https://www.w3.org/WAI/ARIA/apg/patterns/dialog-modal/) |

## Seeing, pointing and motion

| ID | Rule | Evidence | Source |
|---|---|---|---|
| S1 | Text contrast is at least 4.5:1, or 3:1 for large text (24px, or about 18.7px bold). Inactive controls, logos and purely decorative text are exempt. | Page | [1.4.3 AA](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html) |
| S2 | Whatever visually identifies a control or its state, and the meaningful parts of charts, reach 3:1 against what is next to them. Disabled controls and unmodified browser defaults are exempt, and a control identified by its text or icon does not need a border. | Page | [1.4.11 AA](https://www.w3.org/WAI/WCAG22/Understanding/non-text-contrast.html) |
| S3 | Color is never the only signal. Pair it with text, an icon or a pattern. | Both | [1.4.1 A](https://www.w3.org/WAI/WCAG22/Understanding/use-of-color.html) |
| S4 | The page still works with text at 200%, and at 320 CSS pixels wide without scrolling in two directions. Data tables, maps and similar content may scroll sideways. | Page | [1.4.4 AA](https://www.w3.org/WAI/WCAG22/Understanding/resize-text.html), [1.4.10 AA](https://www.w3.org/WAI/WCAG22/Understanding/reflow.html) |
| S5 | Pointer targets are at least 24×24 CSS pixels, or meet an exception such as enough spacing or being a link in a sentence. | Page | [2.5.8 AA](https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum.html) |
| S6 | Anything done by dragging, such as reordering or resizing, can also be done with single clicks or taps. | Both | [2.5.7 AA](https://www.w3.org/WAI/WCAG22/Understanding/dragging-movements.html) |
| S7 | Tooltips and hover cards can be dismissed without moving the pointer, stay open while the pointer is over them, and do not time out. Browser-drawn `title` tooltips are exempt, and an input error or content that covers nothing need not be dismissible. | Both | [1.4.13 AA](https://www.w3.org/WAI/WCAG22/Understanding/content-on-hover-or-focus.html) |
| S8 | Carousels, tickers and live-updating panels that run beside other content can be paused, stopped or hidden. For live updates, a control over how often they refresh also counts. Movement that ends within five seconds, or that the activity cannot do without, is exempt. | Both | [2.2.2 A](https://www.w3.org/WAI/WCAG22/Understanding/pause-stop-hide.html) |
| S9 | Non-essential motion set off by an interaction can be turned off, normally through `prefers-reduced-motion`. | Code | [2.3.3 AAA](https://www.w3.org/WAI/WCAG22/Understanding/animation-from-interactions.html) |

## Forms

| ID | Rule | Evidence | Source |
|---|---|---|---|
| F1 | Every field has a label (3.3.2). The label stays visible once the field is filled, so placeholder text cannot stand in for it (GOV.UK). | Code | [3.3.2 A](https://www.w3.org/WAI/WCAG22/Understanding/labels-or-instructions.html), [GOV.UK: text input](https://design-system.service.gov.uk/components/text-input/) |
| F2 | Hints and errors are tied to their field in code, not just placed near it (1.3.1). Recommended technique: `aria-describedby` for the text, and `aria-invalid="true"` while the field is in error. | Code | [1.3.1 A](https://www.w3.org/WAI/WCAG22/Understanding/info-and-relationships.html), [technique ARIA21](https://www.w3.org/WAI/WCAG22/Techniques/aria/ARIA21) |
| F3 | No error appears before the user has finished answering. Check on submit by default; see [Where sources disagree](#where-sources-disagree). | Both | [GOV.UK: validation](https://design-system.service.gov.uk/patterns/validation/) |
| F4 | An error identifies the field, says what is wrong in text and, where known, how to fix it. "Invalid input" fails. | Code | [3.3.1 A](https://www.w3.org/WAI/WCAG22/Understanding/error-identification.html), [3.3.3 AA](https://www.w3.org/WAI/WCAG22/Understanding/error-suggestion.html) |
| F5 | After a failed submit, an error summary at the top takes focus and links to each problem, using the same words as the message beside the field. | Both | [GOV.UK: error summary](https://design-system.service.gov.uk/components/error-summary/) |
| F6 | A failed submit keeps every answer, valid or not. Passwords from a failed sign-in are the exception. | Both | [GOV.UK: error message](https://design-system.service.gov.uk/components/error-message/), [passwords](https://design-system.service.gov.uk/patterns/passwords/) |
| F7 | Submit stays enabled while the form is incomplete, so pressing it can explain what is missing. | Code | [GOV.UK: button](https://design-system.service.gov.uk/components/button/) |
| F8 | Once pressed, submit shows progress and a second press cannot create a duplicate. The server enforces this too. | Both | [GOV.UK: button](https://design-system.service.gov.uk/components/button/) |
| F9 | Harmless variation is accepted: spaces and hyphens in numbers and codes, accents and apostrophes in names. | Code | [GOV.UK: validation](https://design-system.service.gov.uk/patterns/validation/) |
| F10 | Fields about the user, such as name, email, phone and address, set the matching `autocomplete` value. | Code | [1.3.5 AA](https://www.w3.org/WAI/WCAG22/Understanding/identify-input-purpose.html) |
| F11 | Sign-in works with password managers and pasted passwords or codes. | Both | [3.3.8 AA](https://www.w3.org/WAI/WCAG22/Understanding/accessible-authentication-minimum.html) |
| F12 | When a process needs information the user already gave, it is filled in or offered for selection. Exempt: re-entry that is essential, needed for security, or replaces an answer that is no longer valid. | Both | [3.3.7 A](https://www.w3.org/WAI/WCAG22/Understanding/redundant-entry.html) |

## Feedback and recovery

| ID | Rule | Evidence | Source |
|---|---|---|---|
| R1 | Results that appear without a page load, such as "Saved" or "14 results", reach screen readers without moving focus. | Code | [4.1.3 AA](https://www.w3.org/WAI/WCAG22/Understanding/status-messages.html) |
| R2 | An error message does not hide itself on a timer, so a toast that closes itself is the wrong place for one. | Code | [ARIA APG: alert](https://www.w3.org/WAI/ARIA/apg/patterns/alert/) |
| R3 | Submissions that are legal, financial or that change or delete the user's stored data can be reversed, checked or confirmed. | Both | [3.3.4 AA](https://www.w3.org/WAI/WCAG22/Understanding/error-prevention-legal-financial-data.html) |
| R4 | Confirmation dialogs are kept for serious or irreversible actions, including discarding unsaved work, and name the item and the consequence. Routine actions get undo instead. | Both | [NN/g: confirmation dialogs](https://www.nngroup.com/articles/confirmation-dialog/) |
| R5 | A time limit can be turned off, set to at least ten times the default, or extended at least ten times. Extending takes one simple action, and the warning leaves at least 20 seconds for it. Exempt: limits over 20 hours, real-time events, and limits that are essential. | Both | [2.2.1 A](https://www.w3.org/WAI/WCAG22/Understanding/timing-adjustable.html) |
| R6 | Changing a field does not submit, navigate or move focus elsewhere unless the user was told first. | Both | [3.2.2 A](https://www.w3.org/WAI/WCAG22/Understanding/on-input.html) |

## Where sources disagree

- **Checking a field when the user leaves it (F3).** Many products do this. GOV.UK says not to, and to wait until the user submits or continues. Recommend checking on submit and cite GOV.UK, as guidance rather than a WCAG failure. Rate it higher when an empty or half-typed field gets an error. GOV.UK's exception is for checks while the user is still typing: allowed where user research shows they help, as with a character count.
- **Error summaries on short forms (F5).** GOV.UK always shows one, even for a single error. In a compact dialog where every field is visible, treat a missing summary as Minor if focus still moves to the first field in error.
- **Target size (S5).** 24×24 is the WCAG AA minimum, not a comfortable size. On touch-first screens, recommend larger targets as an Enhancement.
