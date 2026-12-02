import { useMutation, useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import type { WorkspaceSummary } from "../types";
import { ReportTable } from "../components/ReportTable";
import { EmptyState, ErrorState, LoadingState } from "../components/States";

export function WorkspaceSettings() {
  const { workspace } = useAuth();
  return workspace ? <WorkspaceAccess key={workspace.id} workspace={workspace} /> :
    <section><div className="page-heading"><div><h1>Workspace settings</h1><p>Select a workspace to inspect its members.</p></div></div></section>;
}

function WorkspaceAccess({ workspace }: { workspace: WorkspaceSummary }) {
  const { id } = workspace;
  const members = useQuery({ queryKey: ["members", id], queryFn: () => api.workspaceMembers(id) });
  const [email, setEmail] = useState("");
  const [role, setRole] = useState("member");
  const canManage = workspace.role === "owner" || workspace.role === "admin";
  const invite = useMutation({
    mutationFn: ({ workspaceId, address, memberRole }: { workspaceId: string; address: string; memberRole: string }) =>
      api.inviteMember(workspaceId, address, memberRole),
    onSuccess: () => { setEmail(""); },
  });
  function submit(event: FormEvent) {
    event.preventDefault();
    if (canManage && id) invite.mutate({ workspaceId: id, address: email, memberRole: role });
  }
  return <section>
    <div className="page-heading"><div><h1>Workspace settings</h1>
      <p>{workspace.name} · Your role: {workspace.role}</p>
    </div></div>
    <div className="panel-grid">
      <section className="panel" aria-labelledby="workspace-members-heading">
        <h2 id="workspace-members-heading">Members</h2>
        {members.isLoading ? <LoadingState label="Loading members" />
          : members.error ? <ErrorState error={members.error} retry={() => { void members.refetch(); }} />
          : members.data?.length ? <ReportTable label="Workspace members">
            <thead><tr><th scope="col">Email</th><th scope="col">Role</th></tr></thead>
            <tbody>{members.data.map(member => <tr key={member.id}><th scope="row" className="data-row-heading wrap-cell">{member.email || "Unavailable"}</th><td>{member.role}</td></tr>)}</tbody>
          </ReportTable> : <EmptyState title="No member records" detail="Membership records for this workspace are empty." />}
      </section>
      {canManage ? <form className="panel settings-form" onSubmit={submit}>
        <h2>Invite a member</h2>
        <label><span>Email</span><input type="email" disabled={invite.isPending} value={email} onChange={event => { setEmail(event.target.value); invite.reset(); }} required /></label>
        <label><span>Role</span><select disabled={invite.isPending} value={role} onChange={event => { setRole(event.target.value); invite.reset(); }}><option>admin</option><option>member</option><option>viewer</option></select></label>
        <button className="primary" type="submit" disabled={invite.isPending}>{invite.isPending ? "Inviting…" : "Invite member"}</button>
        {invite.isSuccess && <p role="status">Invitation recorded.</p>}
        {invite.error && <ErrorState error={invite.error} />}
      </form> : <article className="panel"><h2>Member management</h2><p>Member management requires administrator permission.</p></article>}
    </div>
  </section>;
}
