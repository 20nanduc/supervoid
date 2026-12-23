"""Supervoid CLI entry point."""
import sys
from importlib.metadata import version


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args == ["--version"]:
        print("supervoid", version("supervoid"))
        return 0
    if args in (["--help"], ["-h"]):
        from supervoid_engine_dev.cli import parser
        p = parser()
        p.prog = "supervoid"
        p.print_help()
        return 0
    from supervoid_engine_dev.cli import main as developer_main
    return developer_main(args)
