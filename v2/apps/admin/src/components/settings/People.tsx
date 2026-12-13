"use client";

import React, { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/common/Button";
import { Badge } from "@/components/common/Badge";
import { apiClient } from "@/lib/api/client";
import { useAuthStatus, usePeople } from "@/lib/api/hooks";

const field =
  "min-h-[38px] px-3 border border-border rounded-control bg-background text-body text-xs focus-visible:outline-2 focus-visible:outline-accent";

// Admins add people and reset passwords. A temporary password is shown once, here only.
export function People() {
  const { data: auth } = useAuthStatus();
  const { data: people, error } = usePeople();
  const queryClient = useQueryClient();
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [role, setRole] = useState("viewer");
  const [handout, setHandout] = useState<{ email: string; password: string } | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  if (error) return null; // not an admin: the API said no, so there is nothing to manage

  const done = (email: string, password: string) => {
    setHandout({ email, password });
    queryClient.invalidateQueries({ queryKey: ["people"] });
  };

  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    setProblem(null);
    try {
      const made = await apiClient.addPerson({ email, name, role });
      done(made.email, made.temporary_password);
      setEmail("");
      setName("");
    } catch (err) {
      setProblem((err as { detail?: string }).detail ?? (err as Error).message);
    }
  };

  return (
    <section className="bg-surface border border-border rounded-card p-5 flex flex-col gap-4" aria-label="People">
      <div>
        <h2 className="font-heading font-semibold text-base text-body">People</h2>
        <p className="text-xs text-muted">
          {auth?.mode === "password"
            ? "Who can sign in. Viewers read; approvers decide at gates; admins also change settings and people."
            : "Login is off, so nobody is asked to sign in yet. Add people now, then set ADLC_LOGIN=password in v2/.env."}
        </p>
      </div>

      {handout && (
        <div role="status" className="bg-gate-soft border border-[#FBD1B7] rounded-control p-3 text-xs flex flex-col gap-1">
          <span>
            Temporary password for <strong>{handout.email}</strong>. It is shown only now: hand it over in person.
            They choose their own at first sign-in.
          </span>
          <code className="font-mono text-sm select-all">{handout.password}</code>
          <button type="button" className="self-start text-muted underline" onClick={() => setHandout(null)}>
            I have handed it over
          </button>
        </div>
      )}

      <ul className="divide-y divide-[#EEEEEA] text-xs">
        {people?.length === 0 && <li className="py-2 text-muted">Nobody yet.</li>}
        {people?.map((p) => (
          <li key={p.id} className="py-2 flex items-center gap-3 flex-wrap">
            <span className="font-medium text-body">{p.name}</span>
            <span className="text-muted">{p.email}</span>
            <Badge variant="neutral" className="text-[10px] capitalize">{p.role}</Badge>
            {p.locked && <Badge variant="danger" className="text-[10px]">Locked</Badge>}
            <span className="text-muted ml-auto">
              {p.last_login_at ? `Last in ${new Date(p.last_login_at).toLocaleDateString()}` : "Never signed in"}
            </span>
            <Button
              size="sm"
              variant="secondary"
              onClick={async () => {
                const reset = await apiClient.resetPerson(p.id);
                done(reset.email, reset.temporary_password);
              }}
            >
              Reset password
            </Button>
          </li>
        ))}
      </ul>

      <form onSubmit={add} className="grid grid-cols-1 sm:grid-cols-4 gap-2 items-end" aria-label="Add a person">
        <label className="flex flex-col gap-1 text-xs font-medium">
          Email
          <input className={field} type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        <label className="flex flex-col gap-1 text-xs font-medium">
          Name
          <input className={field} required value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="flex flex-col gap-1 text-xs font-medium">
          Role
          <select className={field} value={role} onChange={(e) => setRole(e.target.value)}>
            <option value="viewer">Viewer</option>
            <option value="approver">Approver</option>
            <option value="admin">Admin</option>
          </select>
        </label>
        <Button type="submit" size="sm" variant="primary">
          Add person
        </Button>
      </form>
      {problem && <p role="alert" className="text-xs text-danger">{problem}</p>}
    </section>
  );
}
