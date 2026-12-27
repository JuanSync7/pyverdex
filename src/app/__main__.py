"""
title: App entrypoint
layer: app
public_api: no
summary: `python -m app` and `make run` start the pyverdex command line. With no argument it lists the commands, so the run exits 0 instead of asking for one.
"""

import sys

from pyverdex.cli import app


def main() -> None:
    app(args=sys.argv[1:] or ["--help"])


if __name__ == "__main__":
    main()
