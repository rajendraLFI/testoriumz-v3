import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { ApiError, errorMessage, success } from "../../api/client";
import {
  approveUserApiAdminUsersUserIdApprovePost,
  changeUserApiAdminUsersUserIdPatch,
  listUsersApiAdminUsersGet,
  setTemporaryPasswordApiAdminUsersUserIdPasswordPost,
} from "../../api/generated/admin/admin";
import type {
  ApproveInRole,
  ListUsersApiAdminUsersGetStatus,
  UserChangeIn,
  UserOut,
} from "../../api/generated/model";
import { usePagedList } from "../../api/hooks";
import { useAuth } from "../../auth/AuthProvider";
import { ROLE_CHOICES } from "../../auth/roles";
import { Button, Card, Chip, Feedback, type FeedbackValue, PageHeader } from "../../components/ui";

const USERS_KEY = ["/api/admin/users"] as const;
const STATUS_ORDER: Record<string, number> = { pending: 0, active: 1, disabled: 2 };
type Filter = NonNullable<ListUsersApiAdminUsersGetStatus> | "";

const FILTERS: { value: Filter; label: string }[] = [
  { value: "", label: "Everyone" },
  { value: "pending", label: "Waiting for approval" },
  { value: "active", label: "Active" },
  { value: "disabled", label: "Disabled" },
];

/** Every change sends the revision the admin saw (`If-Match`, R1.9). */
function ifMatch(user: UserOut) {
  return { headers: { "If-Match": user.revision } };
}

function problemText(error: unknown): string {
  if (error instanceof ApiError && error.code === "version_changed")
    return "Someone else changed this user. The list is reloaded; check it and try again.";
  return errorMessage(error);
}

export function Users() {
  const queryClient = useQueryClient();
  const { roleLabel } = useAuth();
  const [filter, setFilter] = useState<Filter>("");
  const [feedback, setFeedback] = useState<FeedbackValue>(null);
  const [approveAs, setApproveAs] = useState<Record<string, ApproveInRole>>({});
  const [passwordFor, setPasswordFor] = useState<string | null>(null);
  const [password, setPassword] = useState("");

  const users = usePagedList([...USERS_KEY, filter || "all", "paged"], async (cursor) =>
    success(await listUsersApiAdminUsersGet({ status: filter || undefined, cursor, limit: 50 })),
  );
  const sorted = [...users.items].sort(
    (a, b) => (STATUS_ORDER[a.status] ?? 9) - (STATUS_ORDER[b.status] ?? 9),
  );

  const reload = () => queryClient.invalidateQueries({ queryKey: USERS_KEY });
  const failed = async (error: unknown) => {
    setFeedback({ kind: "error", text: problemText(error) });
    await reload();
  };

  const approve = useMutation({
    mutationFn: ({ user, role }: { user: UserOut; role: ApproveInRole }) =>
      approveUserApiAdminUsersUserIdApprovePost(user.id, { role }, ifMatch(user)),
    onSuccess: async (_r, { user, role }) => {
      setFeedback({ kind: "ok", text: `${user.name} is approved as ${roleLabel(role)}.` });
      await reload();
    },
    onError: failed,
  });
  const change = useMutation({
    mutationFn: ({ user, changes }: { user: UserOut; changes: UserChangeIn }) =>
      changeUserApiAdminUsersUserIdPatch(user.id, changes, ifMatch(user)),
    onSuccess: async (response) => {
      const user = success(response);
      const what =
        user.status === "disabled"
          ? "is disabled and was signed out everywhere"
          : `is an active ${roleLabel(user.role)}`;
      setFeedback({ kind: "ok", text: `${user.name} ${what}.` });
      await reload();
    },
    onError: failed,
  });
  const setTemporary = useMutation({
    mutationFn: ({ user, value }: { user: UserOut; value: string }) =>
      setTemporaryPasswordApiAdminUsersUserIdPasswordPost(user.id, { password: value }),
    onSuccess: (_r, { user }) => {
      setPasswordFor(null);
      setPassword("");
      setFeedback({
        kind: "ok",
        text: `${user.name} has a new temporary password and was signed out everywhere.`,
      });
    },
    onError: (error) => setFeedback({ kind: "error", text: errorMessage(error) }),
  });
  const busy = approve.isPending || change.isPending || setTemporary.isPending;

  return (
    <>
      <PageHeader
        title="People & access"
        subtitle="Approve new accounts, change roles and disable accounts."
        actions={
          <label className="flex items-center gap-2 text-sm">
            Show
            <select
              className="rounded-sm border border-line-mid bg-field px-2 py-1"
              value={filter}
              onChange={(e) => setFilter(e.target.value as Filter)}
            >
              {FILTERS.map((f) => (
                <option key={f.value} value={f.value}>
                  {f.label}
                </option>
              ))}
            </select>
          </label>
        }
      />
      <div className="mb-4">
        <Feedback value={feedback} />
      </div>
      <Card>
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-fg-faint">
            <tr>
              <th className="py-1">Name</th>
              <th>Email</th>
              <th>Status</th>
              <th>Role</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {sorted.map((user) => (
              <tr key={user.id} className="border-t border-line align-top">
                <td className="py-2 font-medium">{user.name}</td>
                <td className="py-2 text-fg-dim">{user.email}</td>
                <td className="py-2">
                  <Chip tone={user.status === "pending" ? "warn" : "plain"}>
                    {user.status === "pending" ? "Waiting" : user.status === "active" ? "Active" : "Disabled"}
                  </Chip>
                </td>
                <td className="py-2">
                  <select
                    aria-label={`Role for ${user.name}`}
                    className="rounded-sm border border-line-mid bg-field px-2 py-1"
                    disabled={busy}
                    value={user.status === "pending" ? (approveAs[user.id] ?? "user") : user.role}
                    onChange={(e) => {
                      const role = e.target.value as ApproveInRole;
                      if (user.status === "pending") setApproveAs({ ...approveAs, [user.id]: role });
                      else change.mutate({ user, changes: { role } });
                    }}
                  >
                    {ROLE_CHOICES.map((role) => (
                      <option key={role} value={role}>
                        {roleLabel(role)}
                      </option>
                    ))}
                  </select>
                </td>
                <td className="py-2">
                  <div className="flex flex-wrap justify-end gap-2">
                    {user.status === "pending" ? (
                      <Button
                        variant="primary"
                        aria-label={`Approve ${user.name}`}
                        disabled={busy}
                        onClick={() =>
                          approve.mutate({ user, role: approveAs[user.id] ?? "user" })
                        }
                      >
                        Approve
                      </Button>
                    ) : (
                      <>
                        <Button
                          variant={user.status === "active" ? "danger" : "secondary"}
                          aria-label={`${user.status === "active" ? "Disable" : "Enable"} ${user.name}`}
                          disabled={busy}
                          onClick={() =>
                            change.mutate({
                              user,
                              changes: { status: user.status === "active" ? "disabled" : "active" },
                            })
                          }
                        >
                          {user.status === "active" ? "Disable" : "Enable"}
                        </Button>
                        <Button
                          aria-label={`Set password for ${user.name}`}
                          disabled={busy}
                          onClick={() => {
                            setPasswordFor(passwordFor === user.id ? null : user.id);
                            setPassword("");
                          }}
                        >
                          Set password
                        </Button>
                      </>
                    )}
                  </div>
                  {passwordFor === user.id ? (
                    <form
                      className="mt-2 flex justify-end gap-2"
                      onSubmit={(event) => {
                        event.preventDefault();
                        if (!setTemporary.isPending) setTemporary.mutate({ user, value: password });
                      }}
                    >
                      <input
                        type="password"
                        aria-label={`Temporary password for ${user.name}`}
                        placeholder="At least 12 characters"
                        autoComplete="new-password"
                        className="rounded-sm border border-line-mid bg-field px-2 py-1"
                        value={password}
                        onChange={(e) => setPassword(e.target.value)}
                      />
                      <Button
                        type="submit"
                        variant="primary"
                        aria-label={`Save password for ${user.name}`}
                        disabled={setTemporary.isPending}
                      >
                        Save
                      </Button>
                    </form>
                  ) : null}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {users.isSuccess && sorted.length === 0 ? (
          <p className="text-sm text-fg-dim">Nobody here.</p>
        ) : null}
        {users.hasNextPage ? (
          <Button className="mt-2" onClick={() => void users.fetchNextPage()}>
            Show more
          </Button>
        ) : null}
      </Card>
    </>
  );
}
