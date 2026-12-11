import { describe, expect, it } from 'vitest';
import { extractSetPasswordToken } from '../setPasswordToken';

describe('extractSetPasswordToken (D11-06)', () => {
  it('loeb koodi fragmendist ja eemaldab selle aadressist', () => {
    expect(extractSetPasswordToken('/set-password', '?reset=1&lang=et', '#token=abc')).toEqual({
      token: 'abc', cleanUrl: '/set-password?reset=1&lang=et',
    });
  });
  it('vana link: kood päringus, eemaldatakse, ülejäänu jääb', () => {
    expect(extractSetPasswordToken('/set-password', '?token=abc&lang=en', '')).toEqual({
      token: 'abc', cleanUrl: '/set-password?lang=en',
    });
  });
  it('fragment võidab päringut', () => {
    expect(extractSetPasswordToken('/set-password', '?token=vana', '#token=uus').token).toBe('uus');
  });
  it('koodita aadressi ei muudeta', () => {
    expect(extractSetPasswordToken('/set-password', '?lang=et', '')).toEqual({ token: '', cleanUrl: null });
  });
});
