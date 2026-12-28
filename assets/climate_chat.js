/* The browser never receives a key. All model requests go through our service. */
(() => {
  'use strict';
  const el = id => document.getElementById(id);
  const panel = el('climateChatPanel'), toggle = el('climateChatToggle');
  if (!panel || !toggle) return;
  const input = el('climateChatInput'), send = el('climateChatSend');
  const status = el('climateChatStatus'), messages = el('climateChatMessages');
  const filterIds = ['indicator','oceanIndex','region','department','subsurfaceIndex',
    'subsurfaceDepth','caudalesMapRegion','riverDepartment','riverRiver','riverStation'];
  let connected = false, connecting = false, busy = false, history = [], lastFocus = null;
  const configuredEndpoint = document.querySelector('meta[name="dashboard-chat-endpoint"]')?.content;
  let endpoint = null;
  try {
    const url = new URL(configuredEndpoint || '/api/chat', location.href);
    if (url.protocol === 'https:' || (url.protocol === 'http:' &&
      ['127.0.0.1','localhost','[::1]'].includes(url.hostname))) endpoint = url.href.replace(/\/$/, '');
  } catch (_) { /* A local file is readable without an API service. */ }

  const filters = () => Object.fromEntries(filterIds.map(id => [id, el(id)?.value || '']));
  function boundedHistory() {
    const encoder = new TextEncoder();
    let result = history.slice(-8).map(item => ({...item, content:item.content.slice(0, 2500)}));
    while (result.length && encoder.encode(JSON.stringify(result)).length > 12000) result = result.slice(2);
    return result;
  }
  function setStatus(text, error = false) {
    status.textContent = text;
    status.dataset.error = String(error);
  }
  function controls() {
    input.disabled = !connected || busy;
    send.disabled = !connected || busy || !input.value.trim();
    panel.setAttribute('aria-busy', String(busy));
  }
  function addMessage(role, text, sources = []) {
    const bubble = document.createElement('div');
    bubble.className = 'chat-message chat-message-' + role;
    const label = document.createElement('span');
    label.className = 'climate-chat-sr-only';
    label.textContent = role === 'user' ? 'Tú' : 'MM-Bot';
    const content = document.createElement('span');
    content.textContent = text;
    bubble.append(label, content);
    const links = document.createElement('div');
    links.className = 'climate-chat-sources';
    if (Array.isArray(sources)) sources.slice(0, 8).forEach(source => {
      try {
        const url = new URL(source.url);
        if (!['https:','http:'].includes(url.protocol)) return;
        const link = document.createElement('a');
        link.textContent = String(source.label || url.hostname).slice(0, 100);
        link.href = url.href; link.target = '_blank'; link.rel = 'noopener noreferrer';
        links.append(link);
      } catch (_) { /* Ignore malformed source URLs. */ }
    });
    if (links.childElementCount) bubble.append(links);
    messages.append(bubble);
    messages.scrollTop = messages.scrollHeight;
    return bubble;
  }
  async function request(url, options = {}, timeoutMs = 90000) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), timeoutMs);
    try {
      const response = await fetch(url, {...options, credentials:'same-origin', cache:'no-store', signal:controller.signal});
      const body = await response.json().catch(() => null);
      if (!response.ok || !body) throw new Error(body?.error ||
        'El chat aún no está conectado. Comprueba que el servicio esté iniciado.');
      return body;
    } finally { clearTimeout(timeout); }
  }
  async function connect() {
    if (connecting) return;
    if (!endpoint) {
      setStatus('MM-Bot necesita conexión al servicio.');
      controls();
      return;
    }
    try {
      connecting = true;
      setStatus('Activando MM-Bot. El primer inicio puede tardar cerca de un minuto.');
      const result = await request(endpoint + '/status', {}, 120000);
      connected = result.configured === true;
      toggle.dataset.connected = String(connected);
      setStatus(connected ? '' : 'Falta configurar la conexión.');
    } catch (_) {
      connected = false;
      setStatus('MM-Bot sin conexión. Cierra y vuelve a abrir el chat para intentar nuevamente.', true);
    }
    connecting = false;
    controls();
  }
  function open() {
    if (location.protocol === 'file:' && !endpoint) {
      location.replace('http://127.0.0.1:8765/index.html#mm-bot');
      return;
    }
    lastFocus = document.activeElement;
    panel.hidden = false;
    toggle.setAttribute('aria-expanded', 'true');
    if (connected) input.focus({preventScroll:true});
    else { el('climateChatClose').focus({preventScroll:true}); connect(); }
  }
  function close() {
    panel.hidden = true;
    toggle.setAttribute('aria-expanded', 'false');
    (lastFocus?.isConnected ? lastFocus : toggle).focus({preventScroll:true});
  }
  async function submit(event) {
    event?.preventDefault();
    const message = input.value.trim();
    if (!message || !connected || busy) return;
    const selection = filters();
    const userBubble = addMessage('user', message);
    busy = true; controls();
    setStatus('Consultando…');
    try {
      const body = await request(endpoint, {
        method:'POST', headers:{'Content-Type':'application/json'},
        body:JSON.stringify({message, history:boundedHistory(), filters:selection, generated_at:window.DATA?.generated_at || null})
      });
      if (typeof body.answer !== 'string' || !body.answer.trim()) throw new Error('No se recibió una respuesta. Intenta nuevamente.');
      addMessage('assistant', body.answer, body.sources);
      history = [...history, {role:'user',content:message},{role:'assistant',content:body.answer}].slice(-8);
      input.value = '';
      const changed = body.generated_at && body.generated_at !== window.DATA?.generated_at;
      setStatus(changed ? 'Datos actualizados. Recarga el dashboard.' : '');
    } catch (error) {
      userBubble.remove();
      setStatus(error.name === 'AbortError' ? 'La consulta tardó demasiado. Puedes intentarlo nuevamente.' : error.message, true);
    } finally {
      busy = false; controls();
      if (!panel.hidden) input.focus({preventScroll:true});
    }
  }
  toggle.addEventListener('click', () => panel.hidden ? open() : close());
  el('climateChatClose').addEventListener('click', close);
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && !panel.hidden) { event.preventDefault(); close(); }
  });
  input.addEventListener('input', controls);
  input.addEventListener('keydown', event => {
    if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) submit(event);
  });
  el('climateChatForm').addEventListener('submit', submit);
  controls();
  if (endpoint && location.hash === '#mm-bot') {
    window.history.replaceState(null, '', location.pathname + location.search);
    open();
  }
})();
