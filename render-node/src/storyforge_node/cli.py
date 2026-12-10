import argparse
import logging
import signal

from .config import Config
from .runner import NodeRunner


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a standalone StoryForge render Node")
    parser.add_argument("--version", action="version", version="storyforge-render-node 0.1.0")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    runner = NodeRunner(Config.from_env())
    signal.signal(signal.SIGINT, lambda *_: runner.stop())
    signal.signal(signal.SIGTERM, lambda *_: runner.stop())
    runner.run()


if __name__ == "__main__":
    main()
