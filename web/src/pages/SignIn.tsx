import { useMutation } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Link, useLocation } from "wouter";

import { ApiError, errorMessage, success } from "../api/client";
import { loginApiAuthLoginPost } from "../api/generated/auth/auth";
import { useAuth } from "../auth/AuthProvider";
import { Button, Feedback, TextField } from "../components/ui";
import { AuthLayout } from "./AuthLayout";

function signInMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === "wrong_credentials") return "Wrong email or password.";
    if (error.code === "awaiting_approval")
      return "Your account is waiting for an admin to approve it.";
    if (error.code === "invalid_input") return "Enter your email and password.";
  }
  return errorMessage(error);
}

export function SignIn() {
  const { signedIn } = useAuth();
  const [, navigate] = useLocation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const login = useMutation({
    mutationFn: async () => success(await loginApiAuthLoginPost({ email, password })),
    onSuccess: (user) => {
      signedIn(user);
      navigate("/projects", { replace: true });
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!login.isPending) login.mutate();
  }

  return (
    <AuthLayout title="Sign in">
      <form className="flex flex-col gap-4" onSubmit={submit}>
        <TextField
          label="Email"
          type="email"
          autoComplete="username"
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
        />
        <TextField
          label="Password"
          type="password"
          autoComplete="current-password"
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        <Feedback value={login.isError ? { kind: "error", text: signInMessage(login.error) } : null} />
        <Button type="submit" variant="primary" disabled={login.isPending}>
          Sign in
        </Button>
        <p className="text-sm text-fg-dim">
          New here?{" "}
          <Link href="/register" className="font-semibold text-accent-ink underline">
            Create an account
          </Link>
        </p>
      </form>
    </AuthLayout>
  );
}
