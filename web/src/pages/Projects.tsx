import * as Dialog from "@radix-ui/react-dialog";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useRef, useState } from "react";
import { Link, useLocation } from "wouter";

import { errorMessage, success } from "../api/client";
import { createProjectApiProjectsPost, listProjectsApiProjectsGet } from "../api/generated/projects/projects";
import type { ProjectIn, ProjectOut } from "../api/generated/model";
import { keyIsSpent, useIdempotencyKey, usePagedList } from "../api/hooks";
import { RequireCapability } from "../components/RequireCapability";
import { Button, Card, Feedback, initials, PageHeader, TextField } from "../components/ui";

export const PROJECTS_KEY = ["/api/projects"] as const;

// The board's columns: the module each project needs next (Task S.1).
const COLUMNS: { module: ProjectOut["next_module"]; label: string; note: string }[] = [
  { module: "requirements", label: "Requirements", note: "BRD → criteria" },
  { module: "test_plan", label: "Test Plan", note: "Cases & data" },
  { module: "test_lab", label: "Test Lab", note: "Executing" },
  { module: "analyse", label: "Analyse", note: "Reports & gaps" },
];

export function moduleLabel(module: ProjectOut["next_module"]): string {
  return COLUMNS.find((c) => c.module === module)?.label ?? module;
}

function ProjectCard({ project }: { project: ProjectOut }) {
  return (
    <Link
      href={`/projects/${encodeURIComponent(project.id)}`}
      className="flex items-center gap-3 rounded-md border border-line bg-card p-3 shadow-lift hover:border-line-mid"
    >
      <span className="grid size-9 shrink-0 place-items-center rounded-sm bg-grad-blue text-xs font-bold text-white">
        {initials(project.name)}
      </span>
      <span className="min-w-0">
        <span className="block truncate text-sm font-semibold text-fg">{project.name}</span>
        <span className="block truncate text-xs text-fg-faint">
          {project.base_url ?? "no address yet"}
        </span>
        <span className="mt-1 block truncate text-xs text-fg-dim">{project.status_line}</span>
      </span>
    </Link>
  );
}

export function Projects() {
  const projects = usePagedList([...PROJECTS_KEY, "paged"], async (cursor) =>
    success(await listProjectsApiProjectsGet({ cursor, limit: 50 })),
  );

  return (
    <>
      <PageHeader
        title="Projects"
        subtitle="Each project sits in the module that needs attention next."
        actions={
          <RequireCapability capability="manage_projects">
            <NewProjectDialog />
          </RequireCapability>
        }
      />
      {projects.isPending ? <p className="text-fg-dim">Loading projects…</p> : null}
      {projects.isError ? (
        <Feedback value={{ kind: "error", text: errorMessage(projects.error) }} />
      ) : null}
      {projects.isSuccess && projects.items.length === 0 ? (
        <Card>
          <p className="text-fg-dim">
            You are not in any project yet. An admin or business analyst adds people to
            projects.
          </p>
        </Card>
      ) : null}
      {projects.items.length > 0 ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
          {COLUMNS.map((column) => {
            const inColumn = projects.items.filter((p) => p.next_module === column.module);
            return (
              <section
                key={column.module}
                aria-label={column.label}
                className="rounded-lg bg-sunk p-3"
              >
                <header className="mb-3 flex items-baseline justify-between px-1">
                  <h2 className="text-sm font-semibold">{column.label}</h2>
                  <span className="text-xs text-fg-faint">
                    {column.note} · {inColumn.length}
                  </span>
                </header>
                <div className="flex flex-col gap-2">
                  {inColumn.map((project) => (
                    <ProjectCard key={project.id} project={project} />
                  ))}
                </div>
              </section>
            );
          })}
        </div>
      ) : null}
      {projects.hasNextPage ? (
        <div className="mt-4">
          <Button onClick={() => void projects.fetchNextPage()} disabled={projects.isFetchingNextPage}>
            Show more
          </Button>
        </div>
      ) : null}
    </>
  );
}

/** Step 1 of the mockup's dialog. Step 2 (the requirements document) arrives in V3a. */
function NewProjectDialog() {
  const queryClient = useQueryClient();
  const [, navigate] = useLocation();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [address, setAddress] = useState("");
  const [description, setDescription] = useState("");
  const [envName, setEnvName] = useState("Staging");
  const [envAddress, setEnvAddress] = useState("");
  const [key, renewKey] = useIdempotencyKey();
  const sending = useRef(false);

  const create = useMutation({
    mutationFn: (body: ProjectIn) =>
      createProjectApiProjectsPost(body, { headers: { "Idempotency-Key": key } }),
    onSuccess: async (response) => {
      const project = success(response);
      setOpen(false);
      await queryClient.invalidateQueries({ queryKey: PROJECTS_KEY });
      navigate(`/projects/${encodeURIComponent(project.id)}`);
    },
    onSettled: (_data, error) => {
      sending.current = false;
      if (keyIsSpent(error)) renewKey();
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (sending.current) return; // a double click sends once
    sending.current = true;
    const body: ProjectIn = { name: name.trim() };
    if (address.trim()) body.base_url = address.trim();
    if (description.trim()) body.description = description.trim();
    if (envAddress.trim())
      body.environment = { name: envName.trim() || "Staging", base_url: envAddress.trim() };
    create.mutate(body);
  }

  return (
    <Dialog.Root open={open} onOpenChange={setOpen}>
      <Dialog.Trigger asChild>
        <Button variant="primary">New project</Button>
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 bg-brand-ink/30" />
        <Dialog.Content
          aria-describedby={undefined}
          className="fixed left-1/2 top-1/2 w-full max-w-lg -translate-x-1/2 -translate-y-1/2 rounded-xl bg-card p-6 shadow-lift"
        >
          <Dialog.Title className="text-lg font-semibold">New project</Dialog.Title>
          <form className="mt-4 flex flex-col gap-4" onSubmit={submit}>
            <TextField
              label="Project name"
              required
              maxLength={200}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
            <TextField
              label="Web address"
              hint="Optional if you are starting from a document."
              type="url"
              placeholder="https://"
              value={address}
              onChange={(e) => setAddress(e.target.value)}
            />
            <TextField
              label="Description"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
            <fieldset className="flex flex-col gap-3 rounded-md border border-line p-3">
              <legend className="px-1 text-sm font-semibold">First environment (optional)</legend>
              <TextField
                label="Environment name"
                value={envName}
                onChange={(e) => setEnvName(e.target.value)}
              />
              <TextField
                label="Environment address"
                type="url"
                placeholder="https://"
                hint="Test Lab drives this address. Point it at staging, never at production: a run signs in, fills forms and submits them."
                value={envAddress}
                onChange={(e) => setEnvAddress(e.target.value)}
              />
            </fieldset>
            <p className="text-xs text-fg-faint">
              Adding the requirements document comes with document intake (stage V3a).
            </p>
            <Feedback
              value={create.isError ? { kind: "error", text: errorMessage(create.error) } : null}
            />
            <div className="flex justify-end gap-2">
              <Dialog.Close asChild>
                <Button>Cancel</Button>
              </Dialog.Close>
              <Button type="submit" variant="primary" disabled={create.isPending}>
                Create project
              </Button>
            </div>
          </form>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
