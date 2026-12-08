type Health = {
  status: 'ok'
  version: string
}

export async function fetchHealth(signal: AbortSignal): Promise<Health> {
  const response = await fetch('/api/health', { signal, cache: 'no-store' })
  if (!response.ok) {
    throw new Error(`Health request failed with status ${response.status}`)
  }

  const body: unknown = await response.json()
  if (
    typeof body !== 'object' ||
    body === null ||
    !('status' in body) ||
    body.status !== 'ok' ||
    !('version' in body) ||
    typeof body.version !== 'string'
  ) {
    throw new Error('Invalid health response')
  }

  return { status: body.status, version: body.version }
}
