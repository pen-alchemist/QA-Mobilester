from .model import Step


def describe_step(step: Step) -> str:
    target = f"{step.locator.strategy.value}: {step.locator.value}" if step.locator else ""
    match step.action:
        case "launch":
            return f"Launch {step.value or 'application'}"
        case "tap":
            return f"Tap {target}"
        case "enterText":
            return f"Enter secret {step.secret_ref} into {target}" if step.secret_ref else f"Enter “{step.value or ''}” into {target}"
        case "scroll":
            return f"Scroll {step.direction or 'down'}" + (f" in {target}" if target else "")
        case "swipe":
            return f"Swipe {step.direction or 'up'} for {step.duration_ms or 500} ms"
        case "back":
            return "Navigate back"
        case "wait":
            return f"Wait for {target}" if target else f"Wait {step.duration_ms or 1000} ms"
        case "assert":
            return f"Assert {step.assertion.type if step.assertion else 'visible'} on {target}"
    return step.action.value
