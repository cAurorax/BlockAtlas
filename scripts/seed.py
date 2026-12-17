"""CLI entry point for an explicit, one-time community demo seed."""

from atlas.core.demo_data import seed_demo
from atlas.server import app


def seed():
    seed_demo(app)


if __name__ == "__main__":
    seed()
