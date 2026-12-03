const steps = [...document.querySelectorAll('[data-stage]')];
const panels = [...document.querySelectorAll('[data-panel]')];

function showStage(key) {
  const active = panels.find(panel => panel.dataset.panel === key);
  if (!active) return;
  panels.forEach(panel => { panel.hidden = panel !== active; });
  steps.forEach(step => {
    step.setAttribute('aria-current', String(step.dataset.stage === key));
  });
}
function syncLocation() {
  const step = steps.find(link => link.hash === location.hash);
  showStage(step ? step.dataset.stage : 'draft');
}
steps.forEach(step => step.addEventListener('click', event => {
  if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  showStage(step.dataset.stage);
  history.replaceState(null, '', step.hash);
}));
window.addEventListener('hashchange', syncLocation);
syncLocation();

const viewer = document.querySelector('#viewer');
for (const link of document.querySelectorAll('a.zoom')) {
  link.addEventListener('click', event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || typeof viewer.showModal !== 'function') return;
    event.preventDefault();
    const figure = link.closest('figure');
    const original = figure.querySelector('img');
    const image = document.querySelector('#viewer-img');
    image.src = original.src;
    image.alt = original.alt;
    document.querySelector('#viewer-name').textContent = figure.querySelector('figcaption').firstChild.textContent.trim();
    viewer.showModal();
    viewer.querySelector('.viewer-body').scrollTo(0, 0);
  });
}
viewer.addEventListener('click', event => {
  if (event.target === viewer) viewer.close();
});
