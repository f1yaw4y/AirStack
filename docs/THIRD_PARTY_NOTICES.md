# Third-Party Notices

This project integrates or references third-party open source work.

## Acknowledgements

- Raspyjack payload collection and project structure inspiration:
  - https://github.com/7h30th3r0n3/Raspyjack/tree/main/payloads
- Pwnagotchi runtime and release ecosystem:
  - https://github.com/jayofelony/pwnagotchi/releases

## License and Redistribution Notes

- Only include third-party code in distributed builds when a valid license grant exists.
- Keep original license texts and attribution for bundled dependencies.
- `alt-software/oui-spy-unified-blue-master` currently has no visible license file in this workspace snapshot.
  - Treat it as reference-only material unless explicit permission/license is added.
  - Do not redistribute unlicensed source code.

## AirStack Core Mode Provenance

The following AirStack modes are implemented as standalone Python modules in this repository:

- `airstack/modes/detector.py` (`tracker`)
- `airstack/modes/foxhunter.py` (`proxtrack`)
- `airstack/modes/skyspy.py` (`dronewatch`)
- `airstack/modes/remoteid_spoofer.py` (`remote-id-spoofer`)

These modules are intended as clean-room implementations for publishable use, provided no unlicensed code is copied into them.

