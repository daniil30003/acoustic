#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Точка входа приложения."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from acustic.app import main

if __name__ == "__main__":
    sys.exit(main())
