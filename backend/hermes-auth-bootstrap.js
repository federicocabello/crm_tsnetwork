/* Keep the existing SPA authenticated without exposing tokens to other origins. */
(() => {
  'use strict';
  const key = "B!1w6NAt1T^%kvhUI*S^rC";
  const originalFetch = window.fetch.bind(window);
  const token = () => window.localStorage.getItem(key);
  const setSession = (value) => value ? originalFetch('/api/session-cookie', {
    method: 'POST', credentials: 'same-origin', headers: {Authorization: 'Bearer ' + value}
  }).catch(() => undefined) : Promise.resolve();
  const ready = setSession(token());
  window.fetch = function(input, init = {}) {
    const target = new URL(input instanceof Request ? input.url : String(input), window.location.href);
    if (target.origin !== window.location.origin || !target.pathname.startsWith('/api/')) {
      return originalFetch(input, init);
    }
    const headers = new Headers(input instanceof Request ? input.headers : undefined);
    new Headers(init.headers || {}).forEach((value, name) => headers.set(name, value));
    const access = token();
    if (access && !headers.has('Authorization')) headers.set('Authorization', 'Bearer ' + access);
    return ready.then(() => originalFetch(input, {...init, headers, credentials: init.credentials || 'same-origin'}));
  };
  const removeItem = Storage.prototype.removeItem;
  Storage.prototype.removeItem = function(name) {
    const access = this === window.localStorage && name === key ? token() : null;
    const result = removeItem.call(this, name);
    if (access) originalFetch('/api/session-cookie', {
      method: 'DELETE', credentials: 'same-origin', headers: {Authorization: 'Bearer ' + access}
    }).catch(() => undefined);
    return result;
  };
})();
