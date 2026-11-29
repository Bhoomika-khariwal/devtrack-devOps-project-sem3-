/* DevTrack: authenticated progress requests, with Flask-WTF CSRF support. */
window.DevTrackSync = Object.freeze({
  async request(url, method = 'GET', payload = null) {
    const token = document.querySelector('meta[name="csrf-token"]')?.content;
    const response = await fetch(url, {
      method,
      credentials: 'same-origin',
      headers: {
        'Accept': 'application/json',
        ...(payload !== null ? {'Content-Type': 'application/json', 'X-CSRFToken': token || ''} : {})
      },
      ...(payload !== null ? {body: JSON.stringify(payload)} : {})
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
    return data;
  },
  getLessons(moduleId) {
    return this.request(`/api/me/lessons/${encodeURIComponent(moduleId)}`);
  },
  saveLesson(moduleId, section_key, completed) {
    return this.request(`/api/me/lessons/${encodeURIComponent(moduleId)}`, 'POST', {section_key, completed});
  },
  submitQuiz(moduleId, answers) {
    return this.request(`/api/me/quizzes/${encodeURIComponent(moduleId)}`, 'POST', {answers});
  }
});
