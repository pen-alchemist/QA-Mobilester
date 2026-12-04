import zipfile
from pathlib import Path

from kivy.clock import Clock

from qa_mobilester.mobile.app import QAMobilesterApp
from qa_mobilester.model import ApplicationTarget, Platform, Project


def main():
    application = QAMobilesterApp()

    def exercise(_dt):
        project = Project.create("UI smoke", Platform.ANDROID, ApplicationTarget(name="Fixture", package_name="com.qamobilester.fixture"))
        application.store.save(project)
        application.select_project(project)
        application.edit_step()
        editor = application.root.get_screen("editor")
        editor.ids.locator_value.text = "login_button"
        editor.save_step()
        assert application.current_project.steps[0].locator.value == "login_button"
        application.go("export")

        def finish_export(_dt):
            destination = application.export_zip()
            assert destination and Path(destination).exists()
            with zipfile.ZipFile(destination) as archive:
                assert "flow.yaml" in archive.namelist()
            application.go("dashboard")
            print("Mobile create > edit > export UI flow passed")
            application.stop()

        Clock.schedule_once(finish_export, 0.2)

    Clock.schedule_once(exercise, 1)
    application.run()


if __name__ == "__main__":
    main()
