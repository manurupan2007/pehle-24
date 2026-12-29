"""Vercel Python function: POST /api/cases (action: create | build | toggle)"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "server"))

from stateless_api import api_cases  # noqa: E402
from vercel_adapter import make_handler  # noqa: E402

handler = make_handler(api_cases)
