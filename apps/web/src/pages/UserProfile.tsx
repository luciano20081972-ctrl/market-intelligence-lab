import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useAuth } from "../auth";
import { api } from "../api";
import { ErrorState } from "../components/States";

export function UserProfile() {
  const auth = useAuth();
  const [name, setName] = useState(auth.user?.display_name ?? "");
  const save = useMutation({ mutationFn: api.updateCurrentUser });
  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate(name);
  }
  return <section>
    <div className="page-heading"><div><h1>User profile</h1><p>Manage the display name for this account.</p></div></div>
    <div className="panel-grid">
      <section className="panel" aria-labelledby="account-identity">
        <h2 id="account-identity">Account identity</h2>
        <dl className="detail-list">
          <div><dt>Sign-in provider</dt><dd>{auth.user?.provider ?? "Unavailable"}</dd></div>
          <div><dt>Email</dt><dd>{auth.user?.email || "No email recorded"}</dd></div>
          {auth.user?.email && <div><dt>Email status</dt><dd>{auth.user.email_verified ? "Verified" : "Unverified"}</dd></div>}
        </dl>
      </section>
      <form className="panel settings-form" onSubmit={submit}>
        <label><span>Display name</span><input disabled={save.isPending} value={name} onChange={event => { setName(event.target.value); save.reset(); }} /></label>
        <button className="primary" type="submit" disabled={save.isPending}>{save.isPending ? "Saving…" : "Save profile"}</button>
        {save.isSuccess && <p role="status">Profile saved.</p>}
        {save.error && <ErrorState error={save.error} />}
      </form>
    </div>
  </section>;
}
