from dataclasses import dataclass

from testoriumz.errors import ForbiddenError


@dataclass(frozen=True)
class RequestContext:
    tenant_id: str
    user_id: str
    project_id: str
    role: str
    capabilities: frozenset[str]

    def check_project(self, path_project_id: str | None) -> None:
        if path_project_id is not None and path_project_id != self.project_id:
            raise ForbiddenError("project_mismatch", "The path names a different project")
