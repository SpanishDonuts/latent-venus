# -*- coding: utf-8 -*-
"""s9mod -- core layer for the offline modification toolchain.

Modules:

* core: the single source of every address, range and fingerprint.
* console: serial transport, command whitelist and protocol parsing.
* ram: transactional RAM delivery, read-back and rollback.
* report: session log and step results.
* sim: FakeCamera, an offline stand-in implementing the console surface.
"""
from __future__ import annotations

__all__ = ["core", "console", "ram", "report", "sim"]

__version__ = "0.1.0"
"""Module version."""