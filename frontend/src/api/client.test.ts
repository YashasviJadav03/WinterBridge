import { describe, expect, it } from 'vitest';
import { ApiClientError, mapUiErrorMessage } from './client';
import { extractRoleFromGroups } from '../auth/amplify';

describe('API error mapping', () => {
  it('maps 409 conflict codes to required UI copy', () => {
    expect(
      mapUiErrorMessage(
        new ApiClientError(409, {
          code: 'ALREADY_CLAIMED',
          message: 'Claimed',
          requestId: 'r1',
        }),
      ),
    ).toBe('Already claimed or changed. Refreshing available deliveries.');

    expect(
      mapUiErrorMessage(
        new ApiClientError(409, {
          code: 'NEEDS_REDIRECT',
          message: 'Redirect',
          requestId: 'r2',
        }),
      ),
    ).toBe('Some goods are already on the way. Redirect them first.');

    expect(
      mapUiErrorMessage(
        new ApiClientError(503, {
          code: 'RETRY_LATER',
          message: 'Busy',
          requestId: 'r3',
        }),
      ),
    ).toBe('Busy right now. Try again.');
  });
});

describe('Role extraction from Cognito groups', () => {
  it('extracts coordinator, volunteer, or viewer', () => {
    expect(extractRoleFromGroups(['coordinator'])).toBe('coordinator');
    expect(extractRoleFromGroups(['volunteer'])).toBe('volunteer');
    expect(extractRoleFromGroups(['viewer'])).toBe('viewer');
    expect(extractRoleFromGroups([])).toBeNull();
  });
});
