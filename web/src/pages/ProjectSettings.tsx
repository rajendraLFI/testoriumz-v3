import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";

import { ApiError, errorMessage, success } from "../api/client";
import { listUsersApiAdminUsersGet } from "../api/generated/admin/admin";
import type { EnvironmentIn, MemberIn, MemberOut, ProjectOut } from "../api/generated/model";
import {
  addEnvironmentApiProjectsProjectIdEnvironmentsPost,
  addMemberApiProjectsProjectIdMembersPost,
  listEnvironmentsApiProjectsProjectIdEnvironmentsGet,
  listMembersApiProjectsProjectIdMembersGet,
  removeMemberApiProjectsProjectIdMembersUserIdDelete,
  setPrivacyMaskApiProjectsProjectIdPrivacyMaskPut,
} from "../api/generated/projects/projects";
import { keyIsSpent, useIdempotencyKey, usePagedList } from "../api/hooks";
import { useAuth } from "../auth/AuthProvider";
import { roleLabel } from "../auth/roles";
import { Button, Card, Chip, Feedback, type FeedbackValue, PageHeader, TextField } from "../components/ui";
import { PROJECTS_KEY } from "./Projects";

/** Members and environments of one project. Everyone in the project can see them. */
export function ProjectSettings({ project }: { project: ProjectOut }) {
  const { can, user } = useAuth();
  const queryClient = useQueryClient();
  const [feedback, setFeedback] = useState<FeedbackValue>(null);

  const membersKey = [`/api/projects/${project.id}/members`, "paged"];
  const environmentsKey = [`/api/projects/${project.id}/environments`, "paged"];
  const members = usePagedList(membersKey, async (cursor) =>
    success(await listMembersApiProjectsProjectIdMembersGet(project.id, { cursor, limit: 50 })),
  );
  const environments = usePagedList(environmentsKey, async (cursor) =>
    success(
      await listEnvironmentsApiProjectsProjectIdEnvironmentsGet(project.id, { cursor, limit: 50 }),
    ),
  );
  // Admins pick from the user list; anyone else who manages members types an email,
  // because only admins can read the user list (`manage_users`).
  const canPick = can("manage_members") && can("manage_users");
  const activeUsers = usePagedList(
    ["/api/admin/users", "active", "paged"],
    async (cursor) =>
      success(await listUsersApiAdminUsersGet({ status: "active", cursor, limit: 200 })),
    canPick,
  );

  const [memberKey, renewMemberKey] = useIdempotencyKey();
  const [chosen, setChosen] = useState("");
  const [email, setEmail] = useState("");
  const addMember = useMutation({
    mutationFn: (body: MemberIn) =>
      addMemberApiProjectsProjectIdMembersPost(project.id, body, {
        headers: { "Idempotency-Key": memberKey },
      }),
    onSettled: (_data, error) => {
      if (keyIsSpent(error)) renewMemberKey();
    },
    onSuccess: async (response) => {
      setChosen("");
      setEmail("");
      setFeedback({ kind: "ok", text: `${success(response).name} was added.` });
      await queryClient.invalidateQueries({ queryKey: membersKey });
    },
    onError: (error, body) => {
      const unknownEmail =
        error instanceof ApiError && error.code === "user_not_found" && body.email;
      setFeedback({
        kind: "error",
        text: unknownEmail
          ? `No account uses ${body.email}. They must register first.`
          : errorMessage(error),
      });
    },
  });
  const removeMember = useMutation({
    mutationFn: (member: MemberOut) =>
      removeMemberApiProjectsProjectIdMembersUserIdDelete(project.id, member.user_id),
    onSuccess: async (_response, member) => {
      setFeedback({ kind: "ok", text: `${member.name} was removed.` });
      await queryClient.invalidateQueries({ queryKey: membersKey });
    },
    onError: (error) => setFeedback({ kind: "error", text: errorMessage(error) }),
  });

  const [envKey, renewEnvKey] = useIdempotencyKey();
  const [envName, setEnvName] = useState("");
  const [envAddress, setEnvAddress] = useState("");
  const [restricted, setRestricted] = useState(false);
  const addEnvironment = useMutation({
    mutationFn: (body: EnvironmentIn) =>
      addEnvironmentApiProjectsProjectIdEnvironmentsPost(project.id, body, {
        headers: { "Idempotency-Key": envKey },
      }),
    onSettled: (_data, error) => {
      if (keyIsSpent(error)) renewEnvKey();
    },
    onSuccess: async (response) => {
      setEnvName("");
      setEnvAddress("");
      setRestricted(false);
      setFeedback({ kind: "ok", text: `Environment ${success(response).name} was added.` });
      await queryClient.invalidateQueries({ queryKey: environmentsKey });
    },
    onError: (error) => setFeedback({ kind: "error", text: errorMessage(error) }),
  });

  // Masking before AI calls (decision 0003, M5): on by default, admins only change it.
  const privacyMask = useMutation({
    mutationFn: (enabled: boolean) =>
      setPrivacyMaskApiProjectsProjectIdPrivacyMaskPut(project.id, { enabled }),
    onSuccess: async (response) => {
      const changed = success(response);
      setFeedback({
        kind: "ok",
        text: `Masking is ${changed.privacy_mask ? "on" : "off"} for ${changed.name}.`,
      });
      await queryClient.invalidateQueries({ queryKey: PROJECTS_KEY });
    },
    onError: (error) => setFeedback({ kind: "error", text: errorMessage(error) }),
  });

  function submitEnvironment(event: FormEvent) {
    event.preventDefault();
    if (addEnvironment.isPending) return;
    addEnvironment.mutate({ name: envName.trim(), base_url: envAddress.trim(), restricted });
  }

  const memberIds = new Set(members.items.map((m) => m.user_id));
  const candidates = activeUsers.items.filter((u) => !memberIds.has(u.id));

  return (
    <>
      <PageHeader title="Team & environments" subtitle={project.name} />
      <div className="mb-4">
        <Feedback value={feedback} />
      </div>
      <div className="grid gap-6 xl:grid-cols-2">
        <Card>
          <h2 className="mb-3 text-base font-semibold">Members</h2>
          <table className="w-full text-sm">
            <thead className="text-left text-xs text-fg-faint">
              <tr>
                <th className="py-1">Name</th>
                <th>Email</th>
                <th>Role</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {members.items.map((member) => (
                <tr key={member.user_id} className="border-t border-line">
                  <td className="py-2 font-medium">{member.name}</td>
                  <td className="text-fg-dim">{member.email}</td>
                  <td>{roleLabel(member.role)}</td>
                  <td className="text-right">
                    {can("manage_members") ? (
                      <Button
                        variant="danger"
                        aria-label={`Remove ${member.name}`}
                        disabled={removeMember.isPending}
                        onClick={() => removeMember.mutate(member)}
                      >
                        Remove
                      </Button>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {members.isSuccess && members.items.length === 0 ? (
            <p className="text-sm text-fg-dim">No members yet.</p>
          ) : null}
          {members.hasNextPage ? (
            <Button className="mt-2" onClick={() => void members.fetchNextPage()}>
              Show more
            </Button>
          ) : null}
          {canPick ? (
            <form
              className="mt-4 flex items-end gap-2"
              onSubmit={(event) => {
                event.preventDefault();
                if (chosen && !addMember.isPending) addMember.mutate({ user_id: chosen });
              }}
            >
              <label className="flex flex-1 flex-col gap-1 text-sm font-semibold">
                Person to add
                <select
                  className="rounded-sm border border-line-mid bg-field px-3 py-2 font-normal"
                  value={chosen}
                  onChange={(e) => setChosen(e.target.value)}
                >
                  <option value="">Choose a person…</option>
                  {candidates.map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.name} ({u.email})
                    </option>
                  ))}
                </select>
              </label>
              <Button type="submit" variant="primary" disabled={!chosen || addMember.isPending}>
                Add member
              </Button>
            </form>
          ) : can("manage_members") ? (
            <form
              className="mt-4 flex items-end gap-2"
              onSubmit={(event) => {
                event.preventDefault();
                if (email.trim() && !addMember.isPending) addMember.mutate({ email: email.trim() });
              }}
            >
              <div className="flex-1">
                <TextField
                  label="Email of the person to add"
                  type="email"
                  required
                  hint="The email they registered with."
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                />
              </div>
              <Button type="submit" variant="primary" disabled={addMember.isPending}>
                Add member
              </Button>
            </form>
          ) : null}
        </Card>

        <Card>
          <h2 className="mb-3 text-base font-semibold">Environments</h2>
          <ul className="flex flex-col gap-2">
            {environments.items.map((environment) => (
              <li
                key={environment.id}
                className="flex items-center justify-between rounded-sm border border-line px-3 py-2 text-sm"
              >
                <span>
                  <span className="font-medium">{environment.name}</span>{" "}
                  <span className="text-fg-dim">{environment.base_url}</span>
                </span>
                {environment.restricted ? <Chip tone="warn">Restricted</Chip> : null}
              </li>
            ))}
          </ul>
          {environments.isSuccess && environments.items.length === 0 ? (
            <p className="text-sm text-fg-dim">No environments yet.</p>
          ) : null}
          {environments.hasNextPage ? (
            <Button className="mt-2" onClick={() => void environments.fetchNextPage()}>
              Show more
            </Button>
          ) : null}
          {can("manage_projects") ? (
            <form className="mt-4 flex flex-col gap-3" onSubmit={submitEnvironment}>
              <TextField
                label="Name"
                required
                maxLength={200}
                value={envName}
                onChange={(e) => setEnvName(e.target.value)}
              />
              <TextField
                label="Address"
                type="url"
                required
                placeholder="https://"
                value={envAddress}
                onChange={(e) => setEnvAddress(e.target.value)}
              />
              {/* Mirrors the API rule: only admins mark an environment restricted (R1.12). */}
              {user?.role === "admin" ? (
                <label className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={restricted}
                    onChange={(e) => setRestricted(e.target.checked)}
                  />
                  Restricted (admins only)
                </label>
              ) : null}
              <div>
                <Button type="submit" variant="primary" disabled={addEnvironment.isPending}>
                  Add environment
                </Button>
              </div>
            </form>
          ) : null}
        </Card>

        <Card>
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-base font-semibold">Privacy</h2>
            <Chip tone={project.privacy_mask ? "plain" : "warn"}>
              {project.privacy_mask ? "On" : "Off"}
            </Chip>
          </div>
          <p className="text-sm text-fg-dim">
            {project.privacy_mask
              ? "Emails, phone, card and bank account numbers, and passwords or keys in this project's documents are masked before any AI call. The AI sees a placeholder; your results show the real values."
              : "Masking is off: this project's documents go to the AI as they are, with any emails, numbers, passwords or keys in them."}
          </p>
          {user?.role === "admin" ? (
            <label className="mt-3 flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                role="switch"
                checked={project.privacy_mask}
                disabled={privacyMask.isPending}
                onChange={(e) => privacyMask.mutate(e.target.checked)}
              />
              Mask personal data and secrets before AI calls
            </label>
          ) : (
            <p className="mt-3 text-xs text-fg-faint">Only an admin can turn this off.</p>
          )}
        </Card>
      </div>
    </>
  );
}
