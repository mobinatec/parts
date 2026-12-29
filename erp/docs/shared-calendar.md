# Shared Jalali / Gregorian Calendar

## Implementation

- The ERP web image builds and serves the `jb-calendar` web component locally; runtime calendar behavior no longer depends on the unpkg JalaliDatePicker CDN.
- `jalaali-js` performs the Jalali ↔ Gregorian conversion. The component owns calendar navigation and day/month selection.
- The user's selected calendar mode is stored in browser local storage (`statour.calendar.mode`).
- Date fields preserve canonical Gregorian `YYYY-MM-DD` values for APIs regardless of the visible calendar mode.
- Month fields use a real month-only component view. In Jalali mode, the API receives the Jalali `YYYY-MM` key; it does not ask the user to select an arbitrary day.
- HR accepts Gregorian `YYYY-MM` and Jalali `YYYY-MM`. Jalali month boundaries are converted with `jdatetime` to exact Gregorian start and exclusive-end dates before filtering contracts and commissions. Contract end dates are inclusive through the final day of the selected period.

## Automated coverage

- Browser bundle build and conversion fixtures for Nowruz, Gregorian ↔ Jalali round trips and Esfand 29/30.
- HR API workflow for a Jalali payroll month, commission on the final day and a contract ending on the final day.
- HR calendar arithmetic tests for leap-year Esfand (30 days) and common-year Esfand (29 days).

## Current scope and remaining work

Implemented in this change:
- Shared date picker component for existing `input[type=date]` fields.
- Shared month-only picker for payroll period.
- Gregorian and Jalali calendar mode selection and persisted preference.
- Local bundled dependency; no runtime calendar CDN requirement.
- Jalali payroll period semantics and server-side conversion.

Still to complete:
- Date-range and date-time component modes where those fields are introduced.
- Browser-level interaction tests on supported desktop/mobile browsers and assistive technologies.
- Persist calendar preference in the ERP user profile across devices (current preference is browser-local).
- Audit every report/export and all date displays for explicit calendar/time-zone semantics.

A green image build is not sufficient to mark the whole calendar workstream complete; browser interaction and profile-level preference tests remain release criteria.
