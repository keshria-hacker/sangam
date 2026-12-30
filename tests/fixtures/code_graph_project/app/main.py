"""Entry point."""

from app.core import compute
from app.services import serve


def main():
    return serve() + compute(2)


if __name__ == "__main__":
    main()
