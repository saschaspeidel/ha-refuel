/**
 * Receive the log from Home Assistant. The page and all cards share one subscription.
 *
 * Author: Sascha Speidel
 * Created: 2026-12-31
 */

const RETRY_DELAY = 3000;

/** The subscription of every connection, there is usually only one. */
const subscriptions = new WeakMap();

/**
 * Call a function with the log, now and after every change.
 *
 * @param {object} connection hass.connection
 * @param {(data: object) => void} listener
 * @returns {() => void} Function that ends it.
 */
export function subscribeLog(connection, listener) {
  let subscription = subscriptions.get(connection);
  if (!subscription) {
    subscription = new LogSubscription(connection);
    subscriptions.set(connection, subscription);
  }
  return subscription.add(listener);
}

class LogSubscription {
  #connection;
  #listeners = new Set();
  #data = null;
  #unsubscribe = null;
  #retryTimer = null;
  // Increases with every new subscription, so that outdated ones can be noticed.
  #id = 0;
  #onReady = () => this.#subscribe();

  constructor(connection) {
    this.#connection = connection;
  }

  add(listener) {
    // The same function can be added twice, so every call gets an object of its own.
    const item = { listener };
    this.#listeners.add(item);
    if (this.#listeners.size === 1) {
      // The library would subscribe again itself, but gives up if Refuel is not
      // ready yet after a restart of Home Assistant.
      this.#connection.addEventListener("ready", this.#onReady);
      this.#subscribe();
    } else if (this.#data) {
      listener(this.#data);
    }
    return () => {
      if (this.#listeners.delete(item) && !this.#listeners.size) {
        this.#connection.removeEventListener("ready", this.#onReady);
        this.#cancel();
        this.#data = null;
      }
    };
  }

  #cancel() {
    this.#id += 1;
    clearTimeout(this.#retryTimer);
    this.#unsubscribe?.().catch(() => undefined);
    this.#unsubscribe = null;
  }

  async #subscribe() {
    this.#cancel();
    const id = this.#id;
    try {
      const unsubscribe = await this.#connection.subscribeMessage(
        (data) => {
          if (id === this.#id) {
            this.#data = data;
            this.#listeners.forEach(({ listener }) => listener(data));
          }
        },
        { type: "refuel/subscribe" },
        { resubscribe: false },
      );
      if (id === this.#id) {
        this.#unsubscribe = unsubscribe;
      } else {
        await unsubscribe();
      }
    } catch {
      if (id === this.#id) {
        this.#retryTimer = setTimeout(() => this.#subscribe(), RETRY_DELAY);
      }
    }
  }
}
