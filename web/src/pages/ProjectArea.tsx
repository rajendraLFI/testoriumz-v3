import { useMutation, useQuery } from "@tanstack/react-query";

import { ApiError, errorMessage, success } from "../api/client";
import {
  listProjectsApiProjectsGet,
  startRunApiProjectsProjectIdRunsPost,
} from "../api/generated/projects/projects";
import type { ProjectOut } from "../api/generated/model";
import { keyIsSpent, useIdempotencyKey } from "../api/hooks";
import { RequireCapability } from "../components/RequireCapability";
import { Shell } from "../components/Shell";
import { Button, Card, Feedback, PageHeader } from "../components/ui";
import { ProjectSettings } from "./ProjectSettings";
import { moduleLabel, PROJECTS_KEY } from "./Projects";

// Modules that later stages fill in. The text says when, in plain words.
const LATER: Record<string, { title: string; text: string }> = {
  requirements: {
    title: "Requirements",
    text: "Upload a requirements document and review what is found in it. This arrives in stage V3.",
  },
  "test-plan": {
    title: "Test Plan",
    text: "Test cases and test data. This arrives in stages V3 and V5.",
  },
  defects: { title: "Defects", text: "Defects found by runs. This arrives in stage V7." },
  reports: { title: "Reports", text: "Run and coverage reports. This arrives in stage V9." },
  "gap-analysis": {
    title: "Gap Analysis",
    text: "What the requirements ask for that no test proves. This arrives in stage V9.",
  },
};

/** The open project: its sidebar and the page for `module` (none = the dashboard). */
export function ProjectArea({ projectId, module }: { projectId: string; module?: string }) {
  // V1 has no single-project route; the list (filtered by membership) names the project.
  const projects = useQuery({
    queryKey: [...PROJECTS_KEY, { limit: 200 }],
    queryFn: async () => success(await listProjectsApiProjectsGet({ limit: 200 })),
  });
  const project = projects.data?.items.find((p) => p.id === projectId) ?? null;

  let body;
  if (projects.isPending) body = <p className="text-fg-dim">Loading…</p>;
  else if (projects.isError)
    body = <Feedback value={{ kind: "error", text: errorMessage(projects.error) }} />;
  else if (!project)
    body = (
      <Card>
        <h1 className="text-lg font-semibold">Project not found</h1>
        <p className="mt-2 text-fg-dim">
          This project does not exist, or you are not a member of it.
        </p>
      </Card>
    );
  else body = <ModulePage project={project} module={module} />;

  return (
    <Shell project={project} projectId={projectId}>
      {body}
    </Shell>
  );
}

function ModulePage({ project, module }: { project: ProjectOut; module?: string }) {
  if (!module) return <Dashboard project={project} />;
  if (module === "test-lab") return <TestLab project={project} />;
  if (module === "settings") return <ProjectSettings project={project} />;
  const later = LATER[module];
  if (!later)
    return (
      <Card>
        <h1 className="text-lg font-semibold">Page not found</h1>
      </Card>
    );
  return (
    <>
      <PageHeader title={later.title} />
      <Card>
        <p className="text-fg-dim">{later.text}</p>
      </Card>
    </>
  );
}

function Dashboard({ project }: { project: ProjectOut }) {
  return (
    <>
      <PageHeader title={project.name} subtitle={project.description ?? undefined} />
      <Card>
        <dl className="grid grid-cols-[10rem_1fr] gap-y-2 text-sm">
          <dt className="text-fg-dim">Web address</dt>
          <dd>{project.base_url ?? "None yet"}</dd>
          <dt className="text-fg-dim">Next module</dt>
          <dd>{moduleLabel(project.next_module)}</dd>
        </dl>
        <p className="mt-4 text-xs text-fg-faint">
          Pass rate, coverage and run history arrive in stage V9.
        </p>
      </Card>
    </>
  );
}

function TestLab({ project }: { project: ProjectOut }) {
  const [key, renewKey] = useIdempotencyKey();
  const start = useMutation({
    mutationFn: () =>
      startRunApiProjectsProjectIdRunsPost(project.id, { headers: { "Idempotency-Key": key } }),
    onSettled: (_data, error) => {
      if (keyIsSpent(error)) renewKey();
    },
  });
  const problem = start.error instanceof ApiError ? start.error : null;

  return (
    <>
      <PageHeader
        title="Test Lab"
        subtitle="Runs, results and evidence. Running tests arrives in stage V4."
        actions={
          // Only roles that may execute see the run button (a BA sees none).
          <RequireCapability capability="execute">
            <Button variant="primary" disabled={start.isPending} onClick={() => start.mutate()}>
              Start run
            </Button>
          </RequireCapability>
        }
      />
      {problem?.code === "not_implemented" ? (
        <Feedback value={{ kind: "ok", text: problem.detail }} />
      ) : start.isError ? (
        <Feedback value={{ kind: "error", text: errorMessage(start.error) }} />
      ) : null}
    </>
  );
}
