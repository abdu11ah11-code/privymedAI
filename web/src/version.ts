// Release and detection-model versions (launch plan 2.4). Must match src/privymed/release.py;
// tests/test_release.py checks every copy. Release notes: docs/RELEASES.md.
export const RELEASE = "1.3.0";
export const MODEL_VERSION = "2.0"; // the server app's default hybrid
export const STATIC_MODEL_VERSION = "1.2"; // the in-browser demo (model v2.0 has no good int8 version)
