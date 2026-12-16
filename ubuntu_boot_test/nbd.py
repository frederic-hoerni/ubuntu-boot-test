# ubuntu-boot-test: nbd.py: Helper functions for using qemu-nbd
#
# Copyright (C) 2026 Canonical, Ltd.
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; version 3.
#

"""
nbd.py - helpers for connecting disk images to NBD devices using qemu-nbd.

This is deliberately a thin wrapper around `qemu-nbd` rather than talking the
NBD protocol directly. It takes care of the fiddly parts:
- making sure the `nbd` kernel module is loaded
- finding a free /dev/nbdX device instead of assuming /dev/nbd0 is free
- waiting for the kernel to expose partition devices (/dev/nbd0p1, ...)

Typical usage:

    import nbd

    nbd.ensure_module_loaded()
    dev = nbd.connect("disk.raw")
    try:
        ...
    finally:
        nbd.disconnect(dev)

All operations here require root (qemu-nbd needs to talk to the kernel nbd
driver).
"""

import glob
import os
import re
import select
import subprocess
import time
from pathlib import Path

from ubuntu_boot_test import util
from ubuntu_boot_test.config import *


def is_module_loaded() -> bool:
    """Return True if the 'nbd' kernel module is currently loaded."""
    return Path("/sys/module/nbd").exists()


def ensure_module_loaded() -> None:
    """
    Make sure the nbd kernel module is loaded.

    If it's already loaded, this is a no-op.
    """
    if is_module_loaded():
        return
    if os.getuid() != 0:
        assert False, "Need root to load nbd"
    if subprocess.run(["modprobe", "nbd"]).returncode != 0:
        assert False, "Failed to load nbd"


def _stop_process(proc, kill_timeout):
    """Politely terminate, escalate to kill if it won't stop."""
    if DEBUG:
        print("Stopping process: " + " ".join(proc.args))
    proc.terminate()  # SIGTERM
    try:
        proc.wait(timeout=kill_timeout)
    except subprocess.TimeoutExpired:
        proc.kill()  # SIGKILL
        proc.wait()


def connect_once(
    image_path: str, dev: str, read_only: bool, fmt: str
):
    """Try to connect dev."""
    if DEBUG:
        print(f"connect_once(..., dev={dev})")
    cmd = ["qemu-nbd", "--verbose", "--connect", dev]
    if read_only:
        cmd.append("-r")
    if fmt:
        cmd += ["-f", fmt]
    cmd.append(image_path)

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,  # merge stderr into stdout
        text=True,
        bufsize=1,  # line-buffered
    )

    # Expect a line on stderr, like "NBD device /dev/nbd0 is now connected to "
    # that is produced by qemu-nbd with option -v.
    deadline = (
        time.monotonic() + 5
    )  # 5 seconds should be enough for a successful nbd connection
    matched_line = None
    timed_out = False

    # Wait for either an expected line, EOF, or a timeout.
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            timed_out = True
            break

        ready, _, _ = select.select([proc.stdout], [], [], remaining)

        if not ready:
            print("nbd connect time-out")
            timed_out = True
            break

        line = proc.stdout.readline()
        if line == "":
            # EOF: process closed stdout (likely exited on its own).
            print("nbd connect aborted")
            break

        if re.match(f"NBD device {dev} is now connected to", line):
            if DEBUG:
                print(f"nbd connect success on {dev}")
            matched_line = line
            break
        else:
            print(f"qemu-nbd: {line.rstrip()}")

    if matched_line is not None:
        # Success, qemu-nbd connected the current dev
        return proc

    if proc.poll() is not None:
        print(f"qemu-nbd exited with {proc.returncode}")

    _stop_process(proc, 10)  # 10-second timeout arbitrarily chosen

    return None


def connect(
    image_path: str,
    read_only: bool = False,
    fmt: str = "raw",
) -> str:
    """
    Connect a disk image to an NBD device using qemu-nbd.

    Arguments:
        image_path: path to the disk image
        read_only: attach the image read-only (`qemu-nbd -r`)
        fmt: image format passed to qemu-nbd (e.g. "raw", "qcow2", "vpc")

    Returns:
        The device path that was used, e.g. '/dev/nbd0'.
    """
    image = Path(image_path).expanduser().resolve()
    if not image.exists():
        raise RuntimeError(f"Image not found: {image}")

    ensure_module_loaded()

    # Attempt to connect to one of the /dev/nbd nodes until one succeeds
    nbd_dev_list = glob.glob("/dev/nbd[0-9]") + glob.glob("/dev/nbd[0-9][0-9]")
    # This list is not sorted, but we don't really need it sorted.
    for device in nbd_dev_list:

        connected = connect_once(str(image), device, read_only, fmt)
        if not connected:
            continue  # Try next nbd device

        # run `partprobe` and `udevadm settle` after connecting, so
        # that partition device nodes (e.g. /dev/nbd0p1) exist by the
        # time this function returns.
        util.runcmd(["partprobe", device], assert_ok=False)
        util.runcmd(["udevadm", "settle"], assert_ok=False)

        return device

    raise RuntimeError(f"failed to connect {image} to an nbd device")


def disconnect(device: str) -> None:
    """
    Disconnect an NBD device that was previously attached (e.g. via connect()).
    """
    util.runcmd(["qemu-nbd", "-d", device])

    util.runcmd(["udevadm", "settle"], assert_ok=False)
