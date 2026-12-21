# ios-scroll-probe

Opens web pages in Mobile Safari on an iOS Simulator (GitHub macOS runner),
scrolls them with touch gestures, records video and logs frame timing.

Run with the `probe` workflow. It needs two repository secrets:

- `URLS`: JSON list like `[{"name":"a","url":"https://example.com/"}]`
- `ARTIFACT_KEY`: password for the result bundle

The only artifact is an encrypted zip.
Decrypt: `openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -md sha256 -in results.enc -out results.zip -pass file:key.txt`
