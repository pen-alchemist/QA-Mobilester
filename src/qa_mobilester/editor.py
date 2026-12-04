from copy import deepcopy
from uuid import uuid4

from .model import Project, Step


def add_step(project: Project, step: Step, index: int | None = None) -> Project:
    project.steps.insert(len(project.steps) if index is None else max(0, min(index, len(project.steps))), step)
    project.touch()
    return project


def update_step(project: Project, identifier: str, **patch: object) -> Project:
    for step in project.steps:
        if step.id == identifier:
            for key, value in patch.items():
                if key != "id" and hasattr(step, key):
                    setattr(step, key, value)
            project.touch()
            break
    return project


def delete_step(project: Project, identifier: str) -> Project:
    project.steps = [step for step in project.steps if step.id != identifier]
    project.touch()
    return project


def duplicate_step(project: Project, identifier: str) -> Project:
    for index, step in enumerate(project.steps):
        if step.id == identifier:
            copy = deepcopy(step)
            copy.id = f"step_{uuid4()}"
            copy.name = f"{step.name} copy" if step.name else None
            copy.screenshot = None
            project.steps.insert(index + 1, copy)
            project.touch()
            break
    return project


def move_step(project: Project, identifier: str, destination: int) -> Project:
    source = next((index for index, step in enumerate(project.steps) if step.id == identifier), None)
    if source is None:
        return project
    step = project.steps.pop(source)
    project.steps.insert(max(0, min(destination, len(project.steps))), step)
    project.touch()
    return project


def set_step_enabled(project: Project, identifier: str, enabled: bool) -> Project:
    return update_step(project, identifier, enabled=enabled)
