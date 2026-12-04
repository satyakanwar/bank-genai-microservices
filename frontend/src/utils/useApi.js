import { useCallback, useEffect, useState } from 'react'
import api, { errorMessage } from '../api/client'

/**
 * Fetch one or more endpoints; returns { data, loading, error, reload }.
 * With several endpoints, each one degrades independently: a failing endpoint falls back to
 * its initial value (or to a non-error JSON body, e.g. an aggregated 503 health report),
 * and the first failure is reported in `error` while the rest of the page still renders.
 */
export function useApi(urls, { initial = null, skip = false } = {}) {
  const many = Array.isArray(urls)
  const list = many ? urls : [urls]
  const key = list.join('|')
  const [state, setState] = useState({ data: initial, loading: !skip, error: null })

  const load = useCallback(async () => {
    setState((s) => ({ ...s, loading: true, error: null }))
    const settled = await Promise.allSettled(list.map((u) => api.get(u).then((r) => r.data)))
    let firstError = null
    const results = settled.map((res, i) => {
      if (res.status === 'fulfilled') return res.value
      const body = res.reason?.response?.data
      firstError = firstError || `${list[i].split('?')[0]}: ${errorMessage(res.reason)}`
      if (body && typeof body === 'object' && !body.error) return body
      return many ? initial?.[i] : initial
    })
    setState({ data: many ? results : results[0], loading: false, error: firstError })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key])

  useEffect(() => { if (!skip) load() }, [load, skip])
  return { ...state, reload: load }
}
