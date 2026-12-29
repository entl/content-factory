import type { SecretStore } from "../factory/ports";

const KEY = "content-factory.owner-secret";

/** Keeps the owner secret for one browser tab, a reload of it included. */
export class SessionSecrets implements SecretStore {
  readonly #storage: Storage;

  constructor(storage: Storage) {
    this.#storage = storage;
  }

  load(): string | null {
    return this.#storage.getItem(KEY);
  }

  save(secret: string): void {
    this.#storage.setItem(KEY, secret);
  }

  clear(): void {
    this.#storage.removeItem(KEY);
  }
}
