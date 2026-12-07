/**
 * Sticky per-form Idempotency-Key store so retrying the same submission after
 * a network error or timeout reuses the exact same key, while editing the form
 * or starting a new submission after success rotates cleanly to a new key.
 */
export function createIdempotencyKeyStore(uuidFn = () => crypto.randomUUID()) {
  const entries = new Map();
  return {
    getKey(slot, prefix, payload) {
      const fingerprint = JSON.stringify(payload);
      const prev = entries.get(slot);
      if (prev && prev.fingerprint === fingerprint) {
        return prev.key;
      }
      const key = `${prefix}-${uuidFn()}`;
      entries.set(slot, { fingerprint, key });
      return key;
    },
    clear(slot) {
      entries.delete(slot);
    },
  };
}
