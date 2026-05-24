import axios from 'axios'

const ACCESS_KEY = 'zo_access'
const REFRESH_KEY = 'zo_refresh'

export const tokens = {
  get access() { return localStorage.getItem(ACCESS_KEY) },
  get refresh() { return localStorage.getItem(REFRESH_KEY) },
  set(access, refresh) {
    if (access) localStorage.setItem(ACCESS_KEY, access)
    if (refresh) localStorage.setItem(REFRESH_KEY, refresh)
  },
  clear() {
    localStorage.removeItem(ACCESS_KEY)
    localStorage.removeItem(REFRESH_KEY)
  },
}

export const api = axios.create({
  baseURL: '/api',
  timeout: 30000,
})

api.interceptors.request.use((config) => {
  const t = tokens.access
  if (t) config.headers.Authorization = `Bearer ${t}`
  return config
})

let refreshing = null

api.interceptors.response.use(
  (r) => r,
  async (error) => {
    const original = error.config
    if (
      error.response?.status === 401 &&
      !original._retry &&
      tokens.refresh &&
      !original.url?.includes('/auth/token/')
    ) {
      original._retry = true
      try {
        refreshing = refreshing || axios.post('/api/auth/token/refresh/', { refresh: tokens.refresh })
        const { data } = await refreshing
        refreshing = null
        tokens.set(data.access, null)
        original.headers.Authorization = `Bearer ${data.access}`
        return api(original)
      } catch (e) {
        refreshing = null
        tokens.clear()
        window.location.href = '/login'
      }
    }
    return Promise.reject(error)
  },
)
