"""Entry point."""

from app.services import serve
from app.core import compute


def main():
    return serve() + compute(2)


if __name__ == "__main__":
    main()
