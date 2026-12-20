// Minimal in-memory IndexedDB mock for Vitest (zero external test dependencies).

function clone(value) {
  return value === undefined ? undefined : structuredClone(value);
}

class MockStore {
  constructor(name, keyPath) {
    this.name = name;
    this.keyPath = keyPath;
    this.data = new Map();
    this.indexes = new Set();
  }

  createIndex(name) {
    this.indexes.add(name);
  }
}

class MockRequest {
  constructor() {
    this.result = undefined;
    this.error = null;
    this.onsuccess = null;
    this.onerror = null;
  }

  resolve(value) {
    this.result = value;
    queueMicrotask(() => {
      if (typeof this.onsuccess === 'function') this.onsuccess({ target: this });
    });
  }
}

class MockTransaction {
  constructor(db, storeNames) {
    this.db = db;
    this.storeNames = Array.isArray(storeNames) ? storeNames : [storeNames];
    this.pending = 0;
    this.completed = false;
    this.oncomplete = null;
    this.onerror = null;
    this.onabort = null;
    this.error = null;
    queueMicrotask(() => this._checkComplete());
  }

  _track(req) {
    this.pending += 1;
    return (val) => {
      req.result = val;
      queueMicrotask(() => {
        if (typeof req.onsuccess === 'function') req.onsuccess({ target: req });
        this.pending -= 1;
        this._checkComplete();
      });
    };
  }

  _checkComplete() {
    if (!this.completed && this.pending === 0) {
      this.completed = true;
      if (typeof this.oncomplete === 'function') this.oncomplete({ target: this });
    }
  }

  objectStore(name) {
    const store = this.db.stores.get(name);
    if (!store) throw new Error(`Object store '${name}' not found.`);
    const tx = this;
    return {
      put(value) {
        const req = new MockRequest();
        const done = tx._track(req);
        const key = value[store.keyPath];
        store.data.set(key, clone(value));
        done(key);
        return req;
      },
      get(key) {
        const req = new MockRequest();
        const done = tx._track(req);
        done(clone(store.data.get(key)));
        return req;
      },
      getAll() {
        const req = new MockRequest();
        const done = tx._track(req);
        done(Array.from(store.data.values(), (entry) => clone(entry)));
        return req;
      },
      delete(key) {
        const req = new MockRequest();
        const done = tx._track(req);
        store.data.delete(key);
        done(undefined);
        return req;
      },
      clear() {
        const req = new MockRequest();
        const done = tx._track(req);
        store.data.clear();
        done(undefined);
        return req;
      },
    };
  }
}

class MockDatabase {
  constructor(name) {
    this.name = name;
    this.stores = new Map();
    this.onversionchange = null;
  }

  get objectStoreNames() {
    const stores = this.stores;
    return {
      contains(name) {
        return stores.has(name);
      },
    };
  }

  createObjectStore(name, { keyPath }) {
    const store = new MockStore(name, keyPath);
    this.stores.set(name, store);
    return {
      createIndex(idxName) {
        store.createIndex(idxName);
      },
    };
  }

  transaction(storeNames) {
    return new MockTransaction(this, storeNames);
  }

  close() {}
}

export function installMockIndexedDB() {
  const databases = new Map();
  const mockIdb = {
    open(name) {
      const req = new MockRequest();
      queueMicrotask(() => {
        const isNew = !databases.has(name);
        const db = isNew ? new MockDatabase(name) : databases.get(name);
        databases.set(name, db);
        req.result = db;
        if (isNew && typeof req.onupgradeneeded === 'function') {
          req.onupgradeneeded({ target: req });
        }
        if (typeof req.onsuccess === 'function') {
          req.onsuccess({ target: req });
        }
      });
      return req;
    },
    deleteDatabase(name) {
      databases.delete(name);
    },
  };
  Object.defineProperty(globalThis, 'indexedDB', {
    value: mockIdb,
    configurable: true,
    writable: true,
  });
  return mockIdb;
}
