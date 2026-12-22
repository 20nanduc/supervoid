/** Client-side loopback restriction; the local server also enforces its exact Host and Origin. */
export function isLocalPortalOrigin(origin: string): boolean {
  const match = /^http:\/\/127\.0\.0\.1:([1-9][0-9]{3,4})$/.exec(origin)
  if (!match) return false
  const port = Number(match[1])
  return port >= 1024 && port <= 65535
}
