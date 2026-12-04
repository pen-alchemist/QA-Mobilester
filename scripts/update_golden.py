import json
from pathlib import Path

from qa_mobilester.compatibility import EXPORT_TARGETS
from qa_mobilester.examples import representative_project
from qa_mobilester.exporters import export_project
from qa_mobilester.model import Platform
from qa_mobilester.schema import project_to_dict


def main():
    root = Path(__file__).resolve().parents[1]
    golden = root / "tests" / "golden"
    golden.mkdir(parents=True, exist_ok=True)
    recordings = root / "fixtures" / "recordings"
    recordings.mkdir(parents=True, exist_ok=True)
    for platform in (Platform.ANDROID, Platform.IOS):
        project = representative_project(platform)
        (recordings / f"{platform.value}.json").write_text(json.dumps(project_to_dict(project), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        for target in EXPORT_TARGETS:
            if target == "xcuitest-swift" and platform != Platform.IOS:
                continue
            if target != "xcuitest-swift" and platform != Platform.ANDROID:
                continue
            result = export_project(project, target)
            content = {"files": result.files, "warnings": result.warnings, "templateVersion": result.template_version}
            (golden / f"{target}.json").write_text(json.dumps(content, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            destination = root / "artifacts" / target
            for path, contents in result.files.items():
                file = destination / path
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text(contents, encoding="utf-8", newline="\n")
    print(f"Wrote {len(EXPORT_TARGETS)} golden exports")


if __name__ == "__main__":
    main()
