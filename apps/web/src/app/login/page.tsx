"use client";

import { Suspense, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Gauge, LogIn } from "lucide-react";
import { api, useApi } from "@/lib/api";
import { ROLE_LABELS } from "@/lib/format";
import { Button, Field, Input } from "@/components/ui";

type DemoUser = { email: string; name: string; title: string; department: string; department_label: string; roles: string[] };

function Login() {
  const users = useApi<DemoUser[]>("auth/demo-users");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const router = useRouter();
  const next = useSearchParams().get("next") || "/";

  async function submit(e?: React.FormEvent, as?: string) {
    e?.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      await api("auth/login", { body: { email: as ?? email, password } });
      router.replace(next.startsWith("/") ? next : "/");
    } catch (x) {
      setErr((x as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center p-6">
      <div className="grid w-full max-w-4xl gap-6 md:grid-cols-[1fr_1.2fr]">
        <div>
          <div className="mb-6 flex items-center gap-2"><Gauge className="h-6 w-6 text-accent" /><span className="text-[18px] font-semibold tracking-[0.2em]">GRIDEYE</span></div>
          <h1 className="text-[20px] font-semibold leading-tight">Market and organizational intelligence for grid operators</h1>
          <p className="mt-2 text-[13px] text-muted">External signals, internal knowledge and people in one shared system. Every answer is traceable to a source.</p>
          <form onSubmit={submit} className="mt-6 space-y-3 rounded-lg border border-line bg-panel p-4">
            <Field label="Work email"><Input type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required /></Field>
            <Field label="Password" hint="Demo accounts share the password set by GRIDEYE_DEMO_PASSWORD (default: grideye-demo).">
              <Input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
            </Field>
            {err && <p role="alert" className="text-[12px] text-crit">{err}</p>}
            <Button type="submit" variant="primary" className="w-full" loading={busy}><LogIn className="h-4 w-4" /> Sign in</Button>
          </form>
          <p className="mt-3 text-[11px] text-faint">This deployment runs a synthetic demo tenant. Company, employee and meeting records are fictional; public organizations appear as reference context only.</p>
        </div>
        <div className="rounded-lg border border-line bg-panel">
          <div className="border-b border-line px-4 py-2.5 text-[12px] font-semibold uppercase tracking-wide text-muted">Demo accounts</div>
          <ul className="divide-y divide-line">
            {users.data?.map((u) => (
              <li key={u.email}>
                <button className="flex w-full items-start gap-3 px-4 py-2.5 text-left hover:bg-panel-2" onClick={() => setEmail(u.email)} aria-label={`Use ${u.name}`}>
                  <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-panel-2 text-[11px] font-semibold text-muted">{u.name.split(" ").map((x) => x[0]).join("").slice(0, 2)}</span>
                  <span className="min-w-0 flex-1">
                    <span className="block text-[13px] font-medium">{u.name}</span>
                    <span className="block truncate text-[11.5px] text-muted">{u.title}</span>
                    <span className="block text-[11px] text-faint">{u.roles.length > 1 ? "All six role workspaces" : ROLE_LABELS[u.roles[0]] ?? u.department_label}</span>
                  </span>
                  {email === u.email && <span className="self-center text-[11px] text-accent">selected</span>}
                </button>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}

export default function LoginPage() {
  return <Suspense><Login /></Suspense>;
}
