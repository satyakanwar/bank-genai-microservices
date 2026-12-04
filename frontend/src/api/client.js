import axios from 'axios'

const TOKEN_KEY = 'aria_token'

export const tokenStore = {
  get: () => sessionStorage.getItem(TOKEN_KEY),
  set: (t) => sessionStorage.setItem(TOKEN_KEY, t),
  clear: () => sessionStorage.removeItem(TOKEN_KEY),
}

const api = axios.create({ baseURL: import.meta.env.VITE_API_BASE_URL || '/api', timeout: 90000 })

api.interceptors.request.use((config) => {
  const token = tokenStore.get()
  if (token) config.headers.Authorization = `Bearer ${token}`
  config.headers['X-Correlation-ID'] = crypto.randomUUID()
  return config
})

api.interceptors.response.use(
  (r) => r,
  (error) => {
    const status = error.response?.status
    if (status === 401 && tokenStore.get() && !error.config.url.includes('/auth/login')) {
      tokenStore.clear()
      window.dispatchEvent(new Event('auth:expired'))
    }
    return Promise.reject(error)
  },
)

/** Extract a human-readable message from the gateway's JSON error envelope. */
export function errorMessage(err, fallback = 'Something went wrong') {
  const e = err?.response?.data?.error
  if (e?.details && Array.isArray(e.details) && e.details.length) {
    return e.details.map((d) => `${(d.loc || []).slice(-1)[0]}: ${d.msg}`).join('; ')
  }
  return e?.message || err?.message || fallback
}

export const newRequestId = () => `web-${crypto.randomUUID().replace(/-/g, '').slice(0, 24)}`

export default api
