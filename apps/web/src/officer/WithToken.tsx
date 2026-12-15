import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from "react";
import { ApiError } from "../shared/api";
import { token } from "./api";

/** Asks for the officer token once per browser tab and hands it to the page inside. */
export default function WithToken({ children }: { children: (auth: string, onRefused: () => void) => ReactNode }) {
  const [auth, setAuth] = useState(token.get);
  const [refused, setRefused] = useState(false);
  const signedOut = useCallback(() => {
    token.set("");
    setAuth("");
    setRefused(true);
  }, []);
  return auth ? children(auth, signedOut) : <SignIn refused={refused} onToken={setAuth} />;
}

export const Alert = ({ children }: { children: string }) => <p role="alert" className="rounded-lg bg-red-100 px-3 py-2 text-sm text-red-800">{children}</p>;

function SignIn({ refused, onToken }: { refused: boolean; onToken: (v: string) => void }) {
  const [typed, setTyped] = useState("");
  function submit(e: FormEvent) {
    e.preventDefault();
    token.set(typed.trim());
    onToken(typed.trim());
  }
  return (
    <form onSubmit={submit} className="max-w-sm space-y-3 rounded-lg border border-slate-200 bg-white p-4">
      <label className="block text-sm">
        Officer token <span className="text-slate-500">(OFFICER_API_TOKEN in .env)</span>
        <input type="password" autoComplete="off" className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2" value={typed} onChange={(e) => setTyped(e.target.value)} />
      </label>
      {refused && <Alert>That token was not accepted.</Alert>}
      <button className="rounded-lg bg-teal-700 px-4 py-2 font-medium text-white disabled:bg-slate-300" disabled={!typed.trim()}>Open queue</button>
    </form>
  );
}

/** Signs the officer out when the API refuses the token. */
export function useRefusal(error: unknown, onRefused: () => void): boolean {
  const refused = error instanceof ApiError && error.status === 401;
  useEffect(() => {
    if (refused) onRefused();
  }, [refused, onRefused]);
  return refused;
}
