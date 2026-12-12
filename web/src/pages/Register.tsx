import { useMutation } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Link } from "wouter";

import { ApiError, errorMessage } from "../api/client";
import { registerApiAuthRegisterPost } from "../api/generated/auth/auth";
import { Button, Feedback, TextField } from "../components/ui";
import { AuthLayout } from "./AuthLayout";

function registerMessage(error: unknown): string {
  if (error instanceof ApiError && error.code === "invalid_input") {
    const errors = error.details.errors;
    const first = Array.isArray(errors) ? (errors[0] as { msg?: unknown } | undefined) : undefined;
    if (typeof first?.msg === "string") return first.msg.replace(/^Value error, /, "");
  }
  return errorMessage(error);
}

export function Register() {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const register = useMutation({
    mutationFn: () => registerApiAuthRegisterPost({ name, email, password }),
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!register.isPending) register.mutate();
  }

  if (register.isSuccess) {
    return (
      <AuthLayout title="Waiting for approval">
        <p className="text-sm text-fg-dim">
          Thanks, {name}. An admin must approve your account before you can sign in. Once it is
          approved, sign in with the email and password you chose.
        </p>
        <p className="mt-4 text-sm">
          <Link href="/sign-in" className="font-semibold text-accent-ink underline">
            Sign in
          </Link>
        </p>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout title="Create an account">
      <form className="flex flex-col gap-4" onSubmit={submit}>
        <TextField
          label="Name"
          autoComplete="name"
          required
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
        <TextField
          label="Email"
          type="email"
          autoComplete="email"
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
        />
        <TextField
          label="Password"
          type="password"
          autoComplete="new-password"
          hint="At least 12 characters. A short sentence is easy to remember."
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        <Feedback
          value={register.isError ? { kind: "error", text: registerMessage(register.error) } : null}
        />
        <Button type="submit" variant="primary" disabled={register.isPending}>
          Create account
        </Button>
        <p className="text-sm text-fg-dim">
          Already have an account?{" "}
          <Link href="/sign-in" className="font-semibold text-accent-ink underline">
            Sign in
          </Link>
        </p>
      </form>
    </AuthLayout>
  );
}
