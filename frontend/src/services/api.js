const BASE = import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000'

async function request(path, options = {}) {
  const response = await fetch(`${BASE}${path}`, options)
  const body = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(body.detail || `Request failed (${response.status})`)
  return body
}

export const api = {
  categories: () => request('/categories'),
  form: (id) => request(`/categories/${id}/form`),
  saveProfile: (payload) => request('/business/profile', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) }),
  business: (id) => request(`/business/${encodeURIComponent(id)}`),
  upload: (businessId, file) => { const form = new FormData(); form.append('business_id', businessId); form.append('file', file); return request('/documents/upload', { method: 'POST', body: form }) },
  status: (id) => request(`/documents/status?business_id=${encodeURIComponent(id)}`),
  query: (businessId, question) => request('/rag/query', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ business_id: businessId, question }) }),
}