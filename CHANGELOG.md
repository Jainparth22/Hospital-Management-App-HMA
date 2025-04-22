# Changelog

## Hardening (2026-11)

### Fixed
- Dependencies could not be installed together (Flask 3 with Flask-JWT-Extended 4.5).
- Public default signing keys allowed forged logins; the admin password was hardcoded and reset on every start.
- Debug mode on a public interface by default.
- The cache ignored `REDIS_URL`.
- A cancelled slot could never be rebooked; simultaneous requests could double-book overlapping times.
- Patients could choose the payment amount, and the screen never recorded payments at all.
- A second patient without an email could not register.
- Reports and CSV exports did not neutralise user input.
- The service worker cached a path that did not exist.
- The scheduled monthly report covered the month that had just started.

### Changed
- `/counts` needs an admin. Passwords need 8 characters.
- Hard delete is refused for doctors or patients with appointment records.
- `frontend/`, a duplicate of `backend/static/`, was removed (it remains in git history).
- `backend/hms.db` is no longer tracked. Delete any old local copy: the slot index changed.

### Added
- Optional email and Google Chat notifications, tests, Docker Compose, CI, demo seed script.

## Branding

- Replaced the previous hospital name with the fictional "Demo General Hospital" and added a demo notice.
- Removed the founder section and photo, contact details, map, external documents and building image.
- Replaced the app icons and listed only security measures the code has.
