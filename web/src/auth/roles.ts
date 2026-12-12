// Display names for roles. The roles and what they may do come from the API (`/api/me`).
const LABELS: Record<string, string> = {
  admin: "Admin",
  BA: "Business analyst",
  tester: "Tester",
  user: "Viewer",
};

export const ROLE_CHOICES = ["user", "tester", "BA", "admin"] as const;

export function roleLabel(role: string): string {
  return LABELS[role] ?? role;
}
