#!/usr/bin/env python3
"""Mini Rescue — application entry point.

Launching this with no arguments opens the graphical wizard, which is how
almost everyone should use it. The command-line modes exist for diagnosing a
device that the wizard cannot get through to.

Usage:
    python mini_rescue.py                open the wizard
    python mini_rescue.py --diagnose     report everything the device discloses
    python mini_rescue.py --find         list Cast devices on the current network
    python mini_rescue.py --version      print the version and exit

See README.md for project details and attribution.
"""

import argparse
import io
import json
import sys

from minirescue import __version__


def _ensure_streams() -> None:
    """Give the process usable stdout/stderr.

    A windowed executable built by PyInstaller has no console attached, which
    leaves sys.stdout and sys.stderr set to None. Any print() or argparse error
    would then raise AttributeError instead of doing something sensible, so
    substitute throwaway buffers.
    """
    if sys.stdout is None:
        sys.stdout = io.StringIO()
    if sys.stderr is None:
        sys.stderr = io.StringIO()


def diagnose() -> int:
    """Print a full report of the device on the setup hotspot."""
    from minirescue import eureka, rsa_min

    print("Mini Rescue %s — diagnostics\n" % __version__)
    print("Searching the standard setup addresses for a device...")
    speaker, _ = eureka.find_speaker(log=lambda message: print("  " + message))
    if speaker is None:
        print("\nNo device responded.")
        print("Confirm that this computer has joined the device's own open")
        print("Wi-Fi network, which is named something like GoogleHome1234.b.")
        return 1

    info = speaker.full_info()
    print("\nDevice found at %s\n" % speaker.base_url)
    print(eureka.describe(info))

    key = speaker.public_key(info)
    print("\nEncryption key present: %s" % ("yes" if key else "no"))
    if key:
        try:
            modulus, exponent = rsa_min.parse_public_key(key)
            print("Key size: %d bits, exponent %d" % (modulus.bit_length(), exponent))
        except (rsa_min.DerError, ValueError) as exc:
            print("Key could not be parsed: %s" % exc)

    print("\nFull device report follows. This is the useful part to share when")
    print("reporting a problem.\n")
    print(json.dumps(info, indent=2, sort_keys=True))
    return 0


def find_on_network() -> int:
    """List Cast devices visible on the network this computer is joined to."""
    from minirescue import mdns

    print("Listening for Cast devices for 8 seconds...\n")
    found = mdns.discover(duration=8.0)
    if not found:
        print("No Cast devices found on this network.")
        return 1
    for name, entry in found.items():
        print("- %s" % (entry.get("friendly_name") or name))
        print("    model:   %s" % entry.get("model"))
        print("    address: %s" % entry.get("ip"))
    return 0


def launch_wizard() -> int:
    try:
        from minirescue.gui import main as gui_main
    except ImportError as exc:
        print("The graphical wizard could not start: %s" % exc)
        print("\nThis usually means Python was installed without Tkinter.")
        print("The diagnostic mode still works:")
        print("    python mini_rescue.py --diagnose")
        return 1
    gui_main()
    return 0


def main(argv=None) -> int:
    _ensure_streams()
    parser = argparse.ArgumentParser(
        prog="mini_rescue",
        description="Set up a factory-reset Google Home Mini or Chromecast "
                    "that the Google Home app will not configure.",
    )
    parser.add_argument(
        "-d", "--diagnose", action="store_true",
        help="report everything the device on the setup hotspot discloses",
    )
    parser.add_argument(
        "-f", "--find", action="store_true",
        help="list Cast devices on the network this computer is joined to",
    )
    parser.add_argument(
        "-v", "--version", action="version", version="Mini Rescue %s" % __version__,
    )
    args = parser.parse_args(argv)

    if args.diagnose:
        return diagnose()
    if args.find:
        return find_on_network()
    return launch_wizard()


if __name__ == "__main__":
    sys.exit(main())
