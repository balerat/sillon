"""`python -m sillongui [path]`: what `sillon gui` starts, detached."""

import sys

from sillongui.app import main

sys.exit(main())
