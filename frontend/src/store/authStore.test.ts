import { beforeEach, describe, expect, it } from 'vitest';
import { getToken } from '../lib/api';
import type { LoginResponse } from '../lib/types';
import { useAuthStore } from './authStore';

const session = {
  access_token: 'test-token',
  user: { id: 1, role: 'passenger', full_name: 'Test Passenger', must_change_password: false },
} as unknown as LoginResponse;

describe('auth store', () => {
  beforeEach(() => {
    useAuthStore.setState({ user: null, checking: false });
  });

  it('keeps the user and token after a successful login', () => {
    useAuthStore.getState().acceptSession(session);
    expect(useAuthStore.getState().user).toEqual(session.user);
    expect(getToken()).toBe('test-token');
  });

  it('clears the user and token on sign out', () => {
    useAuthStore.getState().acceptSession(session);
    useAuthStore.getState().signOut();
    expect(useAuthStore.getState().user).toBeNull();
    expect(getToken()).toBeNull();
  });

  it('finishes the start-up check when there is no saved token', async () => {
    useAuthStore.setState({ checking: true });
    await useAuthStore.getState().restoreSession();
    expect(useAuthStore.getState().checking).toBe(false);
    expect(useAuthStore.getState().user).toBeNull();
  });
});
