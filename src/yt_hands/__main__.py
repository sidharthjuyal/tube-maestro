"""Allow `python -m yt_hands` where the generated launcher is blocked."""

import sys

from .cli import main

sys.exit(main())
