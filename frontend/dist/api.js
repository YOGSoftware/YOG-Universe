/** The education service is authoritative for accounts, review states and credits. */
export class APIError extends Error {
  constructor(message, { status = 0, code = 'network_error', requestId = null, fields = [] } = {}) {
    super(message);
    this.name = 'APIError';
    this.status = status;
    this.code = code;
    this.requestId = requestId;
    this.fields = fields;
  }
}

export function normalizeBaseUrl(value = '') {
  const input = String(value).trim();
  if (!input) return '';
  let url;
  try { url = new URL(input); } catch { throw new APIError('Enter a complete backend URL, such as https://school.example.org.', { code: 'invalid_url' }); }
  const local = ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname);
  if (!['http:', 'https:'].includes(url.protocol) || (url.protocol === 'http:' && !local)) {
    throw new APIError('Use HTTPS for your school backend. HTTP is supported only for a local demonstration.', { code: 'invalid_url' });
  }
  if (url.username || url.password || url.search || url.hash) {
    throw new APIError('The backend URL cannot contain credentials, a query, or a fragment.', { code: 'invalid_url' });
  }
  return url.href.replace(/\/+$/, '');
}

const segment = value => encodeURIComponent(String(value));
const PAGE_SIZE = 100;
const MAX_ITEMS = 10000;

export class EducationAPI {
  constructor(baseUrl = '', token = '') {
    this.baseUrl = normalizeBaseUrl(baseUrl);
    this.token = token;
    this.timeoutMs = 15000;
    this.pendingKeys = new Map();
  }

  async request(path, { method = 'GET', body, idempotent = false, authenticate = true } = {}) {
    const serialized = body === undefined ? undefined : JSON.stringify(body);
    const fingerprint = idempotent ? `${method}:${path}:${serialized ?? ''}` : null;
    const headers = { Accept: 'application/json' };
    if (serialized !== undefined) headers['Content-Type'] = 'application/json';
    if (authenticate && this.token) headers.Authorization = `Bearer ${this.token}`;
    if (idempotent) {
      if (!this.pendingKeys.has(fingerprint)) this.pendingKeys.set(fingerprint, crypto.randomUUID());
      headers['Idempotency-Key'] = this.pendingKeys.get(fingerprint);
    }
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), this.timeoutMs);
    try {
      const response = await fetch(`${this.baseUrl}${path}`, {
        method, headers, body: serialized, signal: controller.signal,
        credentials: 'omit', cache: 'no-store', redirect: 'error',
      });
      let data = null;
      if (response.status !== 204) {
        try { data = await response.json(); } catch {
          if (!response.ok && response.status < 500 && fingerprint) this.pendingKeys.delete(fingerprint);
          throw new APIError('The backend returned an unreadable response. Check the backend address and try again.', {
            status: response.status, code: 'invalid_response', requestId: response.headers.get('X-Request-ID'),
          });
        }
      }
      if (!response.ok) {
        if (response.status < 500 && fingerprint) this.pendingKeys.delete(fingerprint);
        const detail = typeof data?.detail === 'string' ? data.detail : null;
        const message = data?.error?.message || detail || {
          401: 'Please sign in again. Your session has expired.',
          403: 'Your account does not have permission for this action.',
          429: 'Too many attempts. Please wait a moment and try again.',
        }[response.status] || 'The backend could not complete this request. Please try again.';
        throw new APIError(message, {
          status: response.status, code: data?.error?.code || `http_${response.status}`,
          fields: data?.error?.fields || [], requestId: data?.request_id || response.headers.get('X-Request-ID'),
        });
      }
      if (fingerprint) this.pendingKeys.delete(fingerprint);
      return data;
    } catch (error) {
      if (error instanceof APIError) throw error;
      if (controller.signal.aborted) throw new APIError('The backend took too long to respond. Try again; your submission will not be duplicated.', { code: 'timeout' });
      throw new APIError('Could not reach the education backend. Check its address, connection, and allowed website origin, then try again.', { code: 'network_error' });
    } finally {
      clearTimeout(timer);
    }
  }

  async paginated(path, arrays = ['items']) {
    let result;
    for (let offset = 0; offset <= MAX_ITEMS; offset += PAGE_SIZE) {
      const page = await this.request(`${path}?limit=${PAGE_SIZE}&offset=${offset}`);
      if (!page || arrays.some(key => !Array.isArray(page[key]))) {
        throw new APIError('The backend returned an unexpected list format.', { code: 'invalid_response' });
      }
      if (!result) result = { ...page, ...Object.fromEntries(arrays.map(key => [key, []])) };
      for (const key of arrays) {
        result[key].push(...page[key]);
        if (result[key].length > MAX_ITEMS) {
          throw new APIError('This account has more records than this view can load. Ask your school administrator for an export.', { code: 'record_limit' });
        }
      }
      if (arrays.every(key => page[key].length < PAGE_SIZE)) return result;
    }
    throw new APIError('The backend did not finish returning records. Please contact your school administrator.', { code: 'record_limit' });
  }

  async login(email, password) {
    const result = await this.request('/v1/auth/login', { method: 'POST', body: { email, password }, authenticate: false });
    if (!result?.access_token || !result?.user) throw new APIError('The backend did not return a valid sign-in session.', { code: 'invalid_response' });
    this.token = result.access_token;
    this.pendingKeys.clear();
    return result;
  }

  async logout() {
    try { return await this.request('/v1/auth/logout', { method: 'POST' }); }
    finally { this.token = ''; this.pendingKeys.clear(); }
  }

  me() { return this.request('/v1/auth/me'); }
  policy() { return this.request('/v1/policy', { authenticate: false }); }
  courses() { return this.paginated('/v1/courses'); }
  course(id) { return this.request(`/v1/courses/${segment(id)}`); }
  enroll(id) { return this.request(`/v1/courses/${segment(id)}/enroll`, { method: 'POST', idempotent: true }); }
  async submit(lessonId, response) {
    const text = String(response).trim();
    if (text.length < 20 || text.length > 20000) throw new APIError('Your response must contain 20 to 20,000 characters.', { code: 'invalid_response_length' });
    const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
    const artifact_sha256 = [...new Uint8Array(bytes)].map(value => value.toString(16).padStart(2, '0')).join('');
    return this.request(`/v1/lessons/${segment(lessonId)}/submissions`, {
      method: 'POST', idempotent: true, body: { response: text, artifact_sha256 },
    });
  }
  wallet() { return this.request('/v1/wallet'); }
  transactions() { return this.paginated('/v1/wallet/transactions'); }
  journey() { return this.paginated('/v1/journey', ['items', 'enrollments']); }
  teaching() { return this.paginated('/v1/teaching/overview', ['courses', 'submissions']); }
  createCourse({ title, description, domain }) { return this.request('/v1/courses', { method: 'POST', idempotent: true, body: { title, description, domain } }); }
  addLesson(courseId, { title, content, assessment_prompt, rubric, position }) {
    return this.request(`/v1/courses/${segment(courseId)}/lessons`, { method: 'POST', idempotent: true, body: { title, content, assessment_prompt, rubric, position } });
  }
  work(id) { return this.request(`/v1/works/${segment(id)}`); }
  settle(id) { return this.request(`/v1/works/${segment(id)}/settle`, { method: 'POST' }); }
  allWorks() { return this.paginated('/v1/works'); }
  review(id, { verdict, rationale, content_hash }) {
    return this.request(`/v1/works/${segment(id)}/reviews`, { method: 'POST', idempotent: true, body: { verdict, rationale, content_hash, independent: true } });
  }
  publish(courseId) { return this.request(`/v1/courses/${segment(courseId)}/publish`, { method: 'POST' }); }
}
