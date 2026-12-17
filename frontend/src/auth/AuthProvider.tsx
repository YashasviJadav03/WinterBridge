import { useEffect, useState, type ReactNode } from 'react';
import { fetchAuthSession } from 'aws-amplify/auth';
import { setTokenProvider } from '../api/client';
import type { UserRole } from '../types/api';
import {
  AuthContext,
  extractRoleFromGroups,
  getAccessToken,
  isAuthConfigured,
  performSignIn,
  performSignOut,
} from './amplify';

export function AuthProvider({ children }: { children: ReactNode }) {
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [email, setEmail] = useState<string | null>(null);
  const [sub, setSub] = useState<string | null>(null);
  const [role, setRole] = useState<UserRole | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setTokenProvider(getAccessToken);
    if (!isAuthConfigured) {
      setLoading(false);
      return;
    }
    fetchAuthSession()
      .then((session) => {
        const payload = session.tokens?.accessToken?.payload;
        const parsedRole = extractRoleFromGroups(payload?.['cognito:groups']);
        if (payload && parsedRole) {
          setIsAuthenticated(true);
          setSub(String(payload.sub ?? ''));
          setEmail(String(payload.username ?? 'user'));
          setRole(parsedRole);
        }
      })
      .catch(() => {
        // Not signed in
      })
      .finally(() => setLoading(false));
  }, []);

  const login = async (userEmail: string, password: string): Promise<UserRole> => {
    const res = await performSignIn(userEmail, password);
    setIsAuthenticated(true);
    setEmail(res.email);
    setSub(res.sub);
    setRole(res.role);
    return res.role;
  };

  const logout = async () => {
    await performSignOut();
    setIsAuthenticated(false);
    setEmail(null);
    setSub(null);
    setRole(null);
  };

  return (
    <AuthContext.Provider
      value={{ isAuthenticated, email, sub, role, loading, login, logout }}
    >
      {children}
    </AuthContext.Provider>
  );
}
