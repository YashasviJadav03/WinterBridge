import { useEffect, useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { isAuthConfigured, useAuth } from '../auth/amplify';

export function LoginPage() {
  const { isAuthenticated, role, login } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (isAuthenticated && role) {
      navigate(role === 'coordinator' ? '/overview' : '/volunteer', { replace: true });
    }
  }, [isAuthenticated, role, navigate]);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const role = await login(email.trim(), password);
      navigate(role === 'coordinator' ? '/overview' : '/volunteer', { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Sign-in failed.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-[#F5F7FA] p-4">
      <div className="w-full max-w-md bg-white rounded-lg border border-slate-200 p-6 space-y-4">
        <div>
          <h1 className="text-2xl font-semibold text-[#182B3A]">WinterBridge</h1>
          <p className="text-sm text-slate-600 mt-1">
            Sign in with your coordinator or volunteer account.
          </p>
        </div>

        <div className="text-xs px-2.5 py-1.5 rounded bg-slate-100 border border-slate-200 text-slate-700">
          Synthetic demo data · Gandhinagar fictional relief network
        </div>

        {!isAuthConfigured && (
          <div role="alert" className="text-sm bg-[#FEF3C7] text-[#B45309] p-3 rounded">
            Cognito environment variables (VITE_USER_POOL_ID, VITE_USER_POOL_CLIENT_ID) are not configured.
          </div>
        )}

        {error && (
          <div role="alert" className="text-sm bg-[#FEE4E2] text-[#B42318] p-3 rounded">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label htmlFor="email" className="block text-sm font-medium text-[#182B3A] mb-1">
              Email
            </label>
            <input
              id="email"
              type="email"
              required
              autoComplete="username"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full px-3 py-2 rounded border border-slate-300 text-sm min-h-[44px]"
            />
          </div>

          <div>
            <label htmlFor="password" className="block text-sm font-medium text-[#182B3A] mb-1">
              Password
            </label>
            <input
              id="password"
              type="password"
              required
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full px-3 py-2 rounded border border-slate-300 text-sm min-h-[44px]"
            />
          </div>

          <button
            type="submit"
            disabled={submitting || !isAuthConfigured}
            className="w-full py-2.5 px-4 rounded bg-[#245D9C] hover:bg-[#1d4b7d] text-white font-medium text-sm min-h-[44px] disabled:opacity-50"
          >
            {submitting ? 'Signing in...' : 'Sign in'}
          </button>
        </form>
      </div>
    </div>
  );
}
