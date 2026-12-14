from collections.abc import Callable


def has_project_resources(project: str, inspect: Callable[[list[str]], str]) -> bool:
    project_filter = f"label=com.docker.compose.project={project}"
    return any(
        inspect(["docker", *args, "--filter", project_filter]).strip()
        for args in (["ps", "-aq"], ["volume", "ls", "-q"], ["network", "ls", "-q"])
    )
