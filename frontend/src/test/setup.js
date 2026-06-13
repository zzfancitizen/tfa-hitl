import '@testing-library/jest-dom/vitest'

// Mock crypto.randomUUID for tests
if (!globalThis.crypto) {
  globalThis.crypto = {}
}
if (!globalThis.crypto.randomUUID) {
  let counter = 0
  globalThis.crypto.randomUUID = () => `test-uuid-${++counter}`
}
