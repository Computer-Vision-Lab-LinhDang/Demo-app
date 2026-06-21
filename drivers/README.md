# Drivers

Vendor or hardware-specific integrations live here.

Planned drivers:

- `ibscanultimate`: migrated IBScanUltimate driver from the prototype.
- `legacy-usb`: legacy `fingerprint.py` USB driver.
- `remote-sensor`: HTTP bridge driver.
- `mock-sensor`: deterministic simulator for tests and development.

Only `sensor-agent` should import these drivers directly.
