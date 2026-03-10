# Publishing Checklist

Use this checklist before each public release.

## Source Release (Required)

- [ ] Confirm `README.md`, `docs/INSTALL.md`, and `docs/THIRD_PARTY_NOTICES.md` are current.
- [ ] Confirm top-level `LICENSE` exists and reflects your intended project license.
- [ ] Confirm no unlicensed third-party snapshots are included in source archives.
- [ ] Confirm `alt-software/` is excluded from public source bundle.
- [ ] Run local validation:
  - `python3 -m py_compile airstack/app.py`
  - `python3 -m py_compile airstack/modes/*.py`
  - `python3 -m py_compile airstack/tools/*.py`

## Flash-and-Install Workflow (Recommended)

- [ ] Document base image requirement (pwnagotchi-compatible image/version).
- [ ] Verify `install.sh` on clean image.
- [ ] Verify first boot enters Home mode and OLED works.
- [ ] Verify Pwnagotchi mode launch and stop behavior.
- [ ] Verify at least one wireless and one LAN recon tool.

## Optional Full Image Release

- [ ] Document base image origin/version and modifications.
- [ ] Include checksums (`sha256`) for the image artifact.
- [ ] Include release notes and known limitations.
- [ ] Include third-party attribution links in release notes.
- [ ] Ensure redistributed components comply with their licenses.

