from __future__ import annotations

import argparse
import json
from pathlib import Path

from .compatibility import EXPORT_TARGETS
from .exporters import export_project
from .schema import project_from_dict


def main() -> None:
    parser = argparse.ArgumentParser(description="Export a QA Mobilester recording")
    parser.add_argument("recording", type=Path)
    parser.add_argument("target", choices=list(EXPORT_TARGETS))
    parser.add_argument("--output", type=Path, default=Path("artifacts/export"))
    args = parser.parse_args()
    project = project_from_dict(json.loads(args.recording.read_text(encoding="utf-8")))
    result = export_project(project, args.target)
    args.output.mkdir(parents=True, exist_ok=True)
    for relative, contents in result.files.items():
        destination = args.output / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(contents, encoding="utf-8", newline="\n")
    print(f"Exported {len(result.files)} files to {args.output}")
    for issue in result.warnings:
        print(f"{issue['severity'].upper()}: {issue['message']}")


if __name__ == "__main__":
    main()
