# API booking investigation — 2026-10-26 evening

The user wants Goodminton to submit HTTP bookings, without driving the app UI.
There is **no verified HTTP booking success yet**. Do not label code 1321 fixed.

## Verified evidence

- The official APK booked S1-02 for 2026-10-27 08:00–10:00. Server verification:
  transactionId **5601755**, booking ID **2465908**, status **R**. Preserve this booking.
- `cs` recovered from the APK matches an independent successful capture.
- `native` (httpx/OpenSSL + HTTP/1.1) reaches the authenticated utility-list API.
  This does not prove it reaches POST booking, or matches Dart's TLS fingerprint.
- Found and fixed a real persistence bug: `AppConfig.load()` ignored `transport`,
  silently restoring `chrome`. `/api/config` now accepts and returns the selection.
- Called the installed APK's original reCAPTCHA SDK directly through Frida;
  generated a fresh token for the production site key and `booking_utility` action,
  without any UI interaction or booking submission.
- The original App Check SDK returned Play Integrity error -14 (Play Store outdated)
  on this emulator. App Check and reCAPTCHA must not be assumed jointly required.
- Outside the registration window, the API reports **1059**. That response masks
  the comparison needed to resolve 1321.

## Measured TLS profile, implemented as `transport=dart`

Captured the actual APK's ClientHello at the local TLS listener. The new
`CurlTransport(tls_profile="dart")` matches it on JA3, empty ALPN, signature
algorithms and supported versions. Also compared session-ID length, compression,
all deterministic extension contents, key-share length and ticket length.
The actual packets match these checks; this is not a configuration-only claim.

JA3 MD5: `9225d95490794840d9d5f1f94d339285`. HTTP/1.1, no ALPN, gzip only, no extra
Accept/Connection defaults from httpx/libcurl. Normal certificate verification
stays enabled. It uses existing curl_cffi; production does not need Dart SDK or
Android for this transport.

Evidence (ignored local artifacts): `native-tls-fingerprint.json`,
`production-dart-fingerprint-verification.json`, `dart-wire-verification.json`.
Live checks: authenticated `user/me` **200 HTTP/1.1**; `booking-time` **400/1059**
outside hours. **No real POST booking has been submitted with this new profile.**

Native Linux Dart 3.12.1 was checked as a separate diagnostic: extension order and
signatures matched, but its AES-first cipher order differed from the APK's
ChaCha-first order. Merely using the same Dart version was insufficient. The new
curl profile reproduces the observed APK order instead.

## Implemented optional HTTP + SDK path

`Booking` still creates and submits the HTTP request. `AndroidBookingTokens` only
supplies fresh headers from the APK's SDK; it never taps UI or submits a booking.
It requires the existing emulator, Frida server, and already running APK 1.6.0.
It checks that the configured device ID matches the emulator. It does not start
the app or log in on its behalf. Dependencies: `requirements-android.txt`.
Real readiness check returned `ok=true`, `recaptcha_available=true`,
`app_check_available=false`, `booking_submitted=false`. This check does not contact
the booking endpoint or prove that the server accepts these headers.

Token is primed near firing time, consumed by one POST, discarded afterwards,
and rejected locally after 90 seconds. Each further POST obtains a fresh token.
SDK failure is a hard stop before POST; token material is never logged or exposed
in readiness responses. Google documents a two-minute, single-use lifetime:
https://docs.cloud.google.com/recaptcha/docs/create-assessment-mobile

The inferred header format is Dart's Map string, not JSON:
`{token: <fresh token>, siteKey: <production key>, expectedAction: booking_utility}`.
APK `getTokens` returns a Map; Retrofit puts it into `Options.headers`. Dio forwards
the value to `dart:io HttpHeaders`, whose `_valueToString` uses `value.toString()`.
**A native booking POST capture is still needed to confirm the exact wire value.**
Sources:
- https://github.com/cfug/dio/blob/main/dio/lib/src/adapters/io_adapter.dart
- https://github.com/dart-lang/sdk/blob/main/sdk/lib/_http/http_headers.dart

Configuration through the local API (does not arm or submit a booking):

```bash
curl -X POST http://127.0.0.1:8000/api/config \
  -H 'Content-Type: application/json' \
  -d '{"transport":"dart","booking_tokens":"android"}'
curl -X POST http://127.0.0.1:8000/api/booking-readiness
```

Readiness only checks token supply. `ok: true` is **not** proof of server booking
acceptance. Set `booking_tokens` to `none` for the original HTTP-only path. Keep
`sniper.mode=http`; `ui` is a separate existing implementation, not this path.

## Remaining verification

1. In the registration window, compare transport and SDK-token changes separately.
   Hold payload/account/device identity fixed; use fresh reCAPTCHA for each POST.
   A full slot alone does not guarantee a harmless test: its occupancy can change.
2. For a permitted real booking, require a transaction ID and verify the returned
   court/date/time/status through `get-by-transaction`. A 1059/930 response is not
   proof that 1321 is solved. Do not rebook the reservation above for testing.

The local configuration now uses `mode=http`, `transport=dart`,
`booking_tokens=none`. No booking was armed by this work. The SDK provider remains
an optional separate variable for the next controlled comparison.

Validation: 29 automated tests passed; local TLS/wire capture confirmed the APK
profile and HTTP headers; live SDK readiness succeeded. No new booking submitted.
