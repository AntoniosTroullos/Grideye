"use client";

import { type FormEvent, useId, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";

export interface DemoAccount {
  email: string;
  name: string;
  title: string;
}

export function LoginForm({ next, accounts }: { next: string; accounts: DemoAccount[] }) {
  const id = useId();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const passwordRef = useRef<HTMLInputElement>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    const response = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ email, password }),
    }).catch(() => null);
    if (response?.ok) {
      // A full page load: nothing of an earlier account stays in the memory of the browser.
      window.location.assign(next);
      return;
    }
    const body = (await response?.json().catch(() => null)) as { error?: string } | null;
    setError(body?.error ?? "The login is not available now. Try again.");
    setBusy(false);
  }

  return (
    <>
      <form onSubmit={submit} className="mt-6 space-y-4">
        <div>
          <label htmlFor={`${id}-email`} className="text-sm font-medium">
            Email
          </label>
          <Input
            id={`${id}-email`}
            type="email"
            autoComplete="username"
            required
            value={email}
            onChange={(change) => setEmail(change.target.value)}
            className="mt-1.5 h-10 bg-card"
          />
        </div>
        <div>
          <label htmlFor={`${id}-password`} className="text-sm font-medium">
            Password
          </label>
          <Input
            ref={passwordRef}
            id={`${id}-password`}
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(change) => setPassword(change.target.value)}
            className="mt-1.5 h-10 bg-card"
          />
        </div>
        {error ? (
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
        ) : null}
        <Button type="submit" disabled={busy} className="h-10 w-full">
          {busy ? "Signing in…" : "Sign in"}
        </Button>
      </form>

      {accounts.length > 0 ? (
        <section aria-labelledby={`${id}-demo`} className="mt-8">
          <h2 id={`${id}-demo`} className="text-sm font-medium">
            Demo accounts
          </h2>
          <ul className="mt-2 divide-y rounded-lg border bg-card">
            {accounts.map((account) => (
              <li key={account.email}>
                <button
                  type="button"
                  aria-pressed={email === account.email}
                  onClick={() => {
                    setEmail(account.email);
                    passwordRef.current?.focus();
                  }}
                  className={cn(
                    "block w-full cursor-pointer px-3 py-2 text-left outline-none transition-colors duration-150 hover:bg-secondary focus-visible:ring-3 focus-visible:ring-ring-soft",
                    email === account.email && "bg-primary-subtle",
                  )}
                >
                  <span className="block text-sm font-medium">{account.name}</span>
                  <span className="block truncate text-xs leading-5 text-muted-foreground">
                    {account.title}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </>
  );
}
