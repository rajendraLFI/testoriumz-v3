import type { ReactNode } from "react";

export function AuthLayout({ title, children }: { title: string; children: ReactNode }) {
  return (
    <main className="grid min-h-full place-items-center p-6">
      <section className="w-full max-w-sm rounded-xl border border-line bg-card p-8 shadow-lift">
        <p className="text-xs font-semibold uppercase tracking-wide text-accent-ink">TestoriumZ</p>
        <h1 className="mt-1 text-lg font-semibold text-fg">{title}</h1>
        <div className="mt-5">{children}</div>
      </section>
    </main>
  );
}
