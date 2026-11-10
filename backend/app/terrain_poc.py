from __future__ import annotations

import argparse
import json
from pathlib import Path

from .terrain_service import MapterhornTerrainService


def main() -> None:
    parser = argparse.ArgumentParser(description='Generate the bounded Mount Mansfield 15 m slope proof of concept.')
    parser.add_argument(
        '--output',
        default='tmp/mount-mansfield-slope-15m.pgm',
        help='Path to the grayscale PGM slope image to write.',
    )
    parser.add_argument(
        '--summary-output',
        default='tmp/mount-mansfield-slope-15m-summary.json',
        help='Path to the JSON summary file to write.',
    )
    args = parser.parse_args()

    service = MapterhornTerrainService()
    result = service.analyze_mount_mansfield()

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(result.render_slope_pgm())

    summary_path = Path(args.summary_output)
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(result.summary.to_dict(), indent=2), encoding='utf-8')

    print(json.dumps(result.summary.to_dict(), indent=2))
    print(f'Wrote slope image to {output_path}')
    print(f'Wrote summary to {summary_path}')


if __name__ == '__main__':
    main()
