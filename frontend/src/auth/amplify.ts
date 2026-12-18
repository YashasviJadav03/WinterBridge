import { Amplify } from 'aws-amplify';
import { fetchAuthSession, signIn, signOut } from 'aws-amplify/auth';
import { createContext, useContext } from 'react';
import type { UserRole } from '../types/api';

const userPoolId = import.meta.env.VITE_USER_POOL_ID ?? '';
const userPoolClientId = import.meta.env.VITE_USER_POOL_CLIENT_ID ?? '';

export const isAuthConfigured = Boolean(userPoolId && userPoolClientId);

if (isAuthConfigured) {
  Amplify.configure({
    Auth: {
      Cognito: {
        userPoolId,
        userPoolClientId,
      },
    },
  });
}

export interface AuthState {
  isAuthenticated: boolean;
  email: string | null;
  sub: string | null;
  role: UserRole | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<UserRole>;
  logout: () => Promise<void>;
}

export const AuthContext = createContext<AuthState | null>(null);

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}

export async function getAccessToken(): Promise<string | null> {
  if (!isAuthConfigured) return null;
  try {
    const session = await fetchAuthSession();
    return session.tokens?.accessToken?.toString() ?? null;
  } catch {
    return null;
  }
}

export function extractRoleFromGroups(groups: unknown): UserRole | null {
  if (Array.isArray(groups)) {
    if (groups.includes('coordinator')) return 'coordinator';
    if (groups.includes('volunteer')) return 'volunteer';
    if (groups.includes('viewer')) return 'viewer';
  }
  return null;
}

export async function performSignIn(email: string, password: string): Promise<{
  email: string;
  sub: string;
  role: UserRole;
}> {
  let res;
  try {
    res = await signIn({ username: email, password });
  } catch (err) {
    if (err instanceof Error && err.message.includes('already a signed in user')) {
      await signOut().catch(() => {});
      res = await signIn({ username: email, password });
    } else {
      throw err;
    }
  }
  if (!res.isSignedIn) {
    throw new Error('Sign-in requires additional verification.');
  }
  const session = await fetchAuthSession();
  const payload = session.tokens?.accessToken?.payload ?? {};
  const role = extractRoleFromGroups(payload['cognito:groups']);
  if (!role) {
    await signOut();
    throw new Error('Account has no assigned WinterBridge role.');
  }
  return {
    email,
    sub: String(payload.sub ?? ''),
    role,
  };
}

export async function performSignOut(): Promise<void> {
  if (isAuthConfigured) {
    await signOut();
  }
}
