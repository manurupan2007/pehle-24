"""Vercel Python function: GET /api/health"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "server"))

from stateless_api import api_health  # noqa: E402
from vercel_adapter import PehleHandler  # noqa: E402


class handler(PehleHandler):
    service_fn = staticmethod(api_health)
