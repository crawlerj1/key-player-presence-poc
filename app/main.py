import argparse
import asyncio
import sys
from datetime import datetime, timezone
from pathlib import Path

from app.logger import logger
from app.service.loader import load_fixtures
from app.service.pipeline import run_pipeline


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Key-Player Presence Signal pipeline")
    parser.add_argument("--deal-id", required=True)
    parser.add_argument("--fixtures", required=True)
    parser.add_argument("--date", required=False)
    parser.add_argument("--out", required=False)
    parser.add_argument("--window-start", required=False)
    parser.add_argument("--window-end", required=False)
    args = parser.parse_args()

    fixtures_path = Path(args.fixtures)

    try:
        input_bundle = load_fixtures(fixtures_path)
    except (FileNotFoundError, ValueError):
        sys.exit(1)

    evaluation_date = (
        datetime.fromisoformat(args.date) if args.date else datetime.now(timezone.utc)
    )

    window = None
    if args.window_start and args.window_end:
        window = {
            "start": datetime.fromisoformat(args.window_start),
            "end": datetime.fromisoformat(args.window_end),
        }

    result = asyncio.run(run_pipeline(args.deal_id, input_bundle, evaluation_date, window=window))

    out_path = (
        Path(args.out)
        if args.out
        else Path(__file__).parent / "output" / f"{args.deal_id}_result.json"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    output_json = result.model_dump_json(indent=2)
    out_path.write_text(output_json)

    print(output_json)

    logger.info(
        {
            "msg": "pipeline complete",
            "data": {
                "deal_id": args.deal_id,
                "key_players_found": len(result.key_players),
                "presence_findings": len(result.presence_findings),
            },
        }
    )


if __name__ == "__main__":
    main()
