#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""兼容入口：实际 Playwright 爬虫源码位于 crawlers/jd_supply_chain_download.py。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from crawlers.jd_supply_chain_download import main


if __name__ == "__main__":
    main()
