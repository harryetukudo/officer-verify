# Officer verification platform: MVP

This lets the public check whether someone claiming to be a police officer is on the official register, through web, QR scan, SMS or USSD. Police administrators maintain that register, and every sensitive change needs a second person to approve it.

> **Status:** working prototype with **fictional** demo data. It must not be presented as an official service until the police authority has formally approved and adopted it (see "Before the pilot" below).

## Deploy it
For production, see **[deploy/README.md](deploy/README.md)**. It's a Docker Compose stack with Caddy (automatic HTTPS), gunicorn, PostgreSQL with separate owner and app roles, Redis, a daily scheduler, backups and CI.

## Run it locally

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
export DEBUG=1
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_demo          # fictional stations, officers, two admins
.venv/bin/python manage.py runserver
```

- Public site: http://localhost:8000. Try `DM10001` (active), `DM10003` (suspended) and `DM10004` (sensitive, so it shows "not confirmed").
- Admin: http://localhost:8000/staff-admin/, as `clerk` / `demo-clerk-pass` or `approver` / `demo-approver-pass`. On first login you set up an authenticator app (see "Two-step login" below).
- QR link for a card: `manage.py issue_qr DM10001` (add `--png card.png` if `qrcode` is installed).
- Tests: `manage.py test` (115 tests, on SQLite and on PostgreSQL). The mobile app has its own tests (`cd mobile && flutter test`).
- PostgreSQL: set `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` and `POSTGRES_HOST`.

## How it is built

| App | What it does |
|---|---|
| `registry` | Stations, officers, change requests. Officers are **read-only in the admin**: every change is a `ChangeRequest` handled by `registry/services.py`. |
| `accounts` | Two-step login for staff: password, then a code from an authenticator app or a one-time backup code. |
| `audit` | Append-only, SHA-256 hash-chained log. The model refuses edits and deletes; on PostgreSQL a trigger refuses `UPDATE`, `DELETE` and `TRUNCATE`. `manage.py verify_audit_chain` checks the chain. |
| `public` | Web pages, JSON API for the mobile app, QR tokens, SMS and USSD webhooks, reports, rate limits, lookup logs. |

### How the decisions so far are built in
- **Public fields are an allowlist.** `public/serializers.py` is the only code that turns an officer into public output. Name, service number, rank, station, division, the station's official line, status and card validity are included. The photo is included only if `PUBLIC_SHOW_PHOTO=1`, which is off until the police authority decides.
- **No search and no list.** A lookup needs the exact service number, after normalising case, spaces and punctuation. There is no partial matching and no list endpoint.
- **Officers on sensitive assignments.** The answer for them is byte-for-byte the same as for an unknown number ("not confirmed, call the control room"), so the response does not reveal that the officer exists. Their QR codes do not verify either, and `issue_qr` refuses to make one.
- **QR tokens** are signed with the server key and carry the officer's public UUID (not the database id), the card serial and an expiry. A token stops working when the card expires, after `QR_TOKEN_MAX_DAYS`, or as soon as a *Reissue card* request is approved, because the approval raises the card serial.
- **Second-person approval.** Creating an officer, reissuing a card, or changing name, rank, station, status, card expiry, photo or the sensitive flag needs a different user with the `approve_changerequest` permission. The person who proposed a change can never approve it. Each audit entry records the requester, the approver, and the values before and after.
- **Bulk enrolment.** Change requests > *Import officers from a file* takes a CSV (template provided, up to 2,000 officers). A dry run shows every row and problem first: missing fields, unknown stations, bad dates, duplicates within the file or already in the register, values that look like spreadsheet formulas, and warnings for unusual ranks or missing card dates. Any column outside the allowed list is refused, so addresses or personal phone numbers can't slip in. Nothing is saved unless the whole file is valid. Each officer becomes its own pending change request, tagged with a batch number, so a second person still approves them (they can approve a checked batch in one go). For large loads there is also `manage.py import_officers file.csv --as <user> [--submit]`.
- **Rate limits** count per hashed IP or phone number for each channel (`RATE_LIMITS` in settings). In production, point `REDIS_URL` at Redis so all servers share the counts.
- **Lookup logs** store only a salted hash of the IP or phone number. `purge_lookup_logs` deletes them after `LOOKUP_LOG_RETENTION_DAYS` (default 90); run it daily.
- **Reports** get an unguessable `RPT-XXXXXXXX` reference, using letters and digits that are easy to read out over the phone. Reports are anonymous by default: when anonymous, no name or phone number is stored. Staff can set a status and a short public update, and each staff change is audited.
- **SMS and USSD** work with Africa's Talking (setup in [`deploy/README.md`](deploy/README.md#sms-and-ussd-africas-talking)). `/gateway/sms` accepts `VERIFY <no>`, a bare `<no>`, or `STATUS <ref>`, and sends the reply through `SMS_PROVIDER`. `/gateway/ussd` is a stateless menu in the `CON`/`END` style: verify, report, check a report. Replies fit one SMS (160 characters, or 70 with Yoruba/Igbo accents), shortening long names and stations but always keeping the verdict, service number and station line. USSD screens are kept under 182 characters. Failed sends are retried by the scheduler for 15 minutes. Once a reply is sent or given up on, its phone number and text are erased; only a salted hash, the provider's message id and the delivery status are kept, and those are deleted with the lookup logs. A gateway that retries a callback gets only one reply. Both endpoints need the gateway secret, as the `X-Gateway-Secret` header or `?key=` in the callback URL. Another provider needs a class in `public/sms.py` with a `send()` method.

### Two-step login for staff
- The admin opens only after **both** steps. A password alone gets you nowhere: the user is not logged in until the code is accepted, and an admin session without a verified code is refused.
- **First login:** the admin sees a QR code to scan with an authenticator app (Google Authenticator, Microsoft Authenticator, Aegis and so on) and confirms with a code. They then get **10 one-time backup codes**, shown once.
- **Later logins:** password, then the 6-digit code, or a backup code if the phone is lost.
- **Protections:** a code can't be reused; wrong codes trigger growing delays; password attempts are rate-limited per IP and username; the gap between password and code expires after 5 minutes; non-staff accounts get the same "wrong password" message; a `next` link can't send anyone to another site.
- **Audited:** failed passwords, failed codes, setup, every login (with method, and backup codes left), and resets.
- **Lost phone and no backup codes:** after confirming the person's identity in person, a system administrator runs
  `manage.py reset_2fa <username> --reason "..." --by "<who authorised>"`. This removes their authenticator and backup codes, ends their sessions, and logs the reset. They set up a new authenticator at their next login.
- **Known gap:** whoever logs in first with a new account's password sets up its authenticator. So give new staff a temporary password in person, and have them complete setup straight away.

### Mobile app
The Flutter app for Android and iOS is in [`mobile/`](mobile/README.md). It covers QR and service-number checks, reports, report tracking, and offline fallbacks to USSD, SMS and calling the control room. It accepts only QR codes that point to the official service, so a forged card linking to a fake website is flagged.

### API (for the mobile app)
```
GET  /api/v1/info               contact numbers, USSD code, report categories
GET  /api/v1/verify?service_number=AB12345
GET  /api/v1/qr/<token>
POST /api/v1/reports            {"category","description","service_number","location","anonymous","contact_phone"}
GET  /api/v1/reports/<reference>
```

## Before the pilot (not done yet)
**Required for credibility and law**
- A signed agreement, such as an MoU, with the police authority, for Nigeria the Nigeria Police Force. It should cover who owns the data, who operates the system, and who may use the name and branding. Until then, keep `IS_PROTOTYPE=1` and use no official insignia.
- NDPA 2023 compliance: a Data Protection Impact Assessment; a lawful basis for processing officer data; registration with the NDPC if the authority's thresholds apply; a data-processing agreement between the startup and the police authority; retention rules; and a privacy notice on the public pages.
- Decisions from the police authority: whether to show photos, how officers on sensitive assignments are flagged, the control-room number, and the official station lines.
- Hosting location, and a check on whether any data leaves Nigeria.

**Security work still to do**
- Alerts when one service number is looked up from many places, and CAPTCHA on the web after repeated failures.
- PostgreSQL-level auditing (for example `pgaudit`) on the register tables, so a change made directly in the database is also recorded (see `deploy/README.md`).
- An independent penetration test before launch.

**Product work**
- Android and iOS builds of the mobile app on a machine with the Android SDK and Xcode, and testing on real phones (see `mobile/README.md`); card printing with QR codes; an Africa's Talking account, shortcode and USSD code for the pilot, then a test on each network (MTN, Airtel, Glo, 9mobile); local-language text (Yoruba, Hausa, Igbo, Pidgin); collecting the pilot division's nominal roll in the import format.
