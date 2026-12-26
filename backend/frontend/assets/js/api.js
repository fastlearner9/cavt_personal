export const TOKEN_KEY = 'cavt-demo-access-token';

export class ApiError extends Error {
  constructor(status) {
    super(`Request failed with status ${status}.`);
    this.name = 'ApiError';
    this.status = status;
  }
}

export async function request(path, options = {}) {
  const headers = new Headers(options.headers || {});
  const token = sessionStorage.getItem(TOKEN_KEY);
  if (token) headers.set('Authorization', `Bearer ${token}`);

  const body = options.body;
  if (body !== undefined && !(body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  const response = await fetch(path.startsWith('/api/') ? path : `/api${path}`, {
    ...options,
    headers,
  });
  if (response.status === 401 && !path.endsWith('/auth/login')) {
    sessionStorage.removeItem(TOKEN_KEY);
    window.location.assign('/');
    throw new ApiError(401);
  }
  if (!response.ok) throw new ApiError(response.status);
  if (response.status === 204) return null;
  return response.json();
}

export const get = (path, options = {}) => request(path, options);
export const post = (path, body, options = {}) =>
  request(path, { ...options, method: 'POST', body: body instanceof FormData ? body : JSON.stringify(body) });
export const patch = (path, body, options = {}) =>
  request(path, { ...options, method: 'PATCH', body: JSON.stringify(body) });
export const remove = (path, options = {}) =>
  request(path, { ...options, method: 'DELETE' });
