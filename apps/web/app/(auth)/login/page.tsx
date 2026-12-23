// The login. The form and the demo accounts are one client component (`login-form.tsx`); the accounts come
// from the API for each request.
import type { Metadata } from "next";
import { connection } from "next/server";
import { Suspense } from "react";
import { z } from "zod";
import { Logo } from "@/components/logo";
import { apiUrl } from "@/lib/server/api";
import { type DemoAccount, LoginForm } from "./login-form";

export const metadata: Metadata = { title: "Sign in" };

type SearchParams = Promise<Record<string, string | string[] | undefined>>;

export default function LoginPage({ searchParams }: { searchParams: SearchParams }) {
  return (
    <main className="mx-auto flex min-h-dvh w-full max-w-sm flex-col justify-center px-4 py-10">
      <Logo />
      <h1 className="mt-8 text-[1.75rem] leading-tight font-semibold tracking-[-0.022em]">
        Sign in
      </h1>
      <Suspense fallback={<LoginForm next="/" accounts={[]} />}>
        <Login searchParams={searchParams} />
      </Suspense>
      <p className="mt-8 text-xs leading-5 text-pretty text-muted-foreground">
        The people and the companies of the demo accounts are fictional. The news, the weather and
        the grid data come from public sources.
      </p>
    </main>
  );
}

const accountsSchema = z.array(z.object({ email: z.string(), name: z.string(), title: z.string() }));

/** The demo accounts of the API. With no answer, the form works without the list. */
async function demoAccounts(): Promise<DemoAccount[]> {
  try {
    const response = await fetch(apiUrl("/v1/auth/demo-users"), {
      signal: AbortSignal.timeout(20_000),
      cache: "no-store",
    });
    return response.ok ? accountsSchema.parse(await response.json()) : [];
  } catch {
    return [];
  }
}

/** A page of this app. An address of another site ("//evil.example") never counts. */
function safePath(value: string | string[] | undefined): string {
  return typeof value === "string" && /^\/(?![/\\])/.test(value) ? value : "/";
}

async function Login({ searchParams }: { searchParams: SearchParams }) {
  await connection();
  const [{ next }, accounts] = await Promise.all([searchParams, demoAccounts()]);
  return <LoginForm next={safePath(next)} accounts={accounts} />;
}
