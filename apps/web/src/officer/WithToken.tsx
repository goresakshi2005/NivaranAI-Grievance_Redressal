import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from "react";
import { ApiError } from "../shared/api";
import { Button, CARD, Field, INPUT, Notice } from "../ui/kit";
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

export const Alert = ({ children }: { children: string }) => <Notice>{children}</Notice>;

function SignIn({ refused, onToken }: { refused: boolean; onToken: (v: string) => void }) {
  const [typed, setTyped] = useState("");
  function submit(e: FormEvent) {
    e.preventDefault();
    token.set(typed.trim());
    onToken(typed.trim());
  }
  return (
    <form onSubmit={submit} className={`${CARD} mx-auto mt-8 max-w-sm space-y-4 p-6`}>
      <div>
        <h2 className="text-lg font-semibold">Sign in</h2>
        <p className="text-sm text-muted">This page is for grievance officers.</p>
      </div>
      <Field label="Officer token" hint="(OFFICER_API_TOKEN in .env)">
        <input type="password" autoComplete="off" className={INPUT} value={typed} onChange={(e) => setTyped(e.target.value)} />
      </Field>
      {refused && <Alert>That token was not accepted.</Alert>}
      <Button type="submit" variant="primary" block disabled={!typed.trim()}>Open queue</Button>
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
