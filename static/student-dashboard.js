/* DevTrack live dashboard — all values come from authenticated SQLite-backed API. */
(() => {
  'use strict';

  const icons = { devops: '🚀', scm: '📁', git: '🌿', cicd: '⚙️' };
  const badgeDefinitions = [
    ['first_steps', 'First Steps', '🎯', 'Complete one module'],
    ['learning_explorer', 'Learning Explorer', '📚', 'Complete two modules'],
    ['quiz_champion', 'Quiz Champion', '🏅', 'Score 80% or higher in a quiz'],
    ['xp_champion', 'XP Champion', '⚡', 'Earn 500 XP'],
    ['devops_master', 'DevOps Master', '🏆', 'Complete all four modules']
  ];

  const byId = id => document.getElementById(id);
  const setText = (id, value) => {
    const element = byId(id);
    if (element) element.textContent = value;
  };
  const safeNumber = value => Number.isFinite(Number(value)) ? Number(value) : 0;
  const percent = value => Math.max(0, Math.min(100, safeNumber(value)));

  function render(data) {
    const xp = Math.max(0, safeNumber(data.total_xp));
    const level = Math.max(1, safeNumber(data.level));
    const modules = Array.isArray(data.modules) ? data.modules : [];
    const badges = Array.isArray(data.badges) ? data.badges : [];

    setText('xp', xp);
    setText('level', level);
    setText('completed', `${safeNumber(data.completed_modules)}/${modules.length}`);
    setText('overall', `${percent(data.overall_progress)}%`);
    setText('levelText', `Level ${level}`);
    setText('nextLevelText', `${100 - xp % 100} XP needed to reach Level ${level + 1}`);
    const levelBar = byId('levelProgress');
    if (levelBar) levelBar.style.width = `${xp % 100}%`;

    const moduleList = byId('moduleList');
    if (moduleList) {
      moduleList.replaceChildren();
      for (const module of modules) {
        const card = document.createElement('div');
        card.className = 'sd-card sd-module-card';
        const icon = document.createElement('div');
        icon.className = 'sd-module-icon';
        icon.textContent = icons[module.module_id] || '📖';
        const title = document.createElement('h3');
        title.textContent = module.name || module.module_id;
        const status = document.createElement('p');
        status.className = 'sd-module-status';
        status.textContent = module.completed ? 'Completed' : percent(module.progress) ? 'In Progress' : 'Not Started';
        const completion = document.createElement('div');
        completion.className = 'sd-module-percent';
        completion.textContent = `${percent(module.progress)}% Completed`;
        const bar = document.createElement('div');
        bar.className = 'sd-progress';
        const fill = document.createElement('div');
        fill.className = 'sd-progress-fill';
        fill.style.width = `${percent(module.progress)}%`;
        bar.append(fill);
        card.append(icon, title, status, completion, bar);
        if (module.best_quiz_score !== null && module.best_quiz_score !== undefined) {
          const quiz = document.createElement('p');
          quiz.className = 'sd-muted';
          quiz.textContent = `Best quiz: ${module.best_quiz_score}/${module.quiz_total}`;
          card.append(quiz);
        }
        moduleList.append(card);
      }
    }

    const badgeList = byId('badgeList');
    if (badgeList) {
      badgeList.replaceChildren();
      let unlocked = 0;
      for (const [key, title, icon, description] of badgeDefinitions) {
        const earned = badges.includes(key);
        if (earned) unlocked += 1;
        const card = document.createElement('div');
        card.className = `sd-card sd-badge-card ${earned ? 'sd-unlocked' : 'sd-locked'}`;
        const symbol = document.createElement('div');
        symbol.className = 'sd-badge-icon';
        symbol.textContent = earned ? icon : '🔒';
        const heading = document.createElement('h3');
        heading.textContent = title;
        const descriptionEl = document.createElement('p');
        descriptionEl.textContent = description;
        const state = document.createElement('p');
        state.textContent = earned ? 'Unlocked ✓' : 'Locked';
        card.append(symbol, heading, descriptionEl, state);
        badgeList.append(card);
      }
      setText('badgeCount', `${unlocked}/${badgeDefinitions.length} Badges Unlocked`);
    }
    const label = document.querySelector('.sd-demo-label');
    if (label) label.textContent = `Live Progress · ${data.username || 'Student'}`;
  }

  async function loadDashboard() {
    const label = document.querySelector('.sd-demo-label');
    if (label) label.textContent = 'Loading progress…';
    try {
      const response = await fetch('/api/me/progress', {
        method: 'GET', credentials: 'same-origin', headers: { Accept: 'application/json' }
      });
      if (response.status === 401) {
        window.location.assign('/login');
        return;
      }
      if (!response.ok) throw new Error(`Progress API HTTP ${response.status}`);
      render(await response.json());
    } catch (error) {
      if (label) label.textContent = 'Progress unavailable — check server logs';
      console.error('Could not load DevTrack progress', error);
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', loadDashboard);
  } else {
    loadDashboard();
  }
})();
