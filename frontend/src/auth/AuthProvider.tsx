import { createContext, useCallback, useEffect, useState } from "react";
import type { ReactNode } from "react";
import {
  fetchAuthSession,
  fetchUserAttributes,
  getCurrentUser,
  signOut,
} from "aws-amplify/auth";
import { unauthorizedEvent } from "../api/client";
import { errorMessage } from "../lib/errors";

type User = {
  id: string;
  name: string;
  email: string;
  role: "teacher" | "student";
};
type AuthState = {
  user: User | null;
  loading: boolean;
  error: string;
  refresh: () => Promise<void>;
  logout: () => Promise<void>;
};
export const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const refresh = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      if (import.meta.env.DEV && import.meta.env.VITE_MOCK === "1") {
        const mock = await import("../mock/fixtures");
        setUser(mock.isSignedOut() ? null : mock.getUser());
        return;
      }
      const [current, session, attributes] = await Promise.all([
        getCurrentUser(),
        fetchAuthSession(),
        fetchUserAttributes(),
      ]);
      if (!session.tokens?.accessToken) {
        setUser(null);
        return;
      }
      const groups = session.tokens.accessToken.payload["cognito:groups"];
      setUser({
        id: current.userId,
        name: attributes.name || attributes.email || "Thành viên",
        email: attributes.email || "",
        role:
          Array.isArray(groups) && groups.includes("teacher")
            ? "teacher"
            : "student",
      });
    } catch (error) {
      setUser(null);
      if (!(
        error instanceof Error &&
        ["UserUnAuthenticatedException", "NotAuthorizedException"].includes(
          error.name,
        )
      )) {
        setError(errorMessage(error));
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
    const expire = () => {
      setUser(null);
      setError("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.");
    };
    window.addEventListener(unauthorizedEvent, expire);
    return () => window.removeEventListener(unauthorizedEvent, expire);
  }, [refresh]);

  async function logout() {
    if (import.meta.env.DEV && import.meta.env.VITE_MOCK === "1") {
      const mock = await import("../mock/fixtures");
      mock.logout();
    } else await signOut();
    setUser(null);
  }

  return (
    <AuthContext.Provider value={{ user, loading, error, refresh, logout }}>
      {children}
    </AuthContext.Provider>
  );
}
