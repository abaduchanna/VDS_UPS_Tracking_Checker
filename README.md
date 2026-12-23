# UPS Tracking Checker (VDS)

VDS Desk Solutions edition: batch UPS tracking-number lookup via Edge
automation with Excel in/out. Windows EXE via GitHub Actions on push.

## VDS UPS Tracking app (this repo)

| App | What it does | Log CSV columns |
| --- | --- | --- |
| `VDS_UPS_Tracking_Checker.py` | Batch UPS tracking via headless Edge — Delivered / Not delivered | A = `Tracking`, B = `Result` |

The app builds automatically via GitHub Actions (`.github/workflows/build.yml`) and ships as an EXE in every `build-*` release.
