"use client";

import { useState } from "react";
import { api, useApi } from "@/lib/api";
import { ROLE_LABELS } from "@/lib/format";
import { Button, Field, Modal, Select, Textarea } from "./ui";
import { useToast } from "./toast";

export function ShareDialog({ open, onClose, path, title }: { open: boolean; onClose: () => void; path: string; title: string }) {
  const emps = useApi<{ id: number; name: string; title: string; department: string }[]>(open ? "employees" : null);
  const [sel, setSel] = useState<number[]>([]);
  const [dept, setDept] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  return (
    <Modal open={open} onClose={onClose} title={title}>
      <div className="space-y-3">
        <Field label="Colleagues">
          <div className="max-h-48 space-y-1 overflow-y-auto rounded-md border border-line p-2">
            {emps.data?.map((e) => (
              <label key={e.id} className="flex items-center gap-2 text-[12.5px]">
                <input type="checkbox" checked={sel.includes(e.id)} onChange={(x) => setSel(x.target.checked ? [...sel, e.id] : sel.filter((i) => i !== e.id))} />
                {e.name} <span className="text-faint">· {e.title}</span>
              </label>
            ))}
          </div>
        </Field>
        <Field label="Or a whole department">
          <Select value={dept} onChange={setDept} options={[{ value: "", label: "No department" }, ...Object.entries(ROLE_LABELS).map(([k, v]) => ({ value: k, label: v }))]} />
        </Field>
        <Field label="Note (optional)"><Textarea rows={3} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
        <p className="text-[11px] text-faint">Recipients get an in-app notification. Their access level still applies to anything linked.</p>
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={busy} disabled={!sel.length && !dept} onClick={async () => {
            setBusy(true);
            try {
              const r = await api<{ shared_with: number }>(path, { body: path.includes("reports") ? { employee_ids: sel, departments: dept ? [dept] : [] } : { employee_ids: sel, department: dept || null, note } });
              toast(`Shared with ${r.shared_with ?? "selected"} colleague(s)`);
              onClose();
            } catch (e) { toast((e as Error).message, "error"); } finally { setBusy(false); }
          }}>Share</Button>
        </div>
      </div>
    </Modal>
  );
}
