import { useState, type FormEvent } from "react";
import { passwordClient } from "./passwordClient";

export function PasswordSignIn({ onSignIn }: { onSignIn: (token: string) => Promise<void> }) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");

  if (!passwordClient) return null;
  const client = passwordClient;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending) return;
    const form = event.currentTarget;
    const fields = new FormData(form);
    const email = String(fields.get("email") ?? "").trim();
    const password = String(fields.get("password") ?? "");
    setError("");
    setPending(true);
    try {
      const { data, error } = await client.auth.signInWithPassword({ email, password });
      if (error || !data.session) {
        setError(error?.status === 429
          ? "Too many attempts. Try again shortly."
          : "Sign-in failed. Check your email and password.");
        return;
      }
      await onSignIn(data.session.access_token);
      form.reset();
    } catch (error) {
      await client.auth.signOut({ scope: "local" }).catch(() => {});
      setError(error instanceof Error && error.message ? error.message : "Sign-in is unavailable. Try again shortly.");
    } finally {
      setPending(false);
    }
  }

  const input = "w-full rounded-lg border border-edge bg-surface px-3 py-2 text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand";
  return (
    <form method="post" onSubmit={submit} className="mb-5 space-y-3">
      <label className="block text-sm font-medium text-ink">
        Email
        <input type="email" name="email" autoComplete="email" maxLength={254}
          required disabled={pending} className={`mt-1 ${input}`} />
      </label>
      <label className="block text-sm font-medium text-ink">
        Password
        <input type="password" name="password" autoComplete="current-password" maxLength={1024}
          required disabled={pending} className={`mt-1 ${input}`} />
      </label>
      <button type="submit" disabled={pending}
        className="w-full rounded-lg bg-brand px-3 py-2.5 text-sm font-semibold text-white disabled:opacity-50">
        {pending ? "Signing in…" : "Sign in with email"}
      </button>
      {error && <p role="alert" className="text-sm text-ink">{error}</p>}
    </form>
  );
}
