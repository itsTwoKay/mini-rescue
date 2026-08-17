"""Graphical wizard for Mini Rescue.

Four steps, each unlocked by the one before it. All network work happens on a
background thread and reports back through a queue, so the window never freezes
while the speaker is thinking.

Part of Mini Rescue. See README.md for project details and attribution.
"""

import datetime
import json
import os
import queue
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import __version__, eureka, mdns, rsa_min

APP_NAME = "Mini Rescue"
VERSION = __version__

# How long to watch the speaker after handing it credentials, in seconds.
CONNECT_WATCH_SECONDS = 60
# How long the speaker is given to complete a Wi-Fi scan, in seconds.
SCAN_TIMEOUT_SECONDS = 25
# How long to listen for Cast devices on the local network, in seconds.
DISCOVERY_SECONDS = 8

INTRO = (
    "This helps a factory-reset Google Home Mini (or Chromecast) join your "
    "Wi-Fi when the Google Home app refuses to set it up.\n\n"
    "It talks to the speaker directly over the temporary Wi-Fi network the "
    "speaker creates. Your Wi-Fi password is encrypted with the speaker's own "
    "key before it is sent, exactly like the official app does, and it is "
    "never sent anywhere else."
)

STEP1 = (
    "1.  Plug the speaker in and hold the button on its underside for about "
    "15 seconds, until it says it is resetting. Wait for it to finish "
    "starting up.\n\n"
    "2.  On this computer, open your Wi-Fi list and join the network the "
    "speaker created. It is open (no password) and named something like "
    "“GoogleHome1234.b” or “Chromecast1234.b”.\n\n"
    "3.  Your internet will stop working while you are joined to it. "
    "That is normal. Then click the button below."
)

STEP4 = (
    "Rejoin your normal home Wi-Fi on this computer, give the speaker a "
    "minute, then click below. If the speaker shows up here, it is on your "
    "network — open the Google Home app on your phone (on that same "
    "Wi-Fi) and it should now offer to finish setting it up."
)


class MiniRescueApp:
    def __init__(self, root):
        self.root = root
        self.messages = queue.Queue()
        self.speaker = None
        self.device_info = None
        self.networks = []
        self.busy = False

        root.title("%s %s" % (APP_NAME, VERSION))
        root.geometry("760x760")
        root.minsize(680, 600)

        self._build()
        self.root.after(100, self._drain)
        self.log("%s %s ready." % (APP_NAME, VERSION))
        self.log("Start with Step 1 below.")

    # -- layout -----------------------------------------------------------

    def _build(self):
        outer = ttk.Frame(self.root, padding=14)
        outer.pack(fill="both", expand=True)

        ttk.Label(
            outer, text=APP_NAME, font=("TkDefaultFont", 18, "bold")
        ).pack(anchor="w")
        ttk.Label(
            outer,
            text=INTRO,
            wraplength=700,
            justify="left",
            foreground="#444444",
        ).pack(anchor="w", pady=(4, 10))

        notebook = ttk.Notebook(outer)
        notebook.pack(fill="both", expand=True)

        steps_tab = ttk.Frame(notebook)
        details = ttk.Frame(notebook, padding=12)
        notebook.add(steps_tab, text="  Steps  ")
        notebook.add(details, text="  Details / log  ")

        steps = self._scrollable(steps_tab)
        self._build_steps(steps)
        self._build_log(details)

        bar = ttk.Frame(outer)
        bar.pack(fill="x", pady=(10, 0))
        self.status = ttk.Label(bar, text="Ready.", foreground="#333333")
        self.status.pack(side="left")
        ttk.Button(bar, text="Save log to a file", command=self.save_log).pack(side="right")
        ttk.Button(bar, text="Copy log", command=self.copy_log).pack(side="right", padx=(0, 6))

    @staticmethod
    def _scrollable(parent):
        """A frame that scrolls, so the steps stay reachable on small screens."""
        canvas = tk.Canvas(parent, highlightthickness=0, borderwidth=0)
        bar = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        inner = ttk.Frame(canvas, padding=12)

        window = canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.configure(yscrollcommand=bar.set)
        canvas.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")

        def on_inner(_event=None):
            canvas.configure(scrollregion=canvas.bbox("all"))

        def on_canvas(event):
            canvas.itemconfigure(window, width=event.width)

        inner.bind("<Configure>", on_inner)
        canvas.bind("<Configure>", on_canvas)

        def on_wheel(event):
            delta = event.delta
            if delta == 0:
                delta = 120 if getattr(event, "num", 0) == 4 else -120
            canvas.yview_scroll(int(-delta / 120), "units")

        for widget, sequence in (
            (canvas, "<MouseWheel>"), (canvas, "<Button-4>"), (canvas, "<Button-5>")
        ):
            widget.bind(sequence, on_wheel)
        return inner

    def _build_steps(self, parent):
        # Step 1 -- connect
        one = ttk.LabelFrame(parent, text=" Step 1  —  Join the speaker's own Wi-Fi ", padding=10)
        one.pack(fill="x", pady=(0, 10))
        ttk.Label(one, text=STEP1, wraplength=650, justify="left").pack(anchor="w")
        row = ttk.Frame(one)
        row.pack(anchor="w", pady=(8, 0))
        self.btn_find = ttk.Button(row, text="I'm connected — find the speaker", command=self.do_find)
        self.btn_find.pack(side="left")
        ttk.Label(row, text="   Speaker address (leave blank unless asked):").pack(side="left")
        self.ip_entry = ttk.Entry(row, width=16)
        self.ip_entry.pack(side="left", padx=(6, 0))

        self.btn_report = ttk.Button(
            one,
            text="Add the full device report to the log",
            command=self.do_report,
            state="disabled",
        )
        self.btn_report.pack(anchor="w", pady=(6, 0))

        # Step 2 -- pick network
        two = ttk.LabelFrame(parent, text=" Step 2  —  Choose your home Wi-Fi ", padding=10)
        two.pack(fill="x", pady=(0, 10))
        self.btn_scan = ttk.Button(two, text="Scan for Wi-Fi networks", command=self.do_scan, state="disabled")
        self.btn_scan.pack(anchor="w")

        grid = ttk.Frame(two)
        grid.pack(fill="x", pady=(8, 0))
        ttk.Label(grid, text="Network:").grid(row=0, column=0, sticky="w", pady=3)
        self.ssid_box = ttk.Combobox(grid, state="disabled", width=42)
        self.ssid_box.grid(row=0, column=1, sticky="w", padx=(8, 0), pady=3)

        ttk.Label(grid, text="Password:").grid(row=1, column=0, sticky="w", pady=3)
        self.pw_entry = ttk.Entry(grid, show="•", width=42, state="disabled")
        self.pw_entry.grid(row=1, column=1, sticky="w", padx=(8, 0), pady=3)
        self.show_pw = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            grid, text="Show", variable=self.show_pw, command=self._toggle_pw
        ).grid(row=1, column=2, sticky="w", padx=(8, 0))

        ttk.Label(
            two,
            text="If your network is not in the list, type its exact name into the box.",
            foreground="#666666",
            wraplength=650,
        ).pack(anchor="w", pady=(6, 0))

        # Step 3 -- send
        three = ttk.LabelFrame(parent, text=" Step 3  —  Send it to the speaker ", padding=10)
        three.pack(fill="x", pady=(0, 10))
        self.btn_send = ttk.Button(three, text="Send Wi-Fi details to the speaker", command=self.do_send, state="disabled")
        self.btn_send.pack(anchor="w")
        ttk.Label(
            three,
            text="The speaker will drop its temporary network and try to join yours.",
            foreground="#666666",
            wraplength=650,
        ).pack(anchor="w", pady=(6, 0))

        # Step 4 -- verify
        four = ttk.LabelFrame(parent, text=" Step 4  —  Check that it worked ", padding=10)
        four.pack(fill="x")
        ttk.Label(four, text=STEP4, wraplength=650, justify="left").pack(anchor="w")
        self.btn_verify = ttk.Button(four, text="Look for the speaker on my network", command=self.do_verify)
        self.btn_verify.pack(anchor="w", pady=(8, 0))

    def _build_log(self, parent):
        ttk.Label(
            parent,
            text="Everything the tool does is recorded here. If something goes wrong, "
                 "save this and share it — it says exactly where it stopped.",
            wraplength=680,
            justify="left",
            foreground="#444444",
        ).pack(anchor="w", pady=(0, 8))

        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True)
        self.log_box = tk.Text(frame, wrap="word", height=20, font=("TkFixedFont", 10))
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.log_box.yview)
        self.log_box.configure(yscrollcommand=scroll.set, state="disabled")
        self.log_box.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    def _toggle_pw(self):
        self.pw_entry.configure(show="" if self.show_pw.get() else "•")

    # -- messaging --------------------------------------------------------

    def log(self, text):
        self.messages.put(("log", text))

    def set_status(self, text):
        self.messages.put(("status", text))

    def enable(self, widget_name, on=True):
        self.messages.put(("enable", (widget_name, on)))

    def _drain(self):
        try:
            while True:
                kind, payload = self.messages.get_nowait()
                if kind == "log":
                    stamp = datetime.datetime.now().strftime("%H:%M:%S")
                    self.log_box.configure(state="normal")
                    self.log_box.insert("end", "[%s] %s\n" % (stamp, payload))
                    self.log_box.see("end")
                    self.log_box.configure(state="disabled")
                elif kind == "status":
                    self.status.configure(text=payload)
                elif kind == "enable":
                    name, on = payload
                    getattr(self, name).configure(state="normal" if on else "disabled")
                elif kind == "ssids":
                    self.ssid_box.configure(values=payload, state="normal")
                    if payload:
                        self.ssid_box.current(0)
                    self.pw_entry.configure(state="normal")
                elif kind == "error":
                    messagebox.showerror(APP_NAME, payload)
                elif kind == "info":
                    messagebox.showinfo(APP_NAME, payload)
        except queue.Empty:
            pass
        self.root.after(100, self._drain)

    def run_task(self, func, *args):
        if self.busy:
            return
        self.busy = True

        def wrapper():
            try:
                func(*args)
            except Exception as exc:  # surfaced to the user, never swallowed
                self.log("PROBLEM: %s" % exc)
                self.messages.put(("error", str(exc)))
                self.set_status("Stopped. See the Details / log tab.")
            finally:
                self.busy = False

        threading.Thread(target=wrapper, daemon=True).start()

    # -- steps ------------------------------------------------------------

    def do_find(self):
        self.run_task(self._find)

    def _find(self):
        self.set_status("Looking for the speaker...")
        self.log("-" * 60)
        override = self.ip_entry.get().strip()
        hosts = [override] if override else None
        if override:
            self.log("Using the address you typed: %s" % override)
        else:
            self.log("Checking the usual setup addresses.")

        speaker, info = eureka.find_speaker(hosts=hosts, log=self.log)
        if not speaker:
            raise RuntimeError(
                "No speaker answered.\n\n"
                "Check that this computer is joined to the speaker's own Wi-Fi "
                "network (the open one named something like GoogleHome1234.b), "
                "not your home network. If your computer keeps jumping back to "
                "your home Wi-Fi, turn that network off temporarily and try again."
            )

        self.speaker = speaker
        self.log("Reading the speaker's details...")
        self.device_info = speaker.full_info()
        self.log("Speaker details:\n" + eureka.describe(self.device_info))

        if not speaker.public_key(self.device_info):
            self.log(
                "WARNING: this speaker did not give out an encryption key. "
                "Sending the Wi-Fi password may fail on this firmware."
            )

        self.enable("btn_scan", True)
        self.enable("btn_report", True)
        self.set_status("Speaker found at %s. Move on to Step 2." % speaker.host)
        self.log("Step 1 done.")

    def do_report(self):
        """Dump the complete device report into the log, for bug reports."""
        if not self.device_info:
            return
        self.log("-" * 60)
        self.log("Full device report:\n" + json.dumps(self.device_info, indent=2, sort_keys=True))
        self.set_status("Full report added to the Details / log tab.")

    def do_scan(self):
        self.run_task(self._scan)

    def _scan(self):
        self.set_status("Asking the speaker to look for Wi-Fi networks...")
        self.log("-" * 60)
        self.speaker.scan_wifi()
        self.log("Scan started. Results usually take about 20 seconds.")

        results = []
        interval = 2.5
        deadline = time.time() + SCAN_TIMEOUT_SECONDS
        started = time.time()
        while time.time() < deadline:
            time.sleep(interval)
            try:
                results = self.speaker.scan_results()
            except eureka.SetupError as exc:
                self.log("  (still waiting: %s)" % exc)
                continue
            if results:
                self.log("Found %d network(s) after %d seconds."
                         % (len(results), round(time.time() - started)))
                break

        if not results:
            raise RuntimeError(
                "The speaker did not report any nearby Wi-Fi networks.\n\n"
                "You can still continue: type your network's exact name into "
                "the Network box and enter the password."
            )

        self.networks = results
        labels = []
        for net in results:
            ssid = net.get("ssid") or "(hidden network)"
            signal = net.get("signal_level")
            labels.append("%s   [signal %s]" % (ssid, signal) if signal is not None else ssid)
            self.log("  found: %s (auth %s, cipher %s)" % (ssid, net.get("wpa_auth"), net.get("wpa_cipher")))

        self.messages.put(("ssids", labels))
        self.enable("btn_send", True)
        self.set_status("Pick your network, type the password, then Step 3.")

    def _selected_network(self):
        typed = self.ssid_box.get().strip()
        if not typed:
            raise RuntimeError("Choose or type your Wi-Fi network name first.")
        ssid = typed.split("   [signal")[0].strip()
        for net in self.networks:
            if net.get("ssid") == ssid:
                return dict(net)
        self.log("'%s' was not in the scan list; sending it as a manual entry." % ssid)
        return {"ssid": ssid, "wpa_auth": 7, "wpa_cipher": 4}

    def do_send(self):
        self.run_task(self._send)

    def _send(self):
        self.set_status("Sending Wi-Fi details...")
        self.log("-" * 60)
        network = self._selected_network()
        password = self.pw_entry.get()
        self.log("Target network: %s" % network.get("ssid"))

        encrypted = None
        if password:
            key = self.speaker.public_key(self.device_info)
            if not key:
                raise RuntimeError(
                    "This speaker did not provide an encryption key, so the "
                    "password cannot be sent securely. If your network is open "
                    "(no password), leave the password box empty and try again."
                )
            self.log("Encrypting the password with the speaker's own key...")
            encrypted = rsa_min.encrypt_password(password, key)
            self.log("Encrypted (%d characters of ciphertext)." % len(encrypted))
        else:
            self.log("No password given — treating this as an open network.")

        self.log("Sending connect request...")
        response = self.speaker.connect_wifi(network, encrypted)
        self.log("Speaker replied: %r" % (response,))

        self.log("Saving the network so it is remembered after a reboot...")
        try:
            saved = self.speaker.save_wifi()
            self.log("Save replied: %r" % (saved,))
        except eureka.SetupError as exc:
            self.log("Save step reported: %s (often harmless — some firmware "
                     "saves automatically)" % exc)

        self.set_status("Sent. Watching the speaker connect...")
        outcome = self._watch_connection()

        if outcome == "connected":
            self.messages.put((
                "info",
                "The speaker joined your Wi-Fi.\n\n"
                "Rejoin your normal Wi-Fi on this computer, then open the "
                "Google Home app on a phone on that same network. Step 4 can "
                "confirm the speaker is visible.",
            ))
        elif outcome == "failed":
            self.messages.put((
                "info",
                "The speaker tried and did not get on.\n\n"
                "The most common causes, in order: the password was wrong; "
                "the network is 5GHz only (these speakers are 2.4GHz only); "
                "or the network uses WPA3 (they only support WPA2).\n\n"
                "You can change the password above and press send again.",
            ))
        else:
            self.messages.put((
                "info",
                "Wi-Fi details sent, but the speaker stopped answering before "
                "confirming — which often just means it dropped its temporary "
                "network because it succeeded.\n\n"
                "Rejoin your normal Wi-Fi and use Step 4 to check.",
            ))
        self.log("Step 3 done (%s)." % outcome)

    def _watch_connection(self, seconds=CONNECT_WATCH_SECONDS):
        """Poll the speaker while it joins.

        Firmware that advertises `keep_hotspot_until_connected_supported` holds
        its setup hotspot open during the attempt, so we can stay connected and
        watch the outcome rather than disconnecting and guessing.
        """
        self.log("Watching the speaker for up to %d seconds..." % seconds)
        deadline = time.time() + seconds
        last = None
        misses = 0

        while time.time() < deadline:
            time.sleep(3)
            try:
                status = eureka.connection_status(self.speaker)
            except eureka.SetupError:
                misses += 1
                self.log("  (no answer — the speaker may have dropped its hotspot)")
                if misses >= 3:
                    return "lost"
                continue

            misses = 0
            summary = "%s%s" % (
                status["state_name"],
                " on '%s'" % status["ssid"] if status["ssid"] else "",
            )
            if summary != last:
                self.log("  %s" % summary)
                last = summary

            if status["connected"]:
                self.log("SUCCESS: the speaker is on '%s'." % (status["ssid"] or "your network"))
                self.set_status("Connected. Move on to Step 4.")
                return "connected"

            if status["wpa_state"] in eureka.WPA_FAILED_STATES and status["configured"]:
                self.log("The speaker gave up on that network.")
                self.set_status("The speaker could not join that network.")
                return "failed"

        self.log("Still trying when the watch window ended.")
        self.set_status("No confirmation yet — try Step 4.")
        return "timeout"

    def do_verify(self):
        self.run_task(self._verify)

    def _verify(self):
        self.set_status("Searching your network for the speaker...")
        self.log("-" * 60)
        self.log("Listening for Cast devices for %d seconds..." % DISCOVERY_SECONDS)
        found = mdns.discover(duration=DISCOVERY_SECONDS)

        if not found:
            self.log("Nothing found.")
            self.set_status("No speaker seen on this network yet.")
            self.messages.put((
                "info",
                "No speaker found yet.\n\n"
                "Give it another minute and try again — it can take a "
                "while to join. If it never appears, the password may have "
                "been wrong, or the speaker may not support your network's "
                "security type (try a 2.4GHz network; these speakers do not "
                "do 5GHz).",
            ))
            return

        self.log("Found %d Cast device(s) on this network:" % len(found))
        for name, entry in found.items():
            self.log("  %s" % (entry.get("friendly_name") or name))
            self.log("      model: %s" % entry.get("model"))
            self.log("      address: %s" % entry.get("ip"))

        self.set_status("Found %d device(s). See the log tab." % len(found))
        self.messages.put((
            "info",
            "Found %d Cast device(s) on your network.\n\n"
            "If one of them is your Mini, it is online. Open the Google Home "
            "app on a phone connected to this same Wi-Fi — it should now "
            "offer to finish setting it up.\n\n"
            "If the app still refuses, the speaker is still reachable and "
            "usable as a plain Cast speaker. The log tab has its address."
            % len(found),
        ))

    # -- misc -------------------------------------------------------------

    def save_log(self):
        default = "mini-rescue-log-%s.txt" % datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        path = filedialog.asksaveasfilename(
            title="Save log",
            defaultextension=".txt",
            initialfile=default,
            initialdir=os.path.expanduser("~"),
        )
        if not path:
            return
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(self.log_box.get("1.0", "end"))
        self.set_status("Log saved to %s" % path)

    def copy_log(self):
        """Put the whole log on the clipboard, ready to paste into a bug report."""
        self.root.clipboard_clear()
        self.root.clipboard_append(self.log_box.get("1.0", "end"))
        self.root.update()
        self.set_status("Log copied to the clipboard.")


def main():
    root = tk.Tk()
    try:
        ttk.Style().theme_use("clam")
    except tk.TclError:
        pass
    MiniRescueApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
