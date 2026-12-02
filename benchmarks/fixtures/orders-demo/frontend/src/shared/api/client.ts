export const api = {
  get: (path: string) => fetch(path),
  post: (path: string, body: object) => fetch(path, { method: "POST", body: JSON.stringify(body) }),
  put: (path: string, body: object) => fetch(path, { method: "PUT", body: JSON.stringify(body) }),
};
