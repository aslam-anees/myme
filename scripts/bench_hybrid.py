"""Run the live stage protocol. Keep spawned Python children free of fixture imports."""

if __name__ == "__main__":
    import argparse
    import os
    import sys

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--retry", choices=("small", "medium"), default="small")
    parser.add_argument("--small-only", action="store_true")
    args = parser.parse_args()
    os.environ["MYME_MOON_RETRY"] = args.retry
    os.environ.update(MYME_PI_SIM="1", MYME_PROFILE="1")
    sys.argv[1:] = ["adaptive", "staged-small" if args.small_only else "staged-hybrid"]
    import bench_endpoint  # noqa: F401
