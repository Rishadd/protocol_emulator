#!/usr/bin/env python3
"""Run one of the project's chip test suites, unchanged, on the board instead of the simulator (host/hw_link.py).

    python host/hw_run_suite.py --port COM7 mgmt_v2_test [suite arguments]
The suite believes it uses chip_host.SimLink; it gets the board. Checks that need cycle-exact external stimulus can fail for that
reason alone: look at every FAIL line.
"""
import os
import runpy
import sys

os.environ["PROTO_FCLK"] = "40e6"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import chip_host                       # noqa: E402
from hw_link import HardwareLink       # noqa: E402


def main():
    args = sys.argv[1:]
    if len(args) < 3 or args[0] != "--port":
        sys.exit(__doc__)
    port, suite, rest = args[1], args[2], args[3:]
    made = []

    def board(*a, **kw):
        link = HardwareLink(port)
        made.append(link)
        return link

    chip_host.SimLink = board          # suites do "from chip_host import SimLink" when they are loaded below
    sys.argv = [suite + ".py", *rest]
    try:
        runpy.run_path(os.path.join(HERE, suite + ".py"), run_name="__main__")
    finally:
        for link in made:
            try:
                link.close()
            except Exception:
                pass


if __name__ == "__main__":
    main()
