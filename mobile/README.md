# Officer check: mobile app (Flutter)

This is the public app for Android and iOS. It lets people:
- **check an officer** by scanning the QR code on their ID card or typing the service number;
- **report a problem** such as impersonation, extortion or misconduct, anonymously by default, and get a reference number;
- **follow their reports** under *My reports*, which keeps the reference numbers on the phone;
- **check without data**: the app offers one-tap USSD dialling, a prefilled SMS, and a call to the control room. It shows these on every check, and prominently when it can't reach the service.

It uses only the platform's public API (`/api/v1/...`). It has no officer search and no list of officers, and it doesn't keep a history of who was checked.

## Run it

You need the Flutter SDK (3.50 or later), plus Android Studio or Xcode.

```bash
cd mobile
flutter pub get
flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8000   # Android emulator → Django on your computer
```

For a release build, point the app at the real HTTPS service:

```bash
flutter build apk --release --dart-define=API_BASE_URL=https://verify.example.gov.ng
flutter build ipa --release --dart-define=API_BASE_URL=https://verify.example.gov.ng
```

Optional build settings: `CONTROL_ROOM_PHONE`, `USSD_CODE` and `SMS_NUMBER`. The app uses these only until it first loads the real values from `/api/v1/info`, which it then keeps on the phone for offline use.

## How the QR check protects people
A card's QR code holds a link like `https://<service>/v/<token>`. **The app never opens that link.** It accepts a code only when the link points to the same host as `API_BASE_URL`, uses HTTPS, and has the exact `/v/<token>` path. It then asks the official API whether the token is valid. A QR code that points anywhere else, including look-alike addresses, is shown as **"Not an official QR code"** and is never fetched. A forged card that carries a QR code linking to a fake "verification" website therefore fails.

## Security and privacy
- Release builds can only use HTTPS. Plain HTTP is allowed only in Android debug builds, so you can test against a local server.
- The camera is used only for scanning, and the permission text says so. A phone without a camera can still type the number.
- An anonymous report sends no name or phone number at all; it isn't just hidden by the server.
- The phone stores only the service's contact details and the user's own report references.

## Tests
```bash
flutter analyze
flutter test        # 31 tests: QR parsing, API client, and every screen against a fake server
```

## Not done yet
- **Not built for Android or iOS yet.** It was developed and tested in a cloud environment without the Android SDK or Xcode. `flutter analyze` and `flutter test` pass, and a web build was checked against the real Django backend, but the first `flutter build apk` or `flutter run` on a real computer may still need small fixes in the Android or iOS project files. The camera scanner has not been tried on a real phone.
- App icon and splash screen, store listings, and the signing setup for Play Store and App Store.
- Translations into Yoruba, Hausa, Igbo and Pidgin.
- Certificate pinning for the API, once the production domain is known.
- The web build is for previews only: the API sends no CORS headers, and the scanner loads a decoder from an external CDN when running in a browser.
