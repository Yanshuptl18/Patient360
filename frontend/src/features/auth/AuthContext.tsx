import React, { createContext, useContext, useState, useEffect } from 'react';
import { User, DemoRoleItem } from '../../types';
import api, { ApiError } from '../../services/api';

interface AuthContextType {
  user: User | null;
  token: string | null;
  isAuthenticated: boolean;
  loading: boolean;
  demoRoles: DemoRoleItem[];
  demoMode: boolean;
  loginAsDemo: (roleKey: string) => Promise<void>;
  login: (email: string, password: string) => Promise<void>;
  requestOtp: (email: string, fullName?: string, role?: string) => Promise<{ dev_otp?: string; message: string }>;
  verifyOtp: (email: string, otp: string, fullName?: string, role?: string) => Promise<void>;
  logout: () => void;
  error: string | null;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<User | null>(null);
  const [token, setToken] = useState<string | null>(localStorage.getItem('patient360_access_token'));
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [demoRoles, setDemoRoles] = useState<DemoRoleItem[]>([]);
  const [demoMode, setDemoMode] = useState<boolean>(true);

  // Validate existing token and restore user profile
  useEffect(() => {
    const restoreSession = async () => {
      const storedToken = localStorage.getItem('patient360_access_token');
      if (!storedToken) {
        setLoading(false);
        return;
      }

      try {
        const profile = await api.auth.getMe({ timeoutMs: 4000 });
        setUser(profile);
        setToken(storedToken);
      } catch (err) {
        console.warn('Could not restore auth session:', err);
        localStorage.removeItem('patient360_access_token');
        setToken(null);
        setUser(null);
      } finally {
        setLoading(false);
      }
    };

    const fetchDemoRoles = async () => {
      try {
        const data = await api.auth.getDemoRoles();
        setDemoMode(data.demo_mode);
        setDemoRoles(data.roles);
      } catch (err) {
        console.warn('Could not fetch demo roles:', err);
      }
    };

    const handleAuthExpired = () => {
      localStorage.removeItem('patient360_access_token');
      setToken(null);
      setUser(null);
    };

    window.addEventListener('patient360:auth-expired', handleAuthExpired);
    restoreSession();
    fetchDemoRoles();
    return () => {
      window.removeEventListener('patient360:auth-expired', handleAuthExpired);
    };
  }, []);

  const requestOtp = async (email: string, fullName?: string, role?: string): Promise<{ dev_otp?: string; message: string }> => {
    setError(null);
    try {
      const data = await api.auth.requestOtp(email, fullName, role);
      return { dev_otp: data.dev_otp, message: data.message };
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : 'Error requesting verification code';
      setError(message);
      throw err;
    }
  };

  const verifyOtp = async (email: string, otp: string, fullName?: string, role?: string): Promise<void> => {
    setError(null);
    try {
      const data = await api.auth.verifyOtp(email, otp, fullName, role);
      localStorage.setItem('patient360_access_token', data.access_token);
      setToken(data.access_token);
      setUser(data.user);
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : 'Verification failed';
      setError(message);
      throw err;
    }
  };

  const login = async (email: string, password: string) => {
    setError(null);
    try {
      const data = await api.auth.login(email, password);
      localStorage.setItem('patient360_access_token', data.access_token);
      setToken(data.access_token);
      setUser(data.user);
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : 'Login failed';
      setError(message);
      throw err;
    }
  };

  const loginAsDemo = async (roleKey: string): Promise<void> => {
    setError(null);
    let attempts = 0;
    const maxAttempts = 2;

    while (attempts < maxAttempts) {
      attempts++;
      try {
        const data = await api.auth.demoLogin(roleKey);
        localStorage.setItem('patient360_access_token', data.access_token);
        setToken(data.access_token);
        setUser(data.user);
        return;
      } catch (err: unknown) {
        if (err instanceof ApiError && (err.statusCode === 502 || err.statusCode === 504)) {
          if (attempts < maxAttempts) {
            await new Promise((resolve) => setTimeout(resolve, 3000));
            continue;
          }
          const wakeErr = new Error('Cloud service is waking up from free-tier sleep. Please try once more in a few seconds.');
          setError(wakeErr.message);
          throw wakeErr;
        }
        if (attempts >= maxAttempts) {
          const message = err instanceof Error ? err.message : 'Demo login failed';
          setError(message);
          throw err;
        }
        await new Promise((resolve) => setTimeout(resolve, 2000));
      }
    }
  };

  const logout = () => {
    // Fire the server-side revocation request before clearing local state so the Authorization
    // header is still available. Local logout must succeed even if the network call fails.
    const hadToken = Boolean(token);
    if (hadToken) {
      api.auth.logout().catch((err) => {
        console.warn('Could not revoke session on the server:', err);
      });
    }
    localStorage.removeItem('patient360_access_token');
    setToken(null);
    setUser(null);
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        token,
        isAuthenticated: !!user,
        loading,
        demoRoles,
        demoMode,
        loginAsDemo,
        login,
        requestOtp,
        verifyOtp,
        logout,
        error,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = (): AuthContextType => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};
