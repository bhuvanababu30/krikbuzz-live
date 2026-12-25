"""Show, or delete, the old demo games that the server would clean up.

    python clean_demo.py                    only show what would be deleted
    python clean_demo.py --delete           delete it
    python clean_demo.py --keep 5 --delete  keep 5 finished games, not
                                            DEMO_KEEP_GAMES

See app/services/retention.py for exactly what can be deleted.
"""
import argparse

from app.config import settings
from app.database import SessionLocal
from app.services.retention import delete_old_demo_games, old_demo_games


def main() -> None:
    parser = argparse.ArgumentParser(description="Clean up old demo games")
    parser.add_argument("--keep", type=int, default=settings.demo_keep_games)
    parser.add_argument("--delete", action="store_true")
    options = parser.parse_args()

    if options.delete:
        games, verb = delete_old_demo_games(options.keep), "Deleted"
    else:
        with SessionLocal() as db:
            games, verb = old_demo_games(db, options.keep), "Would delete"
    print(f"{verb} {sum(games.values())} balls of {len(games)} old demo games.")


if __name__ == "__main__":
    main()
