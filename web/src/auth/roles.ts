// The roles an admin can give. Their display labels are configuration: the API sends them
// in `/api/me` (`role_labels`, from TZ_ROLE_LABELS), and `useAuth().roleLabel` reads them.
export const ROLE_CHOICES = ["user", "tester", "BA", "admin"] as const;

export function labelFor(labels: Record<string, string> | undefined, role: string): string {
  return labels?.[role] ?? role;
}
