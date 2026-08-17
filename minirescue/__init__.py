"""Mini Rescue — Wi-Fi provisioning for Google Home Mini and Chromecast devices
that the Google Home app can no longer set up.

The package is deliberately dependency-free: every module below uses only the
Python standard library, so the application can be frozen into a single
executable with no supply chain beyond Python itself.

Modules
-------
eureka    Client for the device's local setup API.
rsa_min   Minimal RSA PKCS#1 v1.5 encryption, used for the Wi-Fi password.
mdns      Multicast DNS discovery, used to confirm the device joined a network.
gui       The graphical wizard.

See README.md for project details and attribution.
"""

__version__ = "1.0.0"
__license__ = "MIT"
