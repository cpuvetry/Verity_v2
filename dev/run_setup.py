# -*- coding: utf-8 -*-
"""Точка входу установника: python run_setup.py (і для збірки PyInstaller)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent / "installer"))
from setup_app import main

if __name__ == "__main__":
    main()
