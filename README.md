# Mini Rescue

**Wi-Fi provisioning for Google Home Mini and Chromecast devices that the Google Home app can no longer set up.**

[![Build](../../actions/workflows/build.yml/badge.svg)](../../actions/workflows/build.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

---

## The problem

A first-generation Google Home Mini that has been factory reset frequently
cannot be set up again. The current Google Home app either requests a QR code
that these units do not carry, or offers a manual device list containing only
current-generation hardware. The speaker is fully functional and its firmware is
up to date; it simply has no route left through which it can be told a Wi-Fi
password.

The device itself is not the obstacle. A reset unit reports
`setup_supported: true`, `assistant_supported: true` and a valid 2048-bit
provisioning key, and it exposes the same local setup API the official
application has always used. In failing cases its own counters
(`setup_stats.num_connect_wifi`) show that the app never got as far as
attempting to send credentials.

## What Mini Rescue does

Mini Rescue speaks to the device directly over the temporary access point it
creates after a reset, performing the same four operations the official
application performs:

1. Reads the device's identity and state from `/setup/eureka_info`.
2. Requests a Wi-Fi scan and retrieves the results.
3. Encrypts the network password with the device's own RSA public key
   (PKCS#1 v1.5) and submits it to `/setup/connect_wifi`.
4. Monitors the connection attempt in real time, which firmware advertising
   `keep_hotspot_until_connected_supported` permits, and reports the outcome.

Once the device holds valid credentials and is present on the local network, the
Google Home app can generally discover it over mDNS and complete configuration,
bypassing the hotspot handshake that fails.

## What Mini Rescue does not do

**It does not link a device to a Google account.** Account linking requires an
attestation signed by Google's provisioning service, obtainable only through
Google's first-party application. The device exposes its certificate chain and
signed nonce in `eureka_info`, but that material is meaningful only to Google's
servers. No third-party tool can substitute for this step, and Mini Rescue does
not claim to.

Mini Rescue addresses the step that is demonstrably broken — the credential
handover — and returns the device to the Google Home app in a state it can act
upon.

If account linking still fails, the device remains online and usable as a
standard Cast target: it will accept media from any Cast-enabled application and
integrates with Home Assistant for playback, announcements and text-to-speech.

---

## Installation

Download the application for your platform from the
[Releases page](../../releases). No runtime, interpreter or dependencies are
required.

| Platform | File | First launch |
|---|---|---|
| Windows | `MiniRescue.exe` | Windows SmartScreen will report an unknown publisher, as the executable is not code-signed. Select **More info → Run anyway**. |
| macOS (Apple Silicon) | `MiniRescue-macOS-AppleSilicon.zip` | Unzip, then right-click the app and choose **Open**. |
| macOS (Intel) | `MiniRescue-macOS-Intel.zip` | As above. |

Every release is built from this repository by GitHub Actions; the build logs
are public and the resulting binaries are reproducible from the tagged source.

### Running from source

```bash
git clone https://github.com/OWNER/mini-rescue.git
cd mini-rescue
python mini_rescue.py
```

Python 3.8 or later is the only requirement. The project uses no third-party
packages.

```
python mini_rescue.py              open the wizard
python mini_rescue.py --diagnose   report everything the device discloses
python mini_rescue.py --find       list Cast devices on the current network
```

---

## Usage

The application presents four steps.

**Step 1 — Join the device's access point.** Hold the button on the underside of
the speaker for approximately fifteen seconds until it announces a reset, and
allow it to restart. In your computer's Wi-Fi settings, join the open network
named `GoogleHome####.b` or `Chromecast####.b`. Internet access will be
unavailable while connected to it. Select **find the speaker**.

**Step 2 — Select the target network.** Run the scan, choose your network and
enter its password. The target network must be **2.4 GHz**; this hardware has no
5 GHz radio. WPA2 is required, as WPA3 is not supported.

**Step 3 — Transmit.** The password is encrypted with the device's public key
before transmission. The application then monitors the connection attempt and
reports success or failure directly.

**Step 4 — Confirm.** Rejoin your usual network and run the discovery check.
A device that appears here is online and ready for the Google Home app.

All activity is recorded under the **Details / log** tab, which can be copied to
the clipboard or saved to a file for troubleshooting.

---

## Troubleshooting

| Symptom | Probable cause |
|---|---|
| No device found at step 1 | The computer reverted to a known network. Disable your usual Wi-Fi temporarily and retry. |
| Device found, no scan results | Harmless. Enter the network name manually in step 2. |
| "did not give out an encryption key" | An uncommon firmware variant. Only open networks can be configured. |
| Credentials sent, connection fails | Incorrect password, a 5 GHz-only network, or WPA3 encryption. |
| Connects, but the Home app still refuses | Provisioning succeeded; the remaining barrier is account linking. See above. |

Before troubleshooting further, note that **leaving the device unpowered for a
full 24 hours** has resolved this condition for a significant number of users,
after which the standard Google Home app setup may succeed unaided.

---

## Security

All communication takes place between the local machine and the device on its
own isolated access point. The application contacts no external service and
transmits no data off the local network.

The Wi-Fi password is encrypted with the device's public key before transmission,
matching the behaviour of the official application. The test suite verifies this
by decrypting the application's output with the corresponding private key.

Certificate verification is disabled for requests to the device. This is
unavoidable: the device presents a self-signed certificate for an IP address, and
no certificate authority can vouch for it. The exposure is bounded — the
connection is to a device on a dedicated point-to-point network, and the only
sensitive value transmitted is independently encrypted with a key obtained from
that same device.

The relevant code is in `minirescue/eureka.py` and `minirescue/rsa_min.py`,
approximately 450 lines in total.

## Tests

```bash
python tests/run_tests.py
```

The suite requires no dependencies and covers DER key parsing, RSA encryption
round-trips against a known private key, malformed mDNS input, and a complete
simulated provisioning exchange that asserts the exact request payload the
device receives.

---

## How this was built

Mini Rescue was designed and written with **Claude** (Anthropic's AI assistant),
working from the documented behaviour of the Cast local setup API and from
diagnostic output captured from a real first-generation Google Home Mini
(firmware 3.78.540761). Claude produced the implementation, the test suite and
the packaging pipeline; hardware validation was performed against physical
devices.

The project builds on prior community documentation of the local setup API,
particularly:

- [GHLocalApi](https://rithvikvibhu.github.io/GHLocalApi/) — endpoint reference
- [Setting up a Chromecast from Linux](https://gist.github.com/interfect/5f68381d55658d334e2bc4619d796476) — the password encryption scheme

## Contributing

Reports from devices that behave differently are especially valuable. Open an
issue and attach the output of **Add the full device report to the log**,
together with the saved log. Please remove your network password from any log
before posting — the application never writes it, but check regardless.

## License

MIT. See [LICENSE](LICENSE).

Not affiliated with, endorsed by, or connected to Google LLC. Google Home,
Chromecast and Nest are trademarks of Google LLC.
