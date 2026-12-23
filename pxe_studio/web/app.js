'use strict';
(() => {
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const pad2 = (n) => String(n).padStart(2, '0');

  // ---------------------------------------------------------------------
  // icons
  // ---------------------------------------------------------------------
  const ICONS = {
    monitor: '<rect x="2" y="3" width="20" height="14" rx="2"/><path d="M8 21h8M12 17v4"/>',
    cpu: '<rect x="6" y="6" width="12" height="12" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>',
    list: '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
    folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    terminal: '<path d="M4 17l6-5-6-5M12 19h8"/>',
    sliders: '<path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6"/>',
    upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M17 8l-5-5-5 5M12 3v12"/>',
    download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3"/>',
    trash: '<path d="M3 6h18M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6M10 11v6M14 11v6"/>',
    edit: '<path d="M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>',
    star: '<path d="M12 2l3.1 6.3 6.9 1-5 4.9 1.2 6.9L12 17.8 5.8 21l1.2-6.9-5-4.9 6.9-1z"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    refresh: '<path d="M21 12a9 9 0 1 1-2.6-6.4M21 3v6h-6"/>',
    check: '<path d="M20 6L9 17l-5-5"/>',
    x: '<path d="M18 6L6 18M6 6l12 12"/>',
    alert: '<path d="M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0zM12 9v4M12 17h.01"/>',
    info: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/>',
    scan: '<circle cx="12" cy="12" r="2"/><path d="M16.2 7.8a6 6 0 0 1 0 8.4M7.8 16.2a6 6 0 0 1 0-8.4M19.1 4.9a10 10 0 0 1 0 14.2M4.9 19.1a10 10 0 0 1 0-14.2"/>',
    power: '<path d="M12 2v10M18.4 6.6a9 9 0 1 1-12.8 0"/>',
    zap: '<path d="M13 2L3 14h9l-1 8 10-12h-9z"/>',
    disc: '<circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="3"/>',
    hard: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 8h10M7 12h10M7 16h4"/>',
    file: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zM14 2v6h6"/>',
    archive: '<rect x="2" y="4" width="20" height="5" rx="1"/><path d="M4 9v10a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9M10 13h4"/>',
    eye: '<path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/>',
    chevron: '<path d="M6 9l6 6 6-6"/>',
    grip: '<circle cx="9" cy="6" r="1.4"/><circle cx="15" cy="6" r="1.4"/><circle cx="9" cy="12" r="1.4"/><circle cx="15" cy="12" r="1.4"/><circle cx="9" cy="18" r="1.4"/><circle cx="15" cy="18" r="1.4"/>',
    'arrow-up': '<path d="M12 19V5M5 12l7-7 7 7"/>',
    'arrow-down': '<path d="M12 5v14M19 12l-7 7-7-7"/>',
    globe: '<circle cx="12" cy="12" r="10"/><path d="M2 12h20M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/>',
    server: '<rect x="2" y="3" width="20" height="7" rx="2"/><rect x="2" y="14" width="20" height="7" rx="2"/><path d="M6 6.5h.01M6 17.5h.01"/>',
    link: '<path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7"/>',
    image: '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="M21 15l-5-5L5 21"/>',
    play: '<polygon points="6 3 20 12 6 21 6 3"/>',
    expand: '<path d="M8 3H5a2 2 0 0 0-2 2v3M21 8V5a2 2 0 0 0-2-2h-3M3 16v3a2 2 0 0 0 2 2h3M16 21h3a2 2 0 0 0 2-2v-3"/>',
    mouse: '<rect x="6" y="2" width="12" height="20" rx="6"/><path d="M12 6v4"/>',
  };
  const icon = (name, cls = 'ico') => `<svg class="${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ''}</svg>`;

  // ---------------------------------------------------------------------
  // state
  // ---------------------------------------------------------------------
  let S = null;
  let tab = 'hosts';
  const expanded = new Set();
  let scanning = false;
  const uploads = [];
  let uploadSeq = 0;
  const uploadQueue = [];
  let activeUploads = 0;
  const MAX_PARALLEL_UPLOADS = 2;
  let logFilter = 'all';
  let logAutoScroll = true;
  let settingsDirty = false;
  let settingsDraft = null;
  let fwBusy = null;
  let fwUploads = {}; // id -> {pct, name, status, error}
  let fwDragId = null;
  let pendingFwId = null;
  let pendingEntryField = null;
  let entryModal = null; // {id|null, data:{...}, saving, error}
  let previewFw = 'ipxe';
  let modalKind = null;
  let spinners = {}; // generic per-action busy flags

  const TAB_TITLES = { hosts: 'Компьютеры', firmware: 'Прошивка', entries: 'Загрузочные записи', files: 'Файлы', playground: 'Песочница', rtos: 'RTOS-сервер', logs: 'Журнал', settings: 'Настройки' };
  const MODE_NAMES = { proxy: 'proxyDHCP', full: 'Полный DHCP', discovery: 'Обнаружение' };
  const FW_ICONS = { ipxe: 'zap', pxelinux: 'terminal', grub2: 'cpu' };

  // ---------------------------------------------------------------------
  // small utils
  // ---------------------------------------------------------------------
  function relTime(t) {
    if (!t) return '—';
    const d = Math.max(0, Date.now() / 1000 - t);
    if (d < 5) return 'только что';
    if (d < 60) return `${Math.floor(d)} с назад`;
    if (d < 3600) return `${Math.floor(d / 60)} мин назад`;
    if (d < 86400) return `${Math.floor(d / 3600)} ч назад`;
    const dt = new Date(t * 1000);
    return `${pad2(dt.getDate())}.${pad2(dt.getMonth() + 1)} ${pad2(dt.getHours())}:${pad2(dt.getMinutes())}`;
  }
  function clock(t) {
    const dt = new Date(t * 1000);
    return `${pad2(dt.getHours())}:${pad2(dt.getMinutes())}:${pad2(dt.getSeconds())}`;
  }
  function fullTime(t) {
    if (!t) return '—';
    const dt = new Date(t * 1000);
    return `${pad2(dt.getDate())}.${pad2(dt.getMonth() + 1)}.${dt.getFullYear()} ${clock(t)}`;
  }
  function fmtSize(n) {
    n = Number(n || 0);
    const units = ['Б', 'КБ', 'МБ', 'ГБ', 'ТБ'];
    let i = 0;
    while (n >= 1024 && i < units.length - 1) { n /= 1024; i++; }
    return (i === 0 ? String(Math.round(n)) : n.toFixed(1).replace('.', ',')) + ' ' + units[i];
  }
  function debounce(fn, ms) {
    let t = null;
    return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); };
  }

  async function api(method, url, body) {
    const opts = { method, headers: {} };
    if (body !== undefined) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    let resp;
    try {
      resp = await fetch(url, opts);
    } catch (e) {
      throw new Error('Нет связи с сервером');
    }
    let data = null;
    try { data = await resp.json(); } catch (e) { /* ignore */ }
    if (!resp.ok) {
      throw new Error((data && data.error) || `Ошибка сервера (${resp.status})`);
    }
    if (data && data.state) applyState(data.state, false);
    return data;
  }

  // ---------------------------------------------------------------------
  // toasts
  // ---------------------------------------------------------------------
  function toast(text, kind = 'info') {
    const root = $('#toasts');
    const el = document.createElement('div');
    el.className = `toast ${kind}`;
    const ic = kind === 'success' ? 'check' : kind === 'error' ? 'alert' : 'info';
    el.innerHTML = `${icon(ic)}<div>${esc(text)}</div>`;
    root.appendChild(el);
    setTimeout(() => { el.classList.add('out'); setTimeout(() => el.remove(), 250); }, kind === 'error' ? 6000 : 3600);
  }

  // ---------------------------------------------------------------------
  // state application
  // ---------------------------------------------------------------------
  function applyState(st, force = true) {
    if (!st) return;
    S = st;
    renderChrome();
    if (force) renderTab();
  }

  let renderQueued = false;
  function queueRender() {
    if (renderQueued) return;
    renderQueued = true;
    requestAnimationFrame(() => { renderQueued = false; renderTab(); });
  }

  // ---------------------------------------------------------------------
  // chrome: sidebar, topbar, warnings
  // ---------------------------------------------------------------------
  function renderChrome() {
    if (!S) return;
    const st = S.status;
    $('#side-version').textContent = 'v' + st.version;
    $('#badge-hosts').textContent = S.hosts.length;
    $('#badge-entries').textContent = S.entries.length;
    $('#badge-files').textContent = S.files.length;
    const activeFw = S.firmware.items.find((f) => f.id === S.firmware.active);
    $('#badge-fw-warn').classList.toggle('hidden', !(activeFw && !activeFw.installed));

    // warnings
    $('#warnings').innerHTML = (st.warnings || []).map((w) =>
      `<div class="warn-box ${w.level === 'error' ? 'error' : ''}">${icon('alert')}<div>${esc(w.text)}</div></div>`
    ).join('');

    // topbar chips
    const chips = [];
    if (st.server_ip) {
      chips.push(`<span class="chip">${icon('server', 'ico ico-sm')} ${esc(st.interface.name)} <strong>${esc(st.server_ip)}</strong></span>`);
    }
    const dhcpClass = st.dhcp.running ? '' : 'err';
    chips.push(`<span class="chip ${dhcpClass}"><span class="ss-dot ${st.dhcp.running ? 'ok' : 'err'}"></span>DHCP <strong>${st.dhcp.running ? esc(MODE_NAMES[st.dhcp.mode] || st.dhcp.mode) : 'остановлен'}</strong></span>`);
    chips.push(`<span class="chip ${st.tftp.running ? '' : 'err'}"><span class="ss-dot ${st.tftp.running ? 'ok' : 'err'}"></span>TFTP <strong>:${st.tftp.port}</strong></span>`);
    chips.push(`<span class="chip"><span class="ss-dot ok"></span>HTTP <strong>:${st.http.port}</strong></span>`);
    if (activeFw) {
      chips.push(`<span class="chip ${activeFw.installed ? '' : 'warn'}">${icon(FW_ICONS[activeFw.id] || 'cpu', 'ico ico-sm')} <strong>${esc(activeFw.name)}</strong></span>`);
    }
    $('#topbar-status').innerHTML = chips.join('');

    // sidebar status block
    const rows = [];
    rows.push(`<div class="ss-row"><span><span class="ss-dot ${st.dhcp.running ? 'ok' : 'err'}"></span>DHCP</span><strong>${st.dhcp.running ? esc(MODE_NAMES[st.dhcp.mode] || st.dhcp.mode) : 'выкл'}</strong></div>`);
    rows.push(`<div class="ss-row"><span><span class="ss-dot ${st.tftp.running ? 'ok' : 'err'}"></span>TFTP</span><strong>${st.tftp.running ? ':' + st.tftp.port + ' · ' + st.tftp.root.split('/').pop() : 'выкл'}</strong></div>`);
    rows.push(`<div class="ss-row"><span><span class="ss-dot ok"></span>HTTP</span><strong>:${st.http.port}</strong></div>`);
    rows.push(`<div class="ss-row"><span><span class="ss-dot ${st.server_ip ? 'ok' : 'warn'}"></span>Интерфейс</span><strong>${st.interface ? esc(st.interface.name) + ' · ' + esc(st.server_ip) : 'не выбран'}</strong></div>`);
    if (activeFw) {
      rows.push(`<div class="ss-row"><span><span class="ss-dot ${activeFw.installed ? 'ok' : 'warn'}"></span>Прошивка</span><strong>${esc(activeFw.name)}</strong></div>`);
    }
    $('#side-status').innerHTML = rows.join('');
  }

  // ---------------------------------------------------------------------
  // tab switching
  // ---------------------------------------------------------------------
  function setTab(next) {
    if (!TAB_TITLES[next]) return;
    tab = next;
    $$('#nav .nav-item').forEach((b) => b.classList.toggle('active', b.dataset.tab === next));
    $$('.tab').forEach((s) => s.classList.toggle('hidden', s.id !== 'tab-' + next));
    $('#topbar-title').textContent = TAB_TITLES[next];
    renderTab();
  }

  function renderTab() {
    if (!S) return;
    if (tab === 'hosts') renderHosts();
    else if (tab === 'firmware') renderFirmware();
    else if (tab === 'entries') renderEntries();
    else if (tab === 'files') renderFiles();
    else if (tab === 'playground') renderSandbox();
    else if (tab === 'rtos') renderRtos();
    else if (tab === 'logs') renderLogs();
    else if (tab === 'settings') renderSettings();
  }

  // ---------------------------------------------------------------------
  // HOSTS
  // ---------------------------------------------------------------------
  function stageClass(h) {
    const s = (h.stage || '').toLowerCase();
    if (!h.mac && !h.pxe) return '';
    if (s.includes('ошибка')) return 'err';
    if (s.includes('uefi') || s.includes('не поддерживается')) return 'uefi';
    if (s.includes('ipxe') || s.includes('получен') || s.includes('меню') || s.includes('загрузчик') || s.includes('предложен')) return 'ok';
    if (s.includes('tftp') || s.includes('http') || s.includes('dhcp') || s.includes('pxe') || s.includes('получение')) return 'info';
    return '';
  }
  const SOURCE_NAMES = { dhcp: 'DHCP', arp: 'ARP-скан', network: 'Сеть (TFTP/HTTP)', '': '—' };

  function renderHosts() {
    const root = $('#tab-hosts');
    const now = Date.now() / 1000;
    const hosts = S.hosts;
    const total = hosts.length;
    const legacy = hosts.filter((h) => h.arch_name === 'BIOS x86' && h.pxe).length;
    const uefi = hosts.filter((h) => h.arch_name === 'UEFI').length;
    const active = hosts.filter((h) => now - h.last_seen < 300).length;
    const st = S.status;

    const stats = `
      <div class="stat-grid">
        <div class="stat-card"><div class="stat-label">Устройств найдено</div><div class="stat-value">${total}</div><div class="stat-sub">DHCP, TFTP, HTTP и ARP</div></div>
        <div class="stat-card"><div class="stat-label">Legacy BIOS PXE</div><div class="stat-value">${legacy}</div><div class="stat-sub">загружаются через PXE ROM</div></div>
        <div class="stat-card"><div class="stat-label">UEFI PXE</div><div class="stat-value">${uefi}</div><div class="stat-sub">ipxe.efi / grubx64.efi</div></div>
        <div class="stat-card"><div class="stat-label">Активны за 5 минут</div><div class="stat-value">${active}</div><div class="stat-sub">${st.dhcp.running ? 'DHCP раздаёт ответы' : 'DHCP сейчас не работает'}</div></div>
      </div>`;

    let table;
    if (!hosts.length) {
      table = `
        <div class="empty">
          <div class="empty-ico">${icon('monitor', 'ico-lg')}</div>
          <h3>Пока никого не видно</h3>
          <p>Включите компьютер с сетевой загрузкой (PXE) в той же сети — он появится здесь автоматически, как только запросит адрес или файл. Также можно найти машины в сети ARP-сканированием.</p>
          <button class="btn btn-primary" data-action="scan" ${scanning ? 'disabled' : ''}>${scanning ? '<span class="spinner"></span> Сканирую…' : icon('scan') + ' Сканировать сеть (ARP)'}</button>
        </div>`;
    } else {
      const rows = hosts.map((h) => {
        const isOpen = expanded.has(h.key);
        const uefiHost = h.arch_name === 'UEFI';
        const name = h.hostname || (h.mac ? 'Компьютер без имени' : 'Устройство ' + (h.ip || 'в сети'));
        const tags = [];
        if (h.pxe) tags.push('<span class="tag accent">PXE</span>');
        if (h.arch_name) tags.push(`<span class="tag ${uefiHost ? 'uefi' : 'bios'}">${esc(h.arch_name)}</span>`);
        if ((h.user_class || '').toLowerCase().includes('ipxe')) tags.push('<span class="tag">iPXE</span>');
        if (h.profile_entry) {
          const pe = (S.entries || []).find((e) => e.id === h.profile_entry);
          tags.push(`<span class="tag accent">профиль: ${esc(pe ? pe.title : h.profile_entry)}</span>`);
        }
        const sub = [h.vendor, h.mac ? '' : 'без MAC'].filter(Boolean).join(' · ');
        const stage = h.stage || 'Обнаружен';
        const main = `
          <tr class="host-row ${isOpen ? 'expanded' : ''}" data-key="${esc(h.key)}">
            <td><div class="host-main">
              <div class="avatar ${uefiHost ? 'uefi' : ''}">${icon(uefiHost ? 'cpu' : 'monitor')}</div>
              <div><div class="host-name">${esc(name)} ${tags.join(' ')}</div><div class="host-sub">${esc(sub) || 'Производитель не определён'}</div></div>
            </div></td>
            <td><span class="mac">${esc(h.mac || '—')}</span></td>
            <td><span class="ip ${h.ip ? '' : 'none'}">${esc(h.ip || 'нет адреса')}</span></td>
            <td><span class="stage ${stageClass(h)}"><span class="dot"></span>${esc(stage)}</span></td>
            <td><span class="seen" title="${esc(fullTime(h.last_seen))}">${esc(relTime(h.last_seen))}</span></td>
            <td><div class="row-actions">
              ${h.mac ? `<button class="btn btn-icon btn-ghost" data-action="wol" data-mac="${esc(h.mac)}" title="Разбудить (Wake-on-LAN)">${icon('power')}</button>` : ''}
              <span class="chev">${icon('chevron')}</span>
            </div></td>
          </tr>`;
        if (!isOpen) return main;
        const evs = (h.events || []).slice().reverse();
        const meta = [
          ['MAC-адрес', h.mac || '—'],
          ['IP-адрес', h.ip || '—'],
          ['Производитель', h.vendor || 'не определён'],
          ['Архитектура', h.arch_name || '—'],
          ['Класс iPXE', h.user_class || '—'],
          ['Vendor class', h.vendor_class || '—'],
          ['Источник', SOURCE_NAMES[h.source] ?? h.source ?? '—'],
          ['Последний файл', h.last_file || '—'],
          ['Первый раз', fullTime(h.first_seen)],
          ['Последняя активность', fullTime(h.last_seen)],
        ].map(([k, v]) => `<div><div class="meta-label">${esc(k)}</div><div class="meta-value">${esc(v)}</div></div>`).join('');
        const timeline = evs.length
          ? evs.map((ev) => `<div class="tl-item ${esc(ev.kind || '')}"><div class="tl-time">${clock(ev.t)}</div><div class="tl-text">${esc(ev.text)}</div></div>`).join('')
          : '<div class="muted">Событий пока нет</div>';
        const profileSel = h.mac ? `<div class="timeline-title">Профиль загрузки хоста (MAC ${esc(h.mac)})</div>
            <select data-host-profile="${esc(h.mac)}" style="width:100%;padding:8px 10px;border:1px solid var(--border,#d0d0d0);border-radius:8px;background:var(--bg,#fff);color:inherit">
              <option value="">— обычное меню (как для всех) —</option>
              ${(S.entries || []).filter((e) => e.enabled !== false).map((e) => `<option value="${esc(e.id)}" ${h.profile_entry === e.id ? 'selected' : ''}>${esc(e.title)}</option>`).join('')}
            </select>
            <div class="hint" style="margin-top:6px">Закреплённый пункт загружается автоматически без таймера и меню (iPXE; для PXELINUX создаётся файл 01-MAC).</div>` : '';
        return main + `<tr class="host-detail-row"><td colspan="6"><div class="host-detail">
            <div><div class="timeline-title">Сведения об устройстве</div><div class="host-meta-grid">${meta}</div>${profileSel}</div>
            <div><div class="timeline-title">История событий</div><div class="timeline">${timeline}</div></div>
          </div></td></tr>`;
      }).join('');
      table = `<div class="host-table-wrap"><table class="hosts">
          <thead><tr><th>Компьютер</th><th>MAC-адрес</th><th>IP-адрес</th><th>Этап загрузки</th><th>Последняя активность</th><th></th></tr></thead>
          <tbody>${rows}</tbody></table></div>`;
    }

    root.innerHTML = `
      <div class="section-head">
        <div>
          <h1>Компьютеры в сети</h1>
          <p>Сервер сам замечает машины: слушает DHCP-запросы, выдачу файлов по TFTP/HTTP и умеет искать соседей в локальной сети через ARP. Нажмите на строку, чтобы увидеть историю загрузки.</p>
        </div>
        <div class="actions">
          <button class="btn btn-primary" data-action="scan" ${scanning ? 'disabled' : ''}>${scanning ? '<span class="spinner"></span> Сканирую…' : icon('scan') + ' Сканировать сеть'}</button>
        </div>
      </div>
      ${stats}
      ${table}`;
  }

  async function doScan() {
    if (scanning) return;
    scanning = true;
    renderTab();
    try {
      const r = await api('POST', '/api/scan', {});
      toast(r.truncated ? `Найдено устройств: ${r.found} (просканирована подсеть /24)` : `Найдено устройств: ${r.found}`, 'success');
    } catch (e) {
      toast(e.message, 'error');
    } finally {
      scanning = false;
      renderTab();
    }
  }

  // ---------------------------------------------------------------------
  // FIRMWARE
  // ---------------------------------------------------------------------
  function renderFirmware() {
    const root = $('#tab-firmware');
    const fw = S.firmware;
    const activeItem = fw.items.find((f) => f.id === fw.active);
    const base = S.status.http.base || `http://${S.status.server_ip || 'IP'}:${S.status.http.port}`;
    const bootHref = activeItem ? buildBootUrl(activeItem.bootfile) : '';

    const flow = `
      <div class="fw-flow">
        <span class="fw-flow-step"><b>1</b> PXE ROM клиента</span><span class="fw-flow-arrow">→</span>
        <span class="fw-flow-step"><b>2</b> DHCP ${esc(MODE_NAMES[S.config.mode] || S.config.mode)}</span><span class="fw-flow-arrow">→</span>
        <span class="fw-flow-step"><b>3</b> TFTP <code>${esc(activeItem ? activeItem.bootfile : '—')}</code></span>
        ${fw.active === 'ipxe' ? `<span class="fw-flow-arrow">→</span><span class="fw-flow-step"><b>4</b> HTTP ${esc(base)}/boot.ipxe</span>` : ''}
        <span class="fw-flow-arrow">→</span><span class="fw-flow-step"><b>${fw.active === 'ipxe' ? '5' : '4'}</b> меню и ядра</span>
      </div>`;

    const cards = fw.items.map((f) => {
      const busy = fwBusy === f.id;
      const up = fwUploads[f.id];
      const canManual = f.id === 'ipxe' || f.id === 'pxelinux';
      const files = f.files.map((file) => `
        <div class="fw-file">
          <span class="${file.present ? 'present' : 'missing'}">${icon(file.present ? 'check' : 'x', 'ico-sm')}</span>
          <span>${esc(file.name)}</span>
          ${file.required ? '' : '<span class="opt">опционально</span>'}
          ${file.present ? `<span class="opt">${fmtSize(file.size)}</span>` : ''}
        </div>`).join('');
      return `
        <div class="fw-card ${f.active ? 'active' : ''}" data-fw="${f.id}">
          <div class="fw-head">
            <div class="fw-ico">${icon(FW_ICONS[f.id] || 'cpu')}</div>
            <div style="min-width:0">
              <div class="fw-name">${esc(f.name)} ${f.active ? '<span class="fw-active-badge">активна</span>' : ''}</div>
              <div class="fw-kind">${esc(f.kind)}</div>
            </div>
          </div>
          <div class="fw-tagline">${esc(f.tagline)}</div>
          <p class="fw-desc">${esc(f.description)}</p>
          <div class="fw-files">${files}</div>
          ${up ? `<div class="fw-progress">
              <div style="display:flex;justify-content:space-between;gap:8px"><span>${up.status === 'uploading' ? 'Загрузка ' + esc(up.name) : esc(up.error || up.name)}</span><span>${up.pct}%</span></div>
              <div class="progress"><i style="width:${up.pct}%"></i></div>
            </div>` : ''}
          <div class="fw-actions">
            ${f.active ? '' : `<button class="btn btn-soft-accent" data-action="fw-select" data-id="${f.id}" ${spinners['fw-select-' + f.id] ? 'disabled' : ''}>${spinners['fw-select-' + f.id] ? '<span class="spinner"></span>' : icon('check')} Выбрать</button>`}
            <button class="btn ${f.active || f.installed ? '' : 'btn-primary'}" data-action="fw-install" data-id="${f.id}" ${busy ? 'disabled' : ''}>
              ${busy ? '<span class="spinner"></span> Установка…' : icon(f.installed ? 'refresh' : 'download') + (f.installed ? ' Переустановить' : ' Установить')}
            </button>
          </div>
          ${canManual ? `<div class="fw-drop" data-action="fw-browse" data-id="${f.id}" title="Перетащите файл загрузчика сюда или нажмите, чтобы выбрать">${esc(f.manual_hint || 'Перетащите файл загрузчика')}</div>` : `<div class="fw-drop" style="cursor:default">${esc(f.manual_hint || '')}</div>`}
        </div>`;
    }).join('');

    root.innerHTML = `
      <div class="section-head">
        <div>
          <h1>Прошивка загрузчика</h1>
          <p>Выберите, что будет загружать PXE ROM по сети. Активная прошивка определяет файл в DHCP-ответе, а меню для всех трёх загрузчиков генерируется автоматически из ваших загрузочных записей.</p>
        </div>
        <div class="actions">
          <button class="btn" data-action="preview-open">${icon('eye')} Посмотреть конфиги</button>
        </div>
      </div>
      ${flow}
      <div class="fw-grid">${cards}</div>
      <div class="fw-note">${icon('info')}<div>Установка сначала пробует скачать официальные файлы (boot.ipxe.org, kernel.org, grub-mknetdir), а если интернета нет — берёт проверенные файлы из папки <code>vendor/</code> рядом с программой. Для iPXE и PXELINUX загрузчик можно перетащить вручную прямо на карточку. Виртуальные машины и старые ПК с UEFI не поддерживаются — только Legacy BIOS.</div></div>`;
  }

  function buildBootUrl(bootfile) {
    const base = S.status.http.base || `http://${S.status.server_ip || 'IP'}:${S.status.http.port}`;
    return `${base}/files/${bootfile.split('/').map(encodeURIComponent).join('/')}`;
  }

  async function fwSelect(id) {
    const key = 'fw-select-' + id;
    spinners[key] = true;
    renderTab();
    try {
      await api('POST', '/api/firmware/select', { id });
      const item = S.firmware.items.find((f) => f.id === id);
      toast(`Активная прошивка: ${item ? item.name : id}`, 'success');
    } catch (e) {
      toast(e.message, 'error');
    } finally {
      delete spinners[key];
      renderTab();
    }
  }

  async function fwInstall(id) {
    if (fwBusy) return;
    fwBusy = id;
    renderTab();
    try {
      const r = await api('POST', '/api/firmware/install', { id });
      toast(r.message || 'Прошивка установлена', 'success');
    } catch (e) {
      toast(e.message, 'error');
    } finally {
      fwBusy = null;
      if (tab === 'firmware') renderTab();
    }
  }

  function fwUploadBootloader(id, file) {
    if (!file) return;
    const key = 'fw-' + id;
    if (fwUploads[id] && fwUploads[id].status === 'uploading') { toast('Дождитесь окончания текущей загрузки', 'info'); return; }
    fwUploads[id] = { pct: 0, name: file.name, status: 'uploading', error: '' };
    renderTab();
    const xhr = new XMLHttpRequest();
    xhr.open('PUT', `/api/firmware/upload?id=${encodeURIComponent(id)}`);
    xhr.setRequestHeader('Content-Type', 'application/octet-stream');
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) {
        fwUploads[id].pct = Math.round((e.loaded / e.total) * 100);
        if (tab === 'firmware') queueRender();
      }
    };
    xhr.onload = () => {
      let data = null;
      try { data = JSON.parse(xhr.responseText); } catch (e) { /* ignore */ }
      if (xhr.status >= 200 && xhr.status < 300 && data && data.ok) {
        delete fwUploads[id];
        if (data.state) applyState(data.state, false);
        toast(`Загрузчик установлен: ${data.name} (${fmtSize(data.size)})`, 'success');
      } else {
        fwUploads[id] = { pct: 100, name: file.name, status: 'error', error: (data && data.error) || `Ошибка ${xhr.status}` };
        toast((data && data.error) || 'Не удалось загрузить загрузчик', 'error');
      }
      if (tab === 'firmware') renderTab();
    };
    xhr.onerror = () => {
      fwUploads[id] = { pct: 0, name: file.name, status: 'error', error: 'Сетевая ошибка' };
      toast('Сетевая ошибка при загрузке загрузчика', 'error');
      if (tab === 'firmware') renderTab();
    };
    xhr.send(file);
  }

  // ---------------------------------------------------------------------
  // ENTRIES
  // ---------------------------------------------------------------------
  const TYPE_NAMES = { linux: 'Linux', iso: 'ISO-образ', local: 'Локальный диск', iscsi: 'TempOS SSD', wimboot: 'Windows wimboot', rtos: 'FreeRTOS' };
  const TYPE_ICONS = { linux: 'zap', iso: 'disc', local: 'hard', iscsi: 'hard', wimboot: 'archive', rtos: 'cpu' };
  const fileSet = () => new Set((S.files || []).map((f) => f.name));

  function renderEntries() {
    const root = $('#tab-entries');
    const entries = S.entries;
    const cfg = S.config;
    const files = fileSet();
    const hasLocal = entries.some((e) => e.type === 'local');

    const defaultOptions = entries.map((e) => `<option value="${esc(e.id)}" ${cfg.default_entry === e.id ? 'selected' : ''}>${esc(e.title)}</option>`).join('');

    const cards = entries.map((e, i) => {
      const isDefault = cfg.default_entry === e.id;
      const disabled = e.enabled === false;
      let detail = '';
      let notes = '';
      if (e.type === 'linux') {
        detail = `<code>${esc(e.kernel || '')}</code>${e.initrd ? ` + <code>${esc(e.initrd)}</code>` : ''}${e.cmdline ? ` <span class="dim">${esc(e.cmdline.length > 110 ? e.cmdline.slice(0, 110) + '…' : e.cmdline)}</span>` : ''}`;
        const missing = [];
        if (e.kernel && !files.has(e.kernel)) missing.push(e.kernel);
        if (e.initrd && !files.has(e.initrd)) missing.push(e.initrd);
        if (missing.length) notes = `<div class="entry-note">${icon('alert', 'ico ico-sm')} Нет файла в TFTP-корне: ${missing.map(esc).join(', ')}</div>`;
      } else if (e.type === 'iso') {
        detail = `<code>${esc(e.iso || '')}</code> <span class="dim">· ${S.firmware.active === 'ipxe' ? 'sanboot по HTTP' : 'через memdisk'}</span>`;
        if (e.iso && !files.has(e.iso)) notes = `<div class="entry-note">${icon('alert', 'ico ico-sm')} Нет файла в TFTP-корне: ${esc(e.iso)}</div>`;
      } else if (e.type === 'wimboot') {
        detail = `<code>${esc(e.wim || 'boot.wim')}</code> + <code>${esc(e.bcd || 'BCD')}</code> + <code>${esc(e.sdi || 'boot.sdi')}</code> <span class="dim">· wimboot + sanhook iSCSI</span>`;
        if (S.firmware.active !== 'ipxe') notes = `<div class="entry-note">${icon('alert', 'ico ico-sm')} wimboot работает только через iPXE — переключите прошивку.</div>`;
      } else if (e.type === 'rtos') {
        detail = `<code>rtos-x86.elf</code> (FreeRTOS x86) / <code>rtos-demo.efi</code> (UEFI) <span class="dim">· BIOS грузит ядро FreeRTOS для x86</span>`;
        const missing = ['rtos-x86.elf', 'rtos-demo.efi'].filter((n) => !files.has(n));
        if (missing.length) notes = `<div class="entry-note">${icon('alert', 'ico ico-sm')} Нет файла в TFTP-корне: ${missing.map(esc).join(', ')} — соберите RTOS-сервер во вкладке «RTOS-сервер».</div>`;
        if (S.firmware.active === 'pxelinux') notes += `<div class="entry-note">${icon('alert', 'ico ico-sm')} Пункт FreeRTOS не поддерживается PXELINUX — выберите iPXE или GRUB 2.</div>`;
      } else if (e.type === 'iscsi') {
        detail = e.cloud
          ? `<span class="dim">iSCSI-загрузка с облачного SSD (сброс через 1 час)</span>`
          : `<span class="dim">iSCSI-загрузка с сетевого SSD TempOS (iPXE sanboot iscsi)</span>`;
        if (S.firmware.active !== 'ipxe') notes = `<div class="entry-note">${icon('alert', 'ico ico-sm')} Загрузка с сетевого SSD работает только через iPXE — переключите прошивку.</div>`;
      } else {
        detail = 'Передача управления локальному диску (если ничего не выбрано)';
      }
      return `
        <div class="entry-card ${isDefault ? 'default' : ''} ${disabled ? 'disabled' : ''}" draggable="true" data-entry="${esc(e.id)}">
          <span class="entry-drag" title="Перетащите, чтобы изменить порядок">${icon('grip')}</span>
          <span class="entry-order">${i + 1}</span>
          <div class="entry-type-ico ${e.type}">${icon(TYPE_ICONS[e.type] || 'file')}</div>
          <div class="entry-body">
            <div class="entry-title-row">
              <span class="entry-title">${esc(e.title)}</span>
              <span class="type-badge ${e.type}">${TYPE_NAMES[e.type] || e.type}</span>
              ${isDefault ? '<span class="def-badge">по умолчанию</span>' : ''}
              ${disabled ? '<span class="tag">выключена</span>' : ''}
            </div>
            <div class="entry-detail">${detail}</div>
            ${notes}
          </div>
          <div class="entry-actions">
            <button class="btn btn-icon btn-ghost star-btn ${isDefault ? 'on' : ''}" data-action="entry-default" data-id="${esc(e.id)}" title="Сделать записью по умолчанию" ${isDefault ? 'disabled' : ''}>${icon('star', 'ico ico-sm')}</button>
            <label class="switch" title="${disabled ? 'Включить' : 'Выключить'} запись"><input type="checkbox" data-action="entry-toggle" data-id="${esc(e.id)}" ${disabled ? '' : 'checked'}><span></span></label>
            <button class="btn btn-icon btn-ghost" data-action="entry-up" data-id="${esc(e.id)}" title="Выше" ${i === 0 ? 'disabled' : ''}>${icon('arrow-up', 'ico ico-sm')}</button>
            <button class="btn btn-icon btn-ghost" data-action="entry-down" data-id="${esc(e.id)}" title="Ниже" ${i === entries.length - 1 ? 'disabled' : ''}>${icon('arrow-down', 'ico ico-sm')}</button>
            <button class="btn btn-icon btn-ghost" data-action="entry-edit" data-id="${esc(e.id)}" title="Изменить">${icon('edit', 'ico ico-sm')}</button>
            <button class="btn btn-icon btn-ghost" data-action="entry-delete" data-id="${esc(e.id)}" title="Удалить">${icon('trash', 'ico ico-sm')}</button>
          </div>
        </div>`;
    }).join('');

    root.innerHTML = `
      <div class="section-head">
        <div>
          <h1>Загрузочные записи</h1>
          <p>Это пункты меню, которое увидят компьютеры после сетевой загрузки. Порядок меняется перетаскиванием, звёздочка задаёт пункт по умолчанию. Названия с кириллицей автоматически транслитерируются для консольного меню.</p>
        </div>
        <div class="actions">
          <button class="btn" data-action="preview-open">${icon('eye')} Конфиги</button>
          <button class="btn btn-primary" data-action="entry-new">${icon('plus')} Добавить запись</button>
        </div>
      </div>
      <div class="quick-bar">
        <div class="quick-field">
          <label for="quick-default">Пункт по умолчанию</label>
          <select id="quick-default" ${entries.length ? '' : 'disabled'}>${defaultOptions || '<option>нет записей</option>'}</select>
        </div>
        <div class="quick-field">
          <label for="quick-timeout">Таймаут меню, сек</label>
          <input id="quick-timeout" type="number" min="0" max="600" value="${Number(cfg.menu_timeout) || 0}" style="min-width:110px;width:120px">
        </div>
        <button class="btn btn-soft-accent" data-action="quick-save">${spinners.quickSave ? '<span class="spinner"></span>' : icon('check')} Применить</button>
        <span class="dim" style="font-size:12px;padding-bottom:8px">0 — ждать выбора бесконечно</span>
      </div>
      <div class="entries-list" id="entries-list">${cards || `<div class="empty"><div class="empty-ico">${icon('list', 'ico-lg')}</div><h3>Записей пока нет</h3><p>Добавьте Linux-ядро с initrd, ISO-образ или локальный диск. Если локальной записи нет, сервер сам добавит пункт «Локальный диск» в конец меню.</p><button class="btn btn-primary" data-action="entry-new">${icon('plus')} Добавить запись</button></div>`}</div>
      ${!hasLocal && entries.length ? `<div class="fw-note">${icon('info')}<div>Пункта «Локальный диск» нет — сервер автоматически добавит его в конец меню для всех прошивок.</div></div>` : ''}`;
  }

  async function quickSave() {
    const de = $('#quick-default');
    const to = $('#quick-timeout');
    if (!de || !to) return;
    spinners.quickSave = true;
    try {
      const payload = { menu_timeout: Number(to.value), default_entry: de.value };
      await api('POST', '/api/settings', payload);
      toast('Меню обновлено', 'success');
    } catch (e) {
      toast(e.message, 'error');
    } finally {
      delete spinners.quickSave;
      renderTab();
    }
  }

  async function entryAction(action, id, el) {
    const entries = S.entries;
    const idx = entries.findIndex((e) => e.id === id);
    if (action === 'entry-default') {
      try { await api('POST', `/api/entries/${encodeURIComponent(id)}/default`, {}); toast('Пункт по умолчанию изменён', 'success'); }
      catch (e) { toast(e.message, 'error'); }
    } else if (action === 'entry-toggle') {
      const e = entries[idx];
      if (!e) return;
      try { await api('PUT', `/api/entries/${encodeURIComponent(id)}`, { enabled: el.checked }); }
      catch (err) { toast(err.message, 'error'); renderTab(); }
    } else if (action === 'entry-up' || action === 'entry-down') {
      const j = action === 'entry-up' ? idx - 1 : idx + 1;
      if (idx < 0 || j < 0 || j >= entries.length) return;
      const ids = entries.map((e) => e.id);
      [ids[idx], ids[j]] = [ids[j], ids[idx]];
      try { await api('POST', '/api/entries/reorder', { ids }); }
      catch (err) { toast(err.message, 'error'); }
    } else if (action === 'entry-edit') {
      const e = entries[idx];
      if (e) openEntryModal(e);
    } else if (action === 'entry-delete') {
      const e = entries[idx];
      if (!e) return;
      const ok = await confirmDialog('Удалить запись?', `Запись «${e.title}» будет удалена из меню. Файлы в TFTP-корне останутся на месте.`, 'Удалить');
      if (!ok) return;
      try { await api('DELETE', `/api/entries/${encodeURIComponent(id)}`); toast('Запись удалена', 'success'); }
      catch (err) { toast(err.message, 'error'); }
    }
  }

  // drag&drop reorder
  let dragEntryId = null;
  function wireEntriesDnD() {
    const list = $('#entries-list');
    if (!list) return;
    list.addEventListener('dragstart', (ev) => {
      const card = ev.target.closest('.entry-card');
      if (!card) return;
      dragEntryId = card.dataset.entry;
      card.classList.add('dragging');
      ev.dataTransfer.effectAllowed = 'move';
      try { ev.dataTransfer.setData('text/plain', dragEntryId); } catch (e) { /* ignore */ }
    });
    list.addEventListener('dragend', () => {
      dragEntryId = null;
      $$('.entry-card', list).forEach((c) => c.classList.remove('dragging', 'drag-over'));
    });
    list.addEventListener('dragover', (ev) => {
      if (!dragEntryId) return;
      ev.preventDefault();
      const card = ev.target.closest('.entry-card');
      $$('.entry-card', list).forEach((c) => c.classList.toggle('drag-over', c === card && c.dataset.entry !== dragEntryId));
    });
    list.addEventListener('drop', async (ev) => {
      if (!dragEntryId) return;
      ev.preventDefault();
      const card = ev.target.closest('.entry-card');
      $$('.entry-card', list).forEach((c) => c.classList.remove('drag-over'));
      if (!card || card.dataset.entry === dragEntryId) return;
      const ids = S.entries.map((e) => e.id);
      const from = ids.indexOf(dragEntryId);
      const to = ids.indexOf(card.dataset.entry);
      if (from < 0 || to < 0) return;
      ids.splice(from, 1);
      ids.splice(to, 0, dragEntryId);
      try { await api('POST', '/api/entries/reorder', { ids }); }
      catch (e) { toast(e.message, 'error'); }
    });
  }

  // ---------------------------------------------------------------------
  // ENTRY MODAL
  // ---------------------------------------------------------------------
  function filesDatalist() {
    return `<datalist id="files-dl">${(S.files || []).map((f) => `<option value="${esc(f.name)}">${esc(f.category)} · ${esc(f.size_text)}</option>`).join('')}</datalist>`;
  }

  function fileFieldHtml(field, label, optional, value) {
    return `
      <div class="file-field" data-field="${field}">
        <div class="ff-label"><span>${esc(label)} ${optional ? '<span class="opt">необязательно</span>' : ''}</span></div>
        <div class="ff-row">
          <input type="text" list="files-dl" id="em-${field}" value="${esc(value || '')}" placeholder="имя файла в TFTP-корне" autocomplete="off" spellcheck="false">
          <button type="button" class="btn btn-sm" data-ff-browse="${field}" title="Выбрать файл на диске">${icon('upload', 'ico ico-sm')} Файл</button>
        </div>
        <div class="ff-drop-hint">или перетащите файл сюда — он загрузится в TFTP-корень, а имя подставится в поле</div>
        <div class="ff-progress hidden"><div class="progress"><i style="width:0%"></i></div><span class="ff-pct">0%</span></div>
        <div class="ff-status"></div>
      </div>`;
  }

  function openEntryModal(entry) {
    const cfg = S.config;
    entryModal = {
      id: entry ? entry.id : null,
      data: entry ? { ...entry } : {
        title: '', type: 'linux', enabled: true, kernel: '', initrd: '', cmdline: '', iso: '',
      },
      saving: false,
      error: '',
    };
    modalKind = 'entry';
    renderEntryModal();
  }

  function closeModal() {
    modalKind = null;
    entryModal = null;
    if (pendingEntryField) { pendingEntryField = null; }
    $('#modal-root').classList.add('hidden');
    $('#modal-root').innerHTML = '';
  }

  function renderEntryModal() {
    if (!entryModal) return;
    const m = entryModal.data;
    const root = $('#modal-root');
    const isLocal = m.type === 'local';
    root.classList.remove('hidden');
    root.innerHTML = `
      <div class="modal-backdrop" data-close="1"></div>
      <div class="modal modal-lg" role="dialog" aria-modal="true">
        <div class="modal-head">
          <div>
            <div class="modal-title">${entryModal.id ? 'Изменить запись' : 'Новая загрузочная запись'}</div>
            <div class="modal-sub">Пункт меню для iPXE, PXELINUX и GRUB 2. Файлы можно перетащить прямо в поля.</div>
          </div>
          <button class="modal-close" type="button" data-close="1" title="Закрыть">${icon('x')}</button>
        </div>
        <div class="modal-body">
          ${entryModal.error ? `<div class="modal-error">${esc(entryModal.error)}</div>` : ''}
          <div class="field">
            <label for="em-title">Название пункта меню</label>
            <input type="text" id="em-title" maxlength="80" value="${esc(m.title || '')}" placeholder="Например: Alpine Linux Live или Установка Windows">
          </div>
          <div class="field">
            <label>Тип загрузки</label>
            <div class="segmented" id="em-types">
              <button type="button" class="seg-btn ${m.type === 'linux' ? 'active' : ''}" data-type="linux">${icon('zap')} Linux-ядро</button>
              <button type="button" class="seg-btn ${m.type === 'iso' ? 'active' : ''}" data-type="iso">${icon('disc')} ISO-образ</button>
              <button type="button" class="seg-btn ${m.type === 'local' ? 'active' : ''}" data-type="local">${icon('hard')} Локальный диск</button>
              <button type="button" class="seg-btn ${m.type === 'iscsi' ? 'active' : ''}" data-type="iscsi">${icon('hard')} TempOS SSD</button>
              <button type="button" class="seg-btn ${m.type === 'wimboot' ? 'active' : ''}" data-type="wimboot">${icon('archive')} Windows wimboot</button>
              <button type="button" class="seg-btn ${m.type === 'rtos' ? 'active' : ''}" data-type="rtos">${icon('cpu')} FreeRTOS</button>
            </div>
          </div>
          <div id="em-type-fields">
            ${m.type === 'rtos' ? `
              <div class="callout info">${icon('cpu')}<div>Демо-загрузка PXE-сервера на <strong>FreeRTOS</strong>: BIOS-клиент получит <code>rtos-demo.elf</code> (multiboot), UEFI-клиент — <code>rtos-demo.efi</code> (PE32+). Файлы <code>rtos-x86.elf</code> (настоящее ядро FreeRTOS для 32-битного x86, multiboot) и <code>rtos-demo.efi</code> (UEFI-демо) публикуются в TFTP-корне при сборке во вкладке «RTOS-сервер». BIOS-клиент запускает FreeRTOS x86, UEFI-клиент — EFI-демо. Работает через iPXE и GRUB 2 (в PXELINUX пункт пропускается).</div></div>` : m.type === 'wimboot' ? `
              ${fileFieldHtml('wim', 'boot.wim (Windows PE / установщик)', false, m.wim)}
              ${fileFieldHtml('bcd', 'BCD', false, m.bcd)}
              ${fileFieldHtml('sdi', 'boot.sdi', false, m.sdi)}
              ${fileFieldHtml('bootmgr', 'bootmgr (необязательно)', true, m.bootmgr)}
              <div class="callout info">${icon('archive')}<div>iPXE подключит сетевой SSD через <code>sanhook iscsi</code> и загрузит WinPE/установщик Windows через wimboot. Файлы <code>boot.wim</code>, <code>BCD</code>, <code>boot.sdi</code>, <code>bootmgr</code> возьмите из установочного ISO Windows (папки <code>sources</code> и <code>boot</code>) и загрузите во вкладке «Файлы». Установщик увидит iSCSI-диск как обычный диск.</div></div>` : m.type === 'linux' ? `
              ${fileFieldHtml('kernel', 'Ядро (vmlinuz / bzImage)', false, m.kernel)}
              ${fileFieldHtml('initrd', 'Initrd / initramfs', true, m.initrd)}
              <div class="field">
                <label for="em-cmdline">Параметры ядра (cmdline)</label>
                <textarea id="em-cmdline" spellcheck="false" placeholder="console=ttyS0,115200 quiet alpine_repo=http://...">${esc(m.cmdline || '')}</textarea>
                <div class="hint">Например: <code>console=ttyS0,115200</code>. Токен <code>initrd=</code> добавляется автоматически. В адресах можно использовать <code>{http}</code> (например, <code>root=live:{http}/files/gentoo-image.squashfs</code>) — при генерации меню он заменится на <code>http://IP:порт</code> выбранного интерфейса.</div>
              </div>` : m.type === 'iso' ? `
              ${fileFieldHtml('iso', 'ISO-образ', false, m.iso)}
              <div class="callout info">${icon('info')}<div>${S.firmware.active === 'ipxe'
                ? 'iPXE загрузит ISO через sanboot по HTTP (файл должен лежать в корне TFTP, имя — только латиница, цифры, точка, дефис).'
                : `Активная прошивка ${(S.firmware.items.find((f) => f.id === S.firmware.active) || {}).name || ''} грузит ISO через memdisk — образ целиком копируется в оперативную память, поэтому на клиенте нужно достаточно RAM.`}</div></div>` : `
              ${m.type === 'iscsi' ? `
              <div class="callout info">${icon('hard')}<div>TempOS загрузит ОС с виртуального сетевого SSD (iSCSI, <code>iqn.2026-12.pxe-studio:${m.cloud ? 'cloud:' : ''}&lt;MAC&gt;</code>). Диск создаётся на сервере при первой загрузке; на него можно установить Windows/Linux с установочного ISO, а затем загружаться с него. Работает через iPXE (sanboot iscsi); для PXELINUX/GRUB 2 пункт пропускается.
              <label class="check-row" style="margin-top:8px"><span class="switch"><input type="checkbox" id="em-cloud" ${m.cloud ? 'checked' : ''}><span></span></span> Облачный режим: вся система на iSCSI стирается через 1 час</label></div></div>` : `
              <div class="callout info">${icon('hard')}<div>Пункт передаст управление жёсткому диску компьютера (int 19h / sanboot). Обычно используется, если пользователь ничего не выбрал в меню или отказался от сетевой загрузки.</div></div>`}`}
          </div>
          <label class="check-row"><span class="switch"><input type="checkbox" id="em-enabled" ${m.enabled !== false ? 'checked' : ''}><span></span></span> Показывать пункт в меню загрузки</label>
        </div>
        <div class="modal-foot">
          <button class="btn btn-ghost" type="button" data-close="1">Отмена</button>
          <button class="btn btn-primary" type="button" id="em-save" ${entryModal.saving ? 'disabled' : ''}>${entryModal.saving ? '<span class="spinner"></span> Сохранение…' : icon('check') + ' Сохранить запись'}</button>
        </div>
      </div>
      ${filesDatalist()}
      <input type="file" id="modal-file-input" hidden>`;

    $('#em-title').addEventListener('input', (e) => { entryModal.data.title = e.target.value; });
    $('#em-cmdline') && $('#em-cmdline').addEventListener('input', (e) => { entryModal.data.cmdline = e.target.value; });
    $('#em-enabled').addEventListener('change', (e) => { entryModal.data.enabled = e.target.checked; });
    const cloudChk = $('#em-cloud', root);
    if (cloudChk) cloudChk.addEventListener('change', (e) => { entryModal.data.cloud = e.target.checked; });
    $$('#em-types .seg-btn', root).forEach((b) => b.addEventListener('click', () => {
      if (entryModal.data.type === b.dataset.type) return;
      entryModal.data.type = b.dataset.type;
      renderEntryModal();
    }));
    ['kernel', 'initrd', 'iso', 'wim', 'bcd', 'sdi', 'bootmgr'].forEach((field) => {
      const inp = $('#em-' + field, root);
      if (inp) inp.addEventListener('input', () => { entryModal.data[field] = inp.value; });
    });
    $$('.file-field', root).forEach((ff) => wireFileField(ff));
    $('#em-save', root).addEventListener('click', saveEntry);
    $$('[data-close]', root).forEach((b) => b.addEventListener('click', closeModal));
  }

  function wireFileField(ff) {
    const field = ff.dataset.field;
    const drop = ff.querySelector('.ff-drop-hint');
    const browse = ff.querySelector('[data-ff-browse]');
    const input = ff.querySelector('input[type="text"]');
    const fileInput = $('#modal-file-input');
    if (browse) browse.addEventListener('click', () => {
      pendingEntryField = field;
      fileInput.value = '';
      fileInput.click();
    });
    // make whole field a drop target
    ff.addEventListener('dragover', (ev) => {
      if (!ev.dataTransfer || !Array.from(ev.dataTransfer.types || []).includes('Files')) return;
      ev.preventDefault();
      ev.stopPropagation();
      ev.dataTransfer.dropEffect = 'copy';
      ff.classList.add('drag-over');
    });
    ff.addEventListener('dragleave', (ev) => {
      if (ff.contains(ev.relatedTarget)) return;
      ff.classList.remove('drag-over');
    });
    ff.addEventListener('drop', (ev) => {
      if (!ev.dataTransfer || !ev.dataTransfer.files || !ev.dataTransfer.files.length) return;
      ev.preventDefault();
      ev.stopPropagation();
      ev.stopImmediatePropagation();
      if (window.__hideDropOverlay) window.__hideDropOverlay();
      ff.classList.remove('drag-over');
      const file = ev.dataTransfer.files[0];
      uploadForField(ff, field, file);
    });
  }

  function uploadForField(ff, field, file) {
    const prog = ff.querySelector('.ff-progress');
    const bar = ff.querySelector('.ff-progress .progress > i');
    const pct = ff.querySelector('.ff-pct');
    const status = ff.querySelector('.ff-status');
    const input = ff.querySelector('input[type="text"]');
    prog.classList.remove('hidden');
    bar.style.width = '0%';
    pct.textContent = '0%';
    status.className = 'ff-status';
    status.textContent = `Загрузка ${file.name}…`;
    const xhr = new XMLHttpRequest();
    xhr.open('PUT', `/api/upload?name=${encodeURIComponent(file.name)}`);
    xhr.setRequestHeader('Content-Type', 'application/octet-stream');
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) {
        const p = Math.round((e.loaded / e.total) * 100);
        bar.style.width = p + '%';
        pct.textContent = p + '%';
      }
    };
    xhr.onload = () => {
      let data = null;
      try { data = JSON.parse(xhr.responseText); } catch (e) { /* ignore */ }
      if (xhr.status >= 200 && xhr.status < 300 && data && data.ok) {
        bar.style.width = '100%';
        pct.textContent = '100%';
        if (entryModal) entryModal.data[field] = data.name;
        if (input) input.value = data.name;
        status.className = 'ff-status ok';
        status.textContent = `Загружено: ${data.name} (${fmtSize(data.size)})`;
        if (data.state) applyState(data.state, false);
        toast(`Файл ${data.name} загружен в TFTP-корень`, 'success');
        setTimeout(() => prog.classList.add('hidden'), 900);
      } else {
        status.className = 'ff-status err';
        status.textContent = (data && data.error) || `Ошибка загрузки (${xhr.status})`;
      }
    };
    xhr.onerror = () => {
      status.className = 'ff-status err';
      status.textContent = 'Сетевая ошибка при загрузке';
    };
    xhr.send(file);
  }

  async function saveEntry() {
    if (!entryModal || entryModal.saving) return;
    const m = entryModal.data;
    const payload = { title: m.title, type: m.type, enabled: m.enabled !== false };
    if (m.type === 'linux') {
      payload.kernel = m.kernel || '';
      payload.initrd = m.initrd || '';
      payload.cmdline = m.cmdline || '';
    } else if (m.type === 'iso') {
      payload.iso = m.iso || '';
    } else if (m.type === 'iscsi') {
      payload.cloud = !!m.cloud;
    } else if (m.type === 'wimboot') {
      payload.wim = m.wim || '';
      payload.bcd = m.bcd || '';
      payload.sdi = m.sdi || '';
      payload.bootmgr = m.bootmgr || '';
    }
    if (!String(payload.title || '').trim()) {
      entryModal.error = 'Укажите название пункта меню';
      renderEntryModal();
      return;
    }
    if (m.type === 'linux' && !String(payload.kernel).trim()) {
      entryModal.error = 'Укажите ядро: выберите файл из списка или перетащите его в поле «Ядро»';
      renderEntryModal();
      return;
    }
    if (m.type === 'wimboot' && (!String(payload.wim).trim() || !String(payload.bcd).trim() || !String(payload.sdi).trim())) {
      entryModal.error = 'Укажите boot.wim, BCD и boot.sdi для wimboot';
      renderEntryModal();
      return;
    }
    if (m.type === 'iso' && !String(payload.iso).trim()) {
      entryModal.error = 'Укажите ISO-образ: выберите файл или перетащите его в поле';
      renderEntryModal();
      return;
    }
    entryModal.saving = true;
    entryModal.error = '';
    renderEntryModal();
    try {
      if (entryModal.id) {
        await api('PUT', `/api/entries/${encodeURIComponent(entryModal.id)}`, payload);
        toast('Запись сохранена', 'success');
      } else {
        await api('POST', '/api/entries', payload);
        toast('Запись добавлена', 'success');
      }
      closeModal();
      renderTab();
    } catch (e) {
      entryModal.saving = false;
      entryModal.error = e.message;
      renderEntryModal();
    }
  }

  // ---------------------------------------------------------------------
  // FILES + UPLOADS
  // ---------------------------------------------------------------------
  const CAT_NAMES = { iso: 'ISO', kernel: 'Ядро', initrd: 'Initrd', firmware: 'Прошивка', archive: 'Архив', other: 'Файл' };
  const CAT_ICONS = { iso: 'disc', kernel: 'zap', initrd: 'cpu', firmware: 'cpu', archive: 'archive', other: 'file' };

  function renderFiles() {
    const root = $('#tab-files');
    const base = S.status.http.base || `http://${S.status.server_ip || 'IP'}:${S.status.http.port}`;

    const uploadList = uploads.length ? `<div class="upload-list">${uploads.map((u) => `
        <div class="upload-item ${u.status}">
          <div class="upload-top">
            <span class="upload-name">${esc(u.name)}</span>
            <span class="upload-meta">${u.status === 'uploading' ? `${fmtSize(u.loaded)} из ${fmtSize(u.size)} · ${u.pct}%` : u.status === 'done' ? `Готово: ${esc(u.finalName || u.name)}` : `Ошибка: ${esc(u.error || '')}`}</span>
          </div>
          <div class="progress ${u.status === 'uploading' && u.pct === 0 ? 'busy' : ''}"><i style="width:${u.status === 'error' ? 100 : u.pct}%"></i></div>
        </div>`).join('')}</div>` : '';

    const rows = S.files.map((f) => `
      <tr>
        <td><div class="file-cell">
          <div class="file-ico ${f.category}">${icon(CAT_ICONS[f.category] || 'file')}</div>
          <div style="min-width:0">
            <div class="file-name">${esc(f.name)}</div>
            ${f.used_by && f.used_by.length ? `<div class="file-refs">${f.used_by.map((t) => `<span class="ref-chip">${esc(t)}</span>`).join('')}</div>` : ''}
          </div>
        </div></td>
        <td><span class="cat-badge ${f.category}">${CAT_NAMES[f.category] || 'Файл'}</span></td>
        <td><span class="file-size">${esc(f.size_text)}</span></td>
        <td><span class="seen" title="${esc(fullTime(f.mtime))}">${esc(relTime(f.mtime))}</span></td>
        <td><div class="row-actions">
          <a class="btn btn-icon btn-ghost" href="/files/${encodeURIComponent(f.name)}" title="Скачать по HTTP" download>${icon('download')}</a>
          <button class="btn btn-icon btn-ghost" data-action="file-delete" data-name="${esc(f.name)}" title="Удалить файл">${icon('trash')}</button>
        </div></td>
      </tr>`).join('');

    root.innerHTML = `
      <div class="section-head">
        <div>
          <h1>Файлы TFTP-корня</h1>
          <p>Всё, что лежит в корне TFTP, доступно клиентам по TFTP и по HTTP. Перетащите файлы в любое место окна или нажмите на область ниже — ядра, initrd, ISO и архивы загрузятся в корень.</p>
        </div>
        <div class="actions">
          <button class="btn btn-primary" data-action="files-browse">${icon('upload')} Выбрать файлы</button>
        </div>
      </div>
      <div class="dropzone" id="dropzone" data-action="files-browse">
        <div class="dropzone-ico">${icon('upload')}</div>
        <div class="dropzone-title">Перетащите файлы сюда или <span>нажмите для выбора</span></div>
        <div class="dropzone-sub">Кириллица в именах заменяется на латиницу, при совпадении имени файл получит суффикс -2, -3… Поддерживаются файлы любого размера, прогресс виден ниже.</div>
      </div>
      ${uploadList}
      <div class="files-hint">
        ${icon('link', 'ico ico-sm')} HTTP-раздача для iPXE: <code>${esc(base)}/files/&lt;имя&gt;</code>
        <span class="dim">· TFTP-корень: <code>${esc(S.status.tftp.root)}</code></span>
      </div>
      ${S.files.length ? `<div class="files-card"><table class="files-table">
          <thead><tr><th>Файл</th><th>Тип</th><th>Размер</th><th>Изменён</th><th></th></tr></thead>
          <tbody>${rows}</tbody></table></div>`
        : `<div class="empty"><div class="empty-ico">${icon('folder', 'ico-lg')}</div><h3>Файлов пока нет</h3><p>Загрузите сюда ядро и initrd (или ISO-образ), затем добавьте загрузочную запись — и компьютер сможет загрузиться по сети.</p><button class="btn btn-primary" data-action="files-browse">${icon('upload')} Загрузить файлы</button></div>`}`;
  }

  function enqueueUpload(file) {
    uploads.push({ id: ++uploadSeq, name: file.name, size: file.size, loaded: 0, pct: 0, status: 'queued', error: '', finalName: '' });
    const item = uploads[uploads.length - 1];
    uploadQueue.push({ file, item });
    pumpUploads();
    if (tab !== 'files') {
      // switch to files so the user sees progress
      setTab('files');
    } else {
      renderFiles();
    }
    return item;
  }

  function pumpUploads() {
    while (activeUploads < MAX_PARALLEL_UPLOADS && uploadQueue.length) {
      const { file, item } = uploadQueue.shift();
      startUpload(file, item);
    }
  }

  function startUpload(file, item) {
    activeUploads++;
    item.status = 'uploading';
    const xhr = new XMLHttpRequest();
    xhr.open('PUT', `/api/upload?name=${encodeURIComponent(file.name)}`);
    xhr.setRequestHeader('Content-Type', 'application/octet-stream');
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) {
        item.loaded = e.loaded;
        item.pct = Math.min(100, Math.round((e.loaded / e.total) * 100));
        if (tab === 'files') queueRender();
      }
    };
    xhr.onload = () => {
      let data = null;
      try { data = JSON.parse(xhr.responseText); } catch (e) { /* ignore */ }
      if (xhr.status >= 200 && xhr.status < 300 && data && data.ok) {
        item.status = 'done';
        item.pct = 100;
        item.loaded = item.size;
        item.finalName = data.name;
        if (data.state) applyState(data.state, false);
        const extra = data.name !== file.name ? ` (сохранён как ${data.name})` : '';
        toast(`Файл загружен: ${data.name}${extra}`, 'success');
      } else {
        item.status = 'error';
        item.error = (data && data.error) || `Ошибка ${xhr.status}`;
        toast(`${file.name}: ${item.error}`, 'error');
      }
      activeUploads--;
      pumpUploads();
      if (tab === 'files') renderTab();
      scheduleUploadCleanup();
    };
    xhr.onerror = () => {
      item.status = 'error';
      item.error = 'Сетевая ошибка';
      toast(`${file.name}: сетевая ошибка при загрузке`, 'error');
      activeUploads--;
      pumpUploads();
      if (tab === 'files') renderTab();
      scheduleUploadCleanup();
    };
    xhr.send(file);
  }

  let cleanupTimer = null;
  function scheduleUploadCleanup() {
    clearTimeout(cleanupTimer);
    cleanupTimer = setTimeout(() => {
      for (let i = uploads.length - 1; i >= 0; i--) {
        if (uploads[i].status === 'done') uploads.splice(i, 1);
      }
      if (tab === 'files') renderTab();
    }, 5000);
  }

  async function deleteFile(name) {
    const ok = await confirmDialog('Удалить файл?', `Файл «${name}» будет удалён из TFTP-корня. Загрузочные записи, которые на него ссылаются, перестанут работать.`, 'Удалить');
    if (!ok) return;
    try {
      await api('POST', '/api/files/delete', { name });
      toast('Файл удалён', 'success');
    } catch (e) {
      toast(e.message, 'error');
    }
  }

  // ---------------------------------------------------------------------
  // PLAYGROUND — virtual PC in the browser (QEMU + QMP screen stream)
  // ---------------------------------------------------------------------
  let sbLoopActive = false;
  let sbLoopAgain = false;
  let sbDrag = null;
  let sbLastMove = 0;

  function renderSandbox() {
    const root = $('#tab-playground');
    if (!root) return;
    const sb = S.sandbox || {};
    if (!root.dataset.ready) {
      const memOpts = [[1536, '1,5 ГБ'], [2304, '2,25 ГБ (рекомендуется)'], [3072, '3 ГБ'], [4096, '4 ГБ']]
        .map(([v, l]) => `<option value="${v}" ${v === 2304 ? 'selected' : ''}>${l}</option>`).join('');
      root.innerHTML = `
        <div class="section-head">
          <div>
            <h1>Песочница в браузере</h1>
            <p>Виртуальный ПК на KVM/QEMU прямо в интерфейсе: выбранная Linux-запись запускается с теми же ядром, initrd и HTTP-раздачей, что и у сетевых клиентов. Экран транслируется в браузер, клавиатура и мышь передаются в гостя.</p>
          </div>
          <div class="actions"><span class="chip" id="sandbox-state-chip"><span class="ss-dot err"></span>выключен</span></div>
        </div>
        <div class="sandbox-grid">
          <div class="card sandbox-card">
            <div class="sandbox-screen-wrap" id="sandbox-screen-wrap" tabindex="0" aria-label="Экран виртуального ПК">
              <img id="sandbox-screen" class="sandbox-screen hidden" alt="Экран виртуального ПК" draggable="false">
              <div class="sandbox-placeholder" id="sandbox-placeholder">
                <div class="sandbox-ph-ico">${icon('play', 'ico-lg')}</div>
                <h3 id="sandbox-ph-title">Виртуальный ПК выключен</h3>
                <p id="sandbox-ph-text">Выберите систему справа и нажмите «Запустить». Загрузка TempOS занимает около минуты, изменения сохраняются в отдельном образе песочницы на сервере.</p>
              </div>
            </div>
            <div class="sandbox-screen-bar">
              <span class="hint" id="sandbox-res">Экран: —</span>
              <span class="hint" id="sandbox-focus-hint">Кликните по экрану, чтобы печатать и управлять мышью</span>
              <button type="button" class="btn btn-sm btn-ghost" id="sandbox-fullscreen">${icon('expand', 'ico ico-sm')} Во весь экран</button>
            </div>
          </div>
          <div class="card sandbox-side">
            <div class="field">
              <label for="sandbox-entry">Система для запуска</label>
              <select id="sandbox-entry"></select>
            </div>
            <div class="field">
              <label for="sandbox-mem">Оперативная память</label>
              <select id="sandbox-mem">${memOpts}</select>
            </div>
            <div class="sandbox-buttons">
              <button type="button" class="btn btn-primary" id="sandbox-start">${icon('play')} Запустить</button>
              <button type="button" class="btn" id="sandbox-reset" disabled>${icon('refresh')} Перезагрузить</button>
              <button type="button" class="btn btn-danger" id="sandbox-stop" disabled>${icon('x')} Остановить</button>
            </div>
            <div class="callout info">${icon('info')}<div>Гость выходит в сеть через встроенный NAT QEMU и видит сервер как <code>10.0.2.2</code> — HTTP, NFS-overlay и iSCSI работают без настройки моста. Нужен <code>qemu-system-x86_64</code>; при наличии <code>/dev/kvm</code> используется аппаратное ускорение.</div></div>
            <div class="callout error hidden" id="sandbox-error">${icon('alert')}<div></div></div>
          </div>
        </div>`;
      root.dataset.ready = '1';
      wireSandbox(root);
    }

    const entries = (S.entries || []).filter((e) => e.type === 'linux' && e.enabled && e.kernel && e.initrd);
    const sig = entries.map((e) => e.id + '\u0000' + e.title).join('\u0001');
    const sel = $('#sandbox-entry', root);
    if (sel && sel.dataset.sig !== sig) {
      const prev = sel.value;
      sel.innerHTML = entries.length
        ? entries.map((e) => `<option value="${esc(e.id)}">${esc(e.title)}</option>`).join('')
        : '<option value="">Нет включённых Linux-записей</option>';
      sel.dataset.sig = sig;
      const want = (sb.running && sb.entry_id) ? sb.entry_id : (prev || S.config.tempos_entry_id || (entries[0] && entries[0].id) || '');
      if (want && entries.some((e) => e.id === want)) sel.value = want;
    }

    const running = !!sb.running;
    const chip = $('#sandbox-state-chip', root);
    if (chip) {
      chip.innerHTML = running
        ? `<span class="ss-dot ok"></span>работает${sb.entry_title ? ' · ' + esc(sb.entry_title) : ''}`
        : sb.error ? '<span class="ss-dot err"></span>ошибка' : '<span class="ss-dot err"></span>выключен';
    }
    const startBtn = $('#sandbox-start', root);
    const resetBtn = $('#sandbox-reset', root);
    const stopBtn = $('#sandbox-stop', root);
    const memSel = $('#sandbox-mem', root);
    if (startBtn) {
      startBtn.disabled = running || !entries.length || sb.available === false;
      startBtn.title = sb.available === false ? 'QEMU не установлен на сервере' : '';
    }
    if (resetBtn) resetBtn.disabled = !running;
    if (stopBtn) stopBtn.disabled = !running;
    if (sel) sel.disabled = running || !entries.length;
    if (memSel) {
      memSel.disabled = running;
      if (running && sb.mem_mb && Array.from(memSel.options).some((o) => o.value === String(sb.mem_mb))) memSel.value = String(sb.mem_mb);
    }
    const errBox = $('#sandbox-error', root);
    if (errBox) {
      errBox.classList.toggle('hidden', !sb.error);
      const txt = errBox.querySelector('div:last-child');
      if (txt) txt.textContent = sb.error || '';
    }

    const img = $('#sandbox-screen', root);
    const ph = $('#sandbox-placeholder', root);
    const res = $('#sandbox-res', root);
    if (running) {
      if (img && img.getAttribute('src')) {
        img.classList.remove('hidden');
        if (ph) ph.classList.add('hidden');
      } else {
        if (img) img.classList.add('hidden');
        if (ph) ph.classList.remove('hidden');
        const t = $('#sandbox-ph-title', root);
        const p = $('#sandbox-ph-text', root);
        if (t) t.textContent = 'Загрузка…';
        if (p) p.textContent = 'QEMU запускает виртуальный ПК. Первый кадр появится через несколько секунд.';
      }
      ensureSandboxLoop();
    } else {
      if (img) { img.classList.add('hidden'); img.removeAttribute('src'); }
      if (ph) {
        ph.classList.remove('hidden');
        const t = $('#sandbox-ph-title', root);
        const p = $('#sandbox-ph-text', root);
        if (t) t.textContent = sb.error ? 'Виртуальный ПК не запущен' : 'Виртуальный ПК выключен';
        if (p) p.textContent = sb.error
          ? 'Подробности ошибки — в блоке справа. Можно выбрать другую запись или повторить запуск.'
          : 'Выберите систему справа и нажмите «Запустить». Загрузка TempOS занимает около минуты, изменения сохраняются в отдельном образе песочницы на сервере.';
      }
      if (res) res.textContent = 'Экран: —';
    }
  }

  function ensureSandboxLoop() {
    if (sbLoopActive) { sbLoopAgain = true; return; }
    sbLoopActive = true;
    sbLoopAgain = false;
    sandboxFrameLoop()
      .catch(() => {})
      .finally(() => {
        sbLoopActive = false;
        if (sbLoopAgain) {
          sbLoopAgain = false;
          if (S && S.sandbox && S.sandbox.running && tab === 'playground') ensureSandboxLoop();
        }
      });
  }

  async function sandboxFrameLoop() {
    while (S && S.sandbox && S.sandbox.running && tab === 'playground') {
      const img = $('#sandbox-screen');
      if (!img) break;
      let resp;
      try {
        resp = await fetch('/api/sandbox/screen?t=' + Date.now(), { cache: 'no-store' });
      } catch (e) {
        await new Promise((r) => setTimeout(r, 900));
        continue;
      }
      if (!resp.ok) {
        try {
          const r = await fetch('/api/state', { cache: 'no-store' });
          if (r.ok) { applyState(await r.json(), false); if (tab === 'playground') renderSandbox(); }
        } catch (e) { /* ignore */ }
        break;
      }
      let blob;
      try { blob = await resp.blob(); } catch (e) { break; }
      if (!(S && S.sandbox && S.sandbox.running && tab === 'playground')) break;
      const url = URL.createObjectURL(blob);
      img.src = url;
      setTimeout(() => { try { URL.revokeObjectURL(url); } catch (e) { /* ignore */ } }, 2500);
      await new Promise((r) => setTimeout(r, 320));
    }
  }

  function wireSandbox(root) {
    const wrap = $('#sandbox-screen-wrap', root);
    const img = $('#sandbox-screen', root);

    if (img) {
      img.addEventListener('load', () => {
        if (!(S && S.sandbox && S.sandbox.running)) return;
        img.classList.remove('hidden');
        const ph = $('#sandbox-placeholder', root);
        if (ph) ph.classList.add('hidden');
        const res = $('#sandbox-res', root);
        if (res) res.textContent = `Экран: ${img.naturalWidth}×${img.naturalHeight}`;
      });
    }

    const startBtn = $('#sandbox-start', root);
    if (startBtn) startBtn.addEventListener('click', async () => {
      const entrySel = $('#sandbox-entry', root);
      const memSel = $('#sandbox-mem', root);
      const entry_id = entrySel ? entrySel.value : '';
      const mem_mb = memSel ? Number(memSel.value) : 2304;
      if (!entry_id) { toast('Нет доступной Linux-записи для запуска', 'error'); return; }
      startBtn.disabled = true;
      try {
        await api('POST', '/api/sandbox/start', { entry_id, mem_mb });
        toast('Виртуальный ПК запускается…', 'success');
        renderTab();
        if (wrap) wrap.focus();
      } catch (e) {
        toast(e.message, 'error');
        renderTab();
      }
    });

    const stopBtn = $('#sandbox-stop', root);
    if (stopBtn) stopBtn.addEventListener('click', async () => {
      stopBtn.disabled = true;
      try {
        await api('POST', '/api/sandbox/stop', {});
        toast('Виртуальный ПК остановлен', 'success');
        renderTab();
      } catch (e) { toast(e.message, 'error'); renderTab(); }
    });

    const resetBtn = $('#sandbox-reset', root);
    if (resetBtn) resetBtn.addEventListener('click', async () => {
      resetBtn.disabled = true;
      try {
        await api('POST', '/api/sandbox/reset', {});
        toast('Виртуальный ПК перезагружается', 'success');
        renderTab();
        if (wrap) wrap.focus();
      } catch (e) { toast(e.message, 'error'); renderTab(); }
    });

    const fsBtn = $('#sandbox-fullscreen', root);
    if (fsBtn && wrap) fsBtn.addEventListener('click', async () => {
      try {
        if (document.fullscreenElement) await document.exitFullscreen();
        else await wrap.requestFullscreen();
        wrap.focus();
      } catch (e) { toast('Полноэкранный режим недоступен', 'error'); }
    });
    if (wrap) {
      document.addEventListener('fullscreenchange', () => { if (document.fullscreenElement === wrap) wrap.focus(); });
    }

    if (!wrap) return;

    wrap.addEventListener('keydown', (ev) => {
      if (!(S && S.sandbox && S.sandbox.running)) return;
      const mods = [];
      if (ev.ctrlKey) mods.push('ctrl');
      if (ev.altKey) mods.push('alt');
      if (ev.shiftKey) mods.push('shift');
      if (ev.metaKey) mods.push('meta_l');
      if (['Shift', 'Control', 'Alt', 'Meta', 'OS'].includes(ev.key)) { ev.preventDefault(); return; }
      ev.preventDefault();
      api('POST', '/api/sandbox/key', { code: ev.code || '', key: ev.key || '', mods }).catch(() => {});
    });

    const coords = (ev) => {
      const r = img ? img.getBoundingClientRect() : wrap.getBoundingClientRect();
      return {
        x: r.width ? Math.min(1, Math.max(0, (ev.clientX - r.left) / r.width)) : 0.5,
        y: r.height ? Math.min(1, Math.max(0, (ev.clientY - r.top) / r.height)) : 0.5,
      };
    };
    const sendMouse = (body) => api('POST', '/api/sandbox/mouse', body).catch(() => {});
    const buttons = ['left', 'middle', 'right'];

    wrap.addEventListener('pointerdown', (ev) => {
      if (!(S && S.sandbox && S.sandbox.running)) return;
      wrap.focus();
      if (ev.target !== img) return;
      ev.preventDefault();
      const p = coords(ev);
      const button = buttons[ev.button] || 'left';
      sbDrag = { pointerId: ev.pointerId, button };
      try { wrap.setPointerCapture(ev.pointerId); } catch (e) { /* ignore */ }
      sendMouse({ action: 'down', x: p.x, y: p.y, button });
    });
    wrap.addEventListener('pointermove', (ev) => {
      if (!sbDrag || ev.pointerId !== sbDrag.pointerId) return;
      const now = Date.now();
      if (now - sbLastMove < 50) return;
      sbLastMove = now;
      const p = coords(ev);
      sendMouse({ action: 'move', x: p.x, y: p.y });
    });
    const endDrag = (ev) => {
      if (!sbDrag || ev.pointerId !== sbDrag.pointerId) return;
      const p = coords(ev);
      const button = sbDrag.button;
      sbDrag = null;
      sendMouse({ action: 'up', x: p.x, y: p.y, button });
    };
    wrap.addEventListener('pointerup', endDrag);
    wrap.addEventListener('pointercancel', endDrag);
    wrap.addEventListener('contextmenu', (ev) => ev.preventDefault());
    wrap.addEventListener('wheel', (ev) => {
      if (!(S && S.sandbox && S.sandbox.running)) return;
      ev.preventDefault();
      const p = coords(ev);
      sendMouse({ action: 'wheel', x: p.x, y: p.y, button: ev.deltaY < 0 ? 'wheel-up' : 'wheel-down' });
    }, { passive: false });
  }

  // ---------------------------------------------------------------------
  // RTOS SERVER — PXE server on FreeRTOS + QEMU PXE demo client
  // ---------------------------------------------------------------------
  let rtosFull = null;
  let rtosLoopActive = false;
  let rtosScreenLoopActive = false;
  let rtosBuildWasRunning = false;

  function renderRtos() {
    const root = $('#tab-rtos');
    if (!root) return;
    const r = Object.assign({}, rtosFull || {}, S.rtos || {});
    const running = !!r.server_running;
    const clientRunning = !!r.client_running;
    const buildRunning = !!r.build_running;

    if (!root.dataset.ready) {
      root.innerHTML = `
        <div class="section-head">
          <div>
            <h1>PXE-сервер на RTOS</h1>
            <p>Настоящий PXE-сервер на ядре реального времени FreeRTOS (ARM Cortex-M3, MPS2-AN385) в QEMU: DHCP/67, TFTP/69 и HTTP/80 работают прямо на микроконтроллере. Загрузчики iPXE, iPXE-скрипт и демо-ядро вшиты в прошивку. Справа можно запустить демо-клиент PXE и посмотреть его экран.</p>
          </div>
          <div class="actions"><span class="chip" id="rtos-state-chip"><span class="ss-dot err"></span>выключен</span></div>
        </div>
        <div class="sandbox-grid">
          <div class="card sandbox-card">
            <div class="sandbox-screen-wrap" id="rtos-screen-wrap" aria-label="Экран демо-клиента PXE">
              <img id="rtos-screen" class="sandbox-screen hidden" alt="Экран демо-клиента PXE" draggable="false">
              <div class="sandbox-placeholder" id="rtos-placeholder">
                <div class="sandbox-ph-ico">${icon('cpu', 'ico-lg')}</div>
                <h3 id="rtos-ph-title">Демо-клиент PXE не запущен</h3>
                <p id="rtos-ph-text">Запустите RTOS-сервер, затем демо-клиент: он пройдёт цепочку PXE ROM → DHCP → TFTP (iPXE) → HTTP (демо-ядро) и покажет экран, загруженный по сети с FreeRTOS-сервера.</p>
              </div>
            </div>
            <div class="sandbox-screen-bar">
              <span class="hint" id="rtos-res">Экран: —</span>
              <span class="hint">Цепочка: PXE ROM → DHCP → TFTP → iPXE → HTTP → multiboot</span>
            </div>
          </div>
          <div class="card sandbox-side rtos-side">
            <div class="rtos-block">
              <div class="rtos-row"><strong>RTOS-сервер</strong><span class="chip" id="rtos-srv-chip"><span class="ss-dot err"></span>выключен</span></div>
              <div class="rtos-services" id="rtos-services"></div>
              <div class="rtos-buttons">
                <button type="button" class="btn btn-primary" id="rtos-start">${icon('play')} Запустить сервер</button>
                <button type="button" class="btn" id="rtos-build">${icon('refresh')} Собрать из исходников</button>
                <button type="button" class="btn btn-danger" id="rtos-stop">${icon('x')} Остановить сервер</button>
              </div>
              <div class="hint" id="rtos-build-hint"></div>
            </div>
            <div class="rtos-block">
              <strong>Демо-клиент PXE (QEMU x86_64)</strong>
              <div class="field">
                <label for="rtos-platform">Платформа загрузки</label>
                <select id="rtos-platform">
                  <option value="bios">Legacy BIOS — undionly.kpxe</option>
                  <option value="uefi">UEFI — ipxe.efi (OVMF)</option>
                </select>
              </div>
              <div class="rtos-buttons">
                <button type="button" class="btn btn-primary" id="rtos-client-start">${icon('play')} Запустить клиент</button>
                <button type="button" class="btn" id="rtos-client-reset" disabled>${icon('refresh')} Перезагрузить</button>
                <button type="button" class="btn btn-danger" id="rtos-client-stop" disabled>${icon('x')} Остановить клиент</button>
              </div>
            </div>
            <div class="callout info">${icon('info')}<div>Сервер: <code>${esc(r.ip || '192.168.50.1')}</code>, MAC <code>${esc(r.mac || '')}</code>, пул DHCP <code>${esc(r.pool || '')}</code>. Демо-клиент подключён к серверу изолированным виртуальным L2-сегментом QEMU (<code>127.0.0.1:${Number(r.port) || 'авто'}</code>), поэтому реальная сеть и режим DHCP PXE Studio не затрагиваются.</div></div>
            <div class="callout error hidden" id="rtos-error">${icon('alert')}<div></div></div>
          </div>
        </div>
        <div class="card rtos-console-card">
          <div class="rtos-console-head"><strong>Консоль RTOS-сервера (UART0)</strong><span class="hint" id="rtos-console-meta">выключена</span></div>
          <pre class="rtos-console" id="rtos-console">Сервер не запущен.</pre>
        </div>`;
      root.dataset.ready = '1';
      wireRtos(root);
    }

    const chip = $('#rtos-state-chip', root);
    if (chip) {
      if (buildRunning) chip.innerHTML = '<span class="ss-dot warn"></span>сборка…';
      else if (running && clientRunning) chip.innerHTML = '<span class="ss-dot ok"></span>сервер и клиент работают';
      else if (running) chip.innerHTML = '<span class="ss-dot ok"></span>сервер работает';
      else if (r.error) chip.innerHTML = '<span class="ss-dot err"></span>ошибка';
      else chip.innerHTML = '<span class="ss-dot err"></span>выключен';
    }
    const srvChip = $('#rtos-srv-chip', root);
    if (srvChip) {
      srvChip.innerHTML = running
        ? `<span class="ss-dot ok"></span>работает${r.port ? ' · :' + Number(r.port) : ''}`
        : '<span class="ss-dot err"></span>выключен';
    }

    const svc = r.services || {};
    const svcEl = $('#rtos-services', root);
    if (svcEl) {
      const defs = [['dhcp', 'DHCP/67'], ['tftp', 'TFTP/69'], ['http', 'HTTP/80']];
      svcEl.innerHTML = defs.map(([k, label]) =>
        `<span class="chip rtos-svc ${svc[k] ? 'on' : ''}"><span class="ss-dot ${svc[k] ? 'ok' : 'err'}"></span>${label}</span>`).join('');
    }

    const avail = r.available || {};
    const startBtn = $('#rtos-start', root);
    const stopBtn = $('#rtos-stop', root);
    const buildBtn = $('#rtos-build', root);
    if (startBtn) {
      startBtn.disabled = running || buildRunning || !r.elf_exists || avail.arm_qemu === false;
      startBtn.title = !r.elf_exists ? 'Сначала соберите сервер из исходников'
        : avail.arm_qemu === false ? 'Не установлен qemu-system-arm' : '';
    }
    if (stopBtn) stopBtn.disabled = !running;
    if (buildBtn) {
      buildBtn.disabled = buildRunning || avail.builder === false;
      buildBtn.title = avail.builder === false ? 'Не установлен arm-none-eabi-gcc' : '';
      buildBtn.innerHTML = buildRunning ? `${icon('refresh')} Сборка…` : `${icon('refresh')} Собрать из исходников`;
    }
    const hint = $('#rtos-build-hint', root);
    if (hint) {
      let t;
      if (buildRunning) t = 'Идёт компиляция FreeRTOS + FreeRTOS+TCP + PXE-сервисов и демо-ядра…';
      else if (r.build_error) t = r.build_error;
      else if (r.elf_exists) {
        t = `pxe-rtos.elf · ${fmtSize(r.elf_bytes)}`;
        if (r.built_at) t += ` · ${String(r.built_at).replace('T', ' ').replace('+00:00', ' UTC')}`;
        if (r.sha256) t += ` · sha256 ${String(r.sha256).slice(0, 12)}…`;
      } else t = 'ELF ещё не собран. Нужны arm-none-eabi-gcc, gcc и ld (для демо-ядра).';
      hint.textContent = t;
      hint.className = 'hint' + ((r.build_error || r.error) && !buildRunning ? ' rtos-err-text' : '');
    }

    const platSel = $('#rtos-platform', root);
    if (platSel) {
      platSel.disabled = clientRunning;
      if (clientRunning && r.platform) platSel.value = r.platform;
    }
    const cStart = $('#rtos-client-start', root);
    const cReset = $('#rtos-client-reset', root);
    const cStop = $('#rtos-client-stop', root);
    if (cStart) {
      cStart.disabled = !running || clientRunning;
      cStart.title = !running ? 'Сначала запустите RTOS-сервер' : '';
    }
    if (cReset) cReset.disabled = !clientRunning;
    if (cStop) cStop.disabled = !clientRunning;

    const errBox = $('#rtos-error', root);
    if (errBox) {
      const errText = r.error || r.build_error || '';
      errBox.classList.toggle('hidden', !errText);
      const txt = errBox.querySelector('div:last-child');
      if (txt) txt.textContent = errText;
    }

    const con = $('#rtos-console', root);
    if (con) {
      const lines = r.serial || [];
      const txt = lines.length ? lines.join('\n') : (running ? 'Ожидание вывода…' : 'Сервер не запущен.');
      if (con.textContent !== txt) {
        const nearBottom = con.scrollHeight - con.scrollTop - con.clientHeight < 40;
        con.textContent = txt;
        if (nearBottom) con.scrollTop = con.scrollHeight;
      }
    }
    const cmeta = $('#rtos-console-meta', root);
    if (cmeta) cmeta.textContent = running ? `UART · ${(r.serial || []).length} строк` : 'выключена';

    const img = $('#rtos-screen', root);
    const ph = $('#rtos-placeholder', root);
    if (clientRunning) {
      if (img && img.getAttribute('src')) {
        img.classList.remove('hidden');
        if (ph) ph.classList.add('hidden');
      } else {
        if (img) img.classList.add('hidden');
        if (ph) {
          ph.classList.remove('hidden');
          const t = $('#rtos-ph-title', root);
          const p = $('#rtos-ph-text', root);
          if (t) t.textContent = 'Загрузка демо-клиента…';
          if (p) p.textContent = 'Клиент стартует с PXE ROM: DHCP → TFTP (iPXE) → HTTP (демо-ядро). Экран появится через несколько секунд.';
        }
      }
      ensureRtosScreenLoop();
    } else {
      if (img) { img.classList.add('hidden'); img.removeAttribute('src'); }
      const res = $('#rtos-res', root);
      if (res) res.textContent = 'Экран: —';
      if (ph) {
        ph.classList.remove('hidden');
        const t = $('#rtos-ph-title', root);
        const p = $('#rtos-ph-text', root);
        if (t) t.textContent = running ? 'Демо-клиент PXE не запущен' : 'Демо-клиент PXE не запущен';
        if (p) p.textContent = running
          ? 'Сервер работает. Выберите платформу справа и нажмите «Запустить клиент» — он загрузится по сети с RTOS-сервера.'
          : 'Запустите RTOS-сервер, затем демо-клиент: он пройдёт цепочку PXE ROM → DHCP → TFTP (iPXE) → HTTP (демо-ядро) и покажет экран, загруженный по сети с FreeRTOS-сервера.';
      }
    }
    ensureRtosLoop();
  }

  function ensureRtosLoop() {
    if (rtosLoopActive) return;
    rtosLoopActive = true;
    rtosPollLoop()
      .catch(() => {})
      .finally(() => {
        rtosLoopActive = false;
        if (tab === 'rtos') ensureRtosLoop();
      });
  }

  async function rtosPollLoop() {
    while (tab === 'rtos') {
      try {
        const resp = await fetch('/api/rtos?t=' + Date.now(), { cache: 'no-store' });
        if (resp.ok) {
          const data = await resp.json();
          if (tab !== 'rtos') break;
          if (rtosBuildWasRunning && !data.build_running) {
            if (data.build_error) toast('Сборка RTOS-сервера не удалась', 'error');
            else toast('RTOS-сервер собран из исходников', 'success');
          }
          rtosBuildWasRunning = !!data.build_running;
          rtosFull = data;
          renderRtos();
        }
      } catch (e) { /* сеть недоступна — повторим */ }
      await new Promise((res) => setTimeout(res, 900));
    }
  }

  function ensureRtosScreenLoop() {
    if (rtosScreenLoopActive) return;
    rtosScreenLoopActive = true;
    rtosScreenFrameLoop()
      .catch(() => {})
      .finally(() => {
        rtosScreenLoopActive = false;
        if (S && S.rtos && S.rtos.client_running && tab === 'rtos') ensureRtosScreenLoop();
      });
  }

  async function rtosScreenFrameLoop() {
    while (S && S.rtos && S.rtos.client_running && tab === 'rtos') {
      const img = $('#rtos-screen');
      if (!img) break;
      let resp;
      try {
        resp = await fetch('/api/rtos/screen?t=' + Date.now(), { cache: 'no-store' });
      } catch (e) {
        await new Promise((r) => setTimeout(r, 800));
        continue;
      }
      if (!resp.ok) {
        try {
          const r = await fetch('/api/rtos?t=' + Date.now(), { cache: 'no-store' });
          if (r.ok) rtosFull = await r.json();
        } catch (e) { /* ignore */ }
        if (tab === 'rtos') renderRtos();
        break;
      }
      let blob;
      try { blob = await resp.blob(); } catch (e) { break; }
      if (!(S && S.rtos && S.rtos.client_running && tab === 'rtos')) break;
      const url = URL.createObjectURL(blob);
      img.src = url;
      setTimeout(() => { try { URL.revokeObjectURL(url); } catch (e) { /* ignore */ } }, 2500);
      await new Promise((r) => setTimeout(r, 350));
    }
  }

  function wireRtos(root) {
    const img = $('#rtos-screen', root);
    if (img) {
      img.addEventListener('load', () => {
        if (!(S && S.rtos && S.rtos.client_running)) return;
        img.classList.remove('hidden');
        const ph = $('#rtos-placeholder', root);
        if (ph) ph.classList.add('hidden');
        const res = $('#rtos-res', root);
        if (res) res.textContent = `Экран: ${img.naturalWidth}×${img.naturalHeight}`;
      });
    }

    const applyFull = (res) => {
      if (res && res.rtos) rtosFull = res.rtos;
      if (res && typeof res.build_running === 'boolean') {
        rtosFull = Object.assign({}, rtosFull || {}, {
          build_running: res.build_running,
          build_error: res.build_error || '',
          build_started: res.build_started,
          build_finished: res.build_finished,
          build_log: res.build_log,
        });
        rtosBuildWasRunning = !!res.build_running;
      }
      renderRtos();
    };

    const onClick = (id, fn) => {
      const btn = $('#' + id, root);
      if (btn) btn.addEventListener('click', fn);
    };

    onClick('rtos-start', async () => {
      try {
        const res = await api('POST', '/api/rtos/start', {});
        applyFull(res);
        toast('RTOS-сервер (FreeRTOS) запущен', 'success');
      } catch (e) {
        toast(e.message, 'error');
        renderRtos();
      }
    });

    onClick('rtos-stop', async () => {
      try {
        const res = await api('POST', '/api/rtos/stop', {});
        applyFull(res);
        toast('RTOS-сервер остановлен', 'success');
      } catch (e) { toast(e.message, 'error'); renderRtos(); }
    });

    onClick('rtos-build', async () => {
      try {
        const res = await api('POST', '/api/rtos/build', {});
        applyFull(res);
        rtosBuildWasRunning = true;
        toast('Сборка RTOS-сервера запущена', 'success');
      } catch (e) { toast(e.message, 'error'); renderRtos(); }
    });

    onClick('rtos-client-start', async () => {
      const sel = $('#rtos-platform', root);
      const platform = sel ? sel.value : 'bios';
      try {
        const res = await api('POST', '/api/rtos/client/start', { platform });
        applyFull(res);
        toast('Демо-клиент PXE запускается…', 'success');
      } catch (e) { toast(e.message, 'error'); renderRtos(); }
    });

    onClick('rtos-client-stop', async () => {
      try {
        const res = await api('POST', '/api/rtos/client/stop', {});
        applyFull(res);
        toast('Демо-клиент остановлен', 'success');
      } catch (e) { toast(e.message, 'error'); renderRtos(); }
    });

    onClick('rtos-client-reset', async () => {
      try {
        const res = await api('POST', '/api/rtos/client/reset', {});
        applyFull(res);
        toast('Демо-клиент перезагружается', 'success');
      } catch (e) { toast(e.message, 'error'); renderRtos(); }
    });
  }

  // ---------------------------------------------------------------------
  // LOGS
  // ---------------------------------------------------------------------
  const LOG_FILTERS = [
    { id: 'all', label: 'Все', kinds: null },
    { id: 'dhcp', label: 'DHCP', kinds: ['dhcp'] },
    { id: 'tftp', label: 'TFTP', kinds: ['tftp'] },
    { id: 'http', label: 'HTTP', kinds: ['http'] },
    { id: 'system', label: 'Система', kinds: ['system', 'config', 'files', 'scan'] },
    { id: 'error', label: 'Ошибки', kinds: ['error'] },
  ];
  const LOG_TAGS = { dhcp: 'DHCP', tftp: 'TFTP', http: 'HTTP', system: 'СИСТ', config: 'КОНФ', files: 'ФАЙЛ', scan: 'СКАН', error: 'ОШИБ' };

  function renderLogs() {
    const root = $('#tab-logs');
    const box = $('#log-box');
    if (box) logAutoScroll = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
    const flt = LOG_FILTERS.find((f) => f.id === logFilter) || LOG_FILTERS[0];
    const logs = S.logs.filter((l) => !flt.kinds || flt.kinds.includes(l.kind));
    const lines = logs.map((l) => `
      <div class="log-line ${esc(l.kind)}">
        <span class="log-time">${clock(l.t)}</span>
        <span class="log-tag ${esc(l.kind)}">${LOG_TAGS[l.kind] || l.kind.toUpperCase()}</span>
        <span class="log-text">${esc(l.text)}</span>
      </div>`).join('');
    const nc = S.netconsole || { running: false, port: 6666, lines: [], error: '' };
    const ncLines = (nc.lines || []).slice(-300).map((l) => `<div class="log-line"><span class="log-time">${clock(l.t)}</span><span class="log-tag">${esc(l.ip || '')}</span><span class="log-text">${esc(l.text)}</span></div>`).join('');
    const ncBase = S.status.http.base || `http://${S.status.server_ip || 'IP'}:${S.status.http.port}`;
    root.innerHTML = `
      <div class="section-head">
        <div>
          <h1>Журнал событий</h1>
          <p>DHCP-запросы, выдача файлов по TFTP и HTTP, запуск сервисов и ошибки. Список обновляется в реальном времени.</p>
        </div>
        <div class="actions">
          <button class="btn" data-action="logs-clear">${icon('trash')} Очистить журнал</button>
        </div>
      </div>
      <div class="settings-card" style="margin-bottom:14px">
        <h2>${icon('terminal', 'ico ico-sm')} Netconsole — консоль ядра Linux в реальном времени</h2>
        <p class="sub">${nc.running ? `UDP-приёмник работает на порту <strong>${Number(nc.port) || 6666}</strong>.` : `<strong>Приёмник не запущен:</strong> ${esc(nc.error || 'ошибка')}`} В командной строке ядра клиента добавьте:
        <code>netconsole=6666@&lt;IP-клиента&gt;/eth0,6666@${esc(S.status.server_ip || 'IP')}/${esc((S.status.interface || {}).mac || 'MAC-сервера')}</code> или загрузите модуль <code>netconsole</code> с теми же параметрами.</p>
        <div style="display:flex;justify-content:space-between;align-items:center;margin:8px 0"><strong>Лог ядра клиентов</strong><button class="btn btn-sm btn-ghost" data-action="netconsole-clear">${icon('trash', 'ico ico-sm')} Очистить консоль</button></div>
        <div class="log-box" id="netconsole-box" style="max-height:220px">${ncLines || '<div class="empty" style="border:0;padding:20px 12px"><p>Сообщений netconsole пока нет.</p></div>'}</div>
      </div>
      <div class="log-toolbar">
        <div class="filter-chips">
          ${LOG_FILTERS.map((f) => `<button class="filter-chip ${f.id === logFilter ? 'active' : ''}" data-action="log-filter" data-filter="${f.id}">${esc(f.label)}</button>`).join('')}
        </div>
        <span class="dim" style="font-size:12px">Показано строк: ${logs.length}</span>
      </div>
      <div class="log-box" id="log-box">${lines || '<div class="empty" style="border:0;padding:40px 16px"><p>Событий пока нет.</p></div>'}</div>`;
    const newBox = $('#log-box');
    if (newBox && logAutoScroll) newBox.scrollTop = newBox.scrollHeight;
  }

  // ---------------------------------------------------------------------
  // SETTINGS
  // ---------------------------------------------------------------------
  function renderSettings() {
    const root = $('#tab-settings');
    // Do not blow away user's unsaved edits.
    if (settingsDirty && $('#settings-form', root)) {
      $$('.mode-card', root).forEach((c) => c.classList.toggle('selected', c.dataset.mode === settingsDraft.mode));
      return;
    }
    const cfg = S.config;
    const st = S.status;
    if (!settingsDirty || !settingsDraft) {
      settingsDraft = {
        mode: cfg.mode, interface: cfg.interface || '', iface_ip: cfg.iface_ip || '',
        platform: cfg.platform || 'both',
        ssd_default_size: cfg.tempos_ssd_size || '16G',
        menu_timeout: cfg.menu_timeout, default_entry: cfg.default_entry,
        pool: { ...cfg.pool },
      };
    }
    const ifaces = st.interfaces || [];
    const ifaceOpts = [`<option value="">Автоматически${st.interface ? ` (${esc(st.interface.name)})` : ''}</option>`]
      .concat(ifaces.map((i) => `<option value="${esc(i.name)}" ${settingsDraft.interface === i.name ? 'selected' : ''}>${esc(i.name)}${i.ip ? ' — ' + esc(i.ip) : ' — без IPv4'}${i.is_wireless ? ' (Wi-Fi)' : ''}${i.is_default ? ' · основной' : ''}</option>`)).join('');
    const modeCards = [
      { id: 'proxy', icon: 'link', name: 'proxyDHCP', rec: true, desc: 'Работает рядом с обычным роутером: адрес по-прежнему выдаёт ваш DHCP, а PXE Studio сообщает клиенту, где взять загрузчик (порт 67 и 4011). Ничего не ломается в сети.' },
      { id: 'full', icon: 'server', name: 'Полный DHCP', desc: 'Сервер сам выдаёт IP-адреса из пула, шлюз и DNS. Подходит для изолированной сети или когда другого DHCP нет. Для обычных (не-PXE) клиентов выдаёт адрес без загрузчика.' },
      { id: 'discovery', icon: 'eye', name: 'Только обнаружение', desc: 'Ничего не отвечает клиентам, только слушает DHCP-запросы и показывает компьютеры в сети. Полезно для наблюдения и отладки.' },
    ].map((mc) => `
      <button type="button" class="mode-card ${settingsDraft.mode === mc.id ? 'selected' : ''}" data-mode="${mc.id}">
        <span class="mode-ico">${icon(mc.icon)}</span>
        <span class="mode-name">${esc(mc.name)} ${mc.rec ? '<span class="mode-rec">рекомендуется</span>' : ''}</span>
        <span class="mode-desc">${esc(mc.desc)}</span>
      </button>`).join('');
    const entries = cfg.entries || [];
    const defaultOpts = entries.map((e) => `<option value="${esc(e.id)}" ${settingsDraft.default_entry === e.id ? 'selected' : ''}>${esc(e.title)}</option>`).join('');
    const p = settingsDraft.pool;

    root.innerHTML = `
      <div class="section-head">
        <div>
          <h1>Настройки сервера</h1>
          <p>Режим DHCP, сетевой интерфейс и ответы сервера. После сохранения сервис DHCP перезапускается, а меню загрузки пересобирается.</p>
        </div>
      </div>
      <form class="settings-grid" id="settings-form" autocomplete="off">
        <div class="settings-card">
          <h2>Режим работы DHCP</h2>
          <p class="sub">Как сервер отвечает компьютерам в сети.</p>
          <div class="mode-grid" id="mode-grid">${modeCards}</div>
          <div id="mode-callout-proxy" class="callout info" style="${settingsDraft.mode === 'proxy' ? '' : 'display:none'}">${icon('info')}<div>proxyDHCP не выдаёт IP-адреса: клиент получает их у вашего обычного DHCP-сервера, а PXE-параметры (загрузчик, TFTP-сервер) — у PXE Studio. Порт 67 используется вместе с роутером, но в одной сети должен быть только один прокси-DHCP.</div></div>
          <div id="mode-callout-full" class="callout" style="${settingsDraft.mode === 'full' ? '' : 'display:none'}">${icon('alert')}<div>Полный DHCP-сервер должен быть единственным DHCP в сегменте сети. Если DHCP уже раздаёт роутер, отключите его или используйте режим proxyDHCP. Убедитесь, что интерфейс смотрит в нужную сеть.</div></div>
          <div id="mode-callout-discovery" class="callout info" style="${settingsDraft.mode === 'discovery' ? '' : 'display:none'}">${icon('info')}<div>Сервер будет только записывать запросы в журнал и показывать компьютеры. Загрузка по сети в этом режиме не работает, пока не выберете proxyDHCP или полный DHCP.</div></div>
        </div>

        <div class="settings-card">
          <h2>Сеть</h2>
          <p class="sub">Интерфейс, через который работают DHCP, TFTP и HTTP.</p>
          <div class="form-grid">
            <div class="field full">
              <label for="set-interface">Сетевой интерфейс</label>
              <select id="set-interface">${ifaceOpts}</select>
              <div class="hint">Сервер слушает выбранный интерфейс: DHCP, TFTP, а ссылки на меню и ISO (HTTP) строятся по его IP-адресу. Для раздачи PXE нужен проводной Ethernet, подключённый к клиентам.</div>
            </div>
            <div class="field full">
              <label for="set-iface-ip">IP-адрес сервера на этом интерфейсе (CIDR)</label>
              <input type="text" id="set-iface-ip" value="${esc(settingsDraft.iface_ip || '')}" placeholder="например, 192.168.100.1/24" inputmode="decimal" autocomplete="off" spellcheck="false">
              <div class="hint">По этому адресу клиенты получают меню и ISO (iPXE HTTP), TFTP и DHCP. Если на интерфейсе ещё нет такого адреса, он будет назначен при сохранении (нужны права root). Пустое поле — адрес интерфейса не менять.</div>
            </div>
            <div class="field full">
              <label>Платформа загрузки — переключатель BIOS ↔ UEFI</label>
              <div class="segmented" id="set-platform">
                <button type="button" class="seg-btn ${(settingsDraft.platform || 'both') === 'both' ? 'active' : ''}" data-platform="both">${icon('link')} BIOS + UEFI (авто)</button>
                <button type="button" class="seg-btn ${settingsDraft.platform === 'uefi' ? 'active' : ''}" data-platform="uefi">${icon('cpu')} Только UEFI</button>
                <button type="button" class="seg-btn ${settingsDraft.platform === 'bios' ? 'active' : ''}" data-platform="bios">${icon('monitor')} Только Legacy BIOS</button>
              </div>
              <div class="hint">В режиме «BIOS + UEFI» сервер сам определяет архитектуру по DHCP option 93 (00:07/00:09) и выдаёт BIOS-загрузчик или UEFI-загрузчик (<code>ipxe.efi</code> / <code>grubx64.efi</code>). Переключатель «Только UEFI» отключает Legacy BIOS-клиентов, «Только Legacy BIOS» — UEFI.</div>
            </div>
            <div class="field">
              <label for="set-timeout">Таймаут меню, секунд</label>
              <input type="number" id="set-timeout" min="0" max="600" value="${Number(settingsDraft.menu_timeout) || 0}">
              <div class="hint">0 — меню ждёт выбора бесконечно. Применяется для всех прошивок.</div>
            </div>
            <div class="field">
              <label for="set-default">Пункт по умолчанию</label>
              <select id="set-default" ${entries.length ? '' : 'disabled'}>${defaultOpts || '<option value="">нет записей</option>'}</select>
              <div class="hint">Выберется автоматически по истечении таймаута или при нажатии Enter.</div>
            </div>
          </div>
          <div class="net-readout">
            ${st.interface ? `<span class="chip">${icon('server', 'ico ico-sm')} <strong>${esc(st.interface.name)}</strong></span><span class="chip">IP <strong>${esc(st.server_ip)}</strong></span><span class="chip">маска <strong>${esc(st.interface.netmask || '—')}</strong></span><span class="chip">MAC <strong>${esc(st.interface.mac || '—')}</strong></span>${st.nat && st.nat.enabled ? `<span class="chip">NAT → <strong>${esc(st.nat.wan)}</strong></span>` : ''}` : '<span class="chip warn">Интерфейс с IPv4 не найден</span>'}
          </div>
        </div>

        <div class="settings-card">
          <h2>Пул адресов для полного DHCP</h2>
          <p class="sub">Используется только в режиме «Полный DHCP». В режиме proxyDHCP адреса выдаёт ваш роутер, а эти поля не задействованы.</p>
          <div class="form-grid cols-3">
            <div class="field"><label for="set-pool-start">Начало пула</label><input type="text" id="set-pool-start" value="${esc(p.start || '')}" placeholder="192.168.1.100" inputmode="decimal"></div>
            <div class="field"><label for="set-pool-end">Конец пула</label><input type="text" id="set-pool-end" value="${esc(p.end || '')}" placeholder="192.168.1.200" inputmode="decimal"></div>
            <div class="field"><label for="set-netmask">Маска подсети</label><input type="text" id="set-netmask" value="${esc(p.netmask || '255.255.255.0')}" placeholder="255.255.255.0"></div>
            <div class="field"><label for="set-gateway">Шлюз</label><input type="text" id="set-gateway" value="${esc(p.gateway || '')}" placeholder="192.168.1.1"></div>
            <div class="field"><label for="set-dns">DNS-сервер</label><input type="text" id="set-dns" value="${esc(p.dns || '')}" placeholder="192.168.1.1 (или 8.8.8.8)"></div>
            <div class="field"><label for="set-lease">Время аренды, секунд</label><input type="number" id="set-lease" min="60" max="604800" value="${Number(p.lease_time) || 3600}"></div>
          </div>
          <div style="margin-top:12px"><button type="button" class="link-btn" id="btn-autofill">${icon('zap', 'ico ico-sm')} Заполнить по выбранному интерфейсу</button></div>
        </div>

        ${(() => {
          const tm = S.tempos || { clients: [] };
          const on = !!(tm.entry && tm.entry.enabled);
          const clouds = (tm.clouds || []).map((c) => {
            const rem = Math.max(0, parseInt(c.remaining || 0, 10));
            const mm = Math.floor(rem / 60), ss = rem % 60;
            return `
            <div style="display:flex;align-items:center;gap:8px;padding:7px 10px;border:1px solid var(--border,#d0d0d0);border-radius:8px;margin-top:6px;flex-wrap:wrap">
              <strong style="font-family:ui-monospace,monospace">${esc(c.mac)}</strong>
              <span class="chip">сотрётся через ${mm} мин ${String(ss).padStart(2, '0')} с</span>
              <span class="chip">SSD ${fmtSize(c.used)} из ${fmtSize(c.size)}</span>
              <code style="font-size:11px">${esc(c.iqn)}</code>
              <button type="button" class="btn btn-ghost btn-sm" data-tempos-cloud-reset="${esc(c.mac)}">${icon('trash', 'ico ico-sm')} Стереть сейчас</button>
            </div>`;
          }).join('') || '<div class="hint" style="margin-top:6px">Активных облачных систем нет. Она создастся автоматически при загрузке облачного пункта TempOS или при подключении к iSCSI-цели <code>iqn.2026-12.pxe-studio:cloud:&lt;MAC&gt;</code>.</div>';
          const bases = tm.bases || [];
          const sizeList = tm.ssd_sizes || ['8G', '16G', '32G', '64G', '128G'];
          const isoFiles = (S.files || []).filter((f) => /\.iso$/i.test(f.name));
          const baseName = (slug) => { const b = bases.find((x) => x.slug === slug); return b ? b.name : slug; };
          const ssds = (tm.ssds || []).map((c) => {
            const baseOpts = `<option value="">— эталон —</option>` + bases.map((b) => `<option value="${esc(b.slug)}" ${c.base === b.slug ? 'selected' : ''}>${esc(b.name)}</option>`).join('');
            const szOpts = sizeList.map((z) => `<option value="${esc(z)}" ${c.size_label === z ? 'selected' : ''}>${esc(z)}</option>`).join('');
            const isoOpts = `<option value="">CD-ROM: выкл</option>` + isoFiles.map((f) => `<option value="${esc(f.name)}" ${c.cdrom === f.name ? 'selected' : ''}>${esc(f.name)}</option>`).join('');
            return `
            <div style="padding:9px 10px;border:1px solid var(--border,#d0d0d0);border-radius:8px;margin-top:6px">
              <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
                <strong style="font-family:ui-monospace,monospace">${esc(c.mac)}</strong>
                <span class="chip">${c.kind === 'cow' ? `CoW → ${esc(baseName(c.base))}` : 'разреженный'}</span>
                <span class="chip">${fmtSize(c.used)} / ${fmtSize(c.size)}</span>
                <code style="font-size:11px">${esc(c.iqn)}</code>
                <span class="hint">${relTime(c.mtime)}</span>
                <button type="button" class="btn btn-ghost btn-sm" data-tempos-ssd-reset="${esc(c.mac)}" style="margin-left:auto">${icon('trash', 'ico ico-sm')} Удалить</button>
              </div>
              <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px;align-items:center">
                <select data-tempos-ssd-base="${esc(c.mac)}" style="padding:6px 8px;border:1px solid var(--border,#d0d0d0);border-radius:7px;background:var(--bg,#fff);color:inherit">${baseOpts}</select>
                <button type="button" class="btn btn-ghost btn-sm" data-tempos-ssd-attach="${esc(c.mac)}">Сбросить к эталону</button>
                <button type="button" class="btn btn-ghost btn-sm" data-tempos-ssd-snapshot="${esc(c.mac)}">${icon('star', 'ico ico-sm')} Сделать снапшот</button>
                <select data-tempos-ssd-size="${esc(c.mac)}" style="padding:6px 8px;border:1px solid var(--border,#d0d0d0);border-radius:7px;background:var(--bg,#fff);color:inherit">${szOpts}</select>
                <button type="button" class="btn btn-ghost btn-sm" data-tempos-ssd-recreate="${esc(c.mac)}">Пересоздать</button>
                <select data-tempos-ssd-cdrom="${esc(c.mac)}" style="padding:6px 8px;border:1px solid var(--border,#d0d0d0);border-radius:7px;background:var(--bg,#fff);color:inherit">${isoOpts}</select>
              </div>
            </div>`;
          }).join('') || '<div class="hint" style="margin-top:6px">Пока нет ни одного сетевого SSD. Он создастся при первой загрузке TempOS или при подключении iSCSI-инициатора.</div>';
          const basesHtml = bases.map((b) => `
            <div style="display:flex;align-items:center;gap:8px;padding:6px 10px;border:1px solid var(--border,#d0d0d0);border-radius:8px;margin-top:6px;flex-wrap:wrap">
              <strong>${esc(b.name)}</strong>
              <code style="font-size:11px">${esc(b.slug)}</code>
              <span class="chip">${fmtSize(b.used)} / ${fmtSize(b.size)}</span>
              <span class="chip">клонов: ${Number(b.attached) || 0}</span>
              <button type="button" class="btn btn-ghost btn-sm" data-tempos-base-delete="${esc(b.slug)}">${icon('trash', 'ico ico-sm')} Удалить эталон</button>
            </div>`).join('') || '<div class="hint" style="margin-top:6px">Золотых образов пока нет. Нажмите «Сделать снапшот» у нужного SSD — текущее состояние станет эталоном, а диск перейдёт на компактный CoW-дельтa.</div>';
          const clients = (tm.clients || []).map((c) => `
            <div style="display:flex;align-items:center;gap:8px;padding:7px 10px;border:1px solid var(--border,#d0d0d0);border-radius:8px;margin-top:6px">
              <strong style="font-family:ui-monospace,monospace">${esc(c.mac)}</strong>
              ${c.profile ? `<span class="chip">${esc(c.profile)}</span>` : ''}
              <span class="chip">занято ${fmtSize(c.used)} из ${fmtSize(c.size)}</span>
              <span class="hint" style="margin-left:auto">${relTime(c.mtime)}</span>
              <button type="button" class="btn btn-ghost btn-sm" data-tempos-reset="${esc(c.mac)}">${icon('trash', 'ico ico-sm')} Удалить</button>
            </div>`).join('') || '<div class="hint" style="margin-top:6px">Пока нет ни одного образа. Он создастся автоматически при первой загрузке TempOS на компьютере.</div>';
          return `
        <div class="settings-card" style="grid-column:1/-1">
          <h2>${icon('monitor', 'ico ico-sm')} TempOS — попробовать систему без установки</h2>
          <p class="sub">Отдельный режим: компьютер грузит Gentoo Live по сети, а все изменения (пакеты, файлы, настройки) хранятся на сервере в образе <code>overlay.img</code> по MAC-адресу. Диск компьютера не изменяется. После загрузки открывается графическое окно-меню TempOS (окна, «Пуск», терминал).</p>
          <div class="callout info">${icon('info')}<div>Нужен NFS-экспорт <code>${esc(tm.export_dir || 'data/tempos')}</code> для сети ${esc((tm.subnets || []).join(', '))}. ${tm.export_ok ? 'Экспорт активен.' : `<strong>Экспорт не активен:</strong> ${esc(tm.export_error || 'нужны права root')}`}</div></div>
          <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-top:12px">
            <button type="button" class="btn ${on ? 'btn-ghost' : 'btn-primary'}" data-tempos-toggle="${on ? '0' : '1'}">${on ? icon('x') + ' Выключить запись TempOS в меню' : icon('plus') + ' Добавить TempOS в меню загрузки'}</button>
            <span class="chip">${on ? 'Запись в меню включена' : 'Записи в меню нет'}</span>
            ${tm.entry ? `<span class="hint">пункт: «${esc(tm.entry.title)}»</span>` : ''}
          </div>
          <div style="margin-top:12px"><strong>Сохранённые системы на сервере</strong>${clients}</div>
          <hr style="border:0;border-top:1px solid var(--border,#d0d0d0);margin:16px 0 10px">
          <h2 style="margin:0 0 6px">${icon('hard', 'ico ico-sm')} Сетевой SSD (iSCSI) — для любых ОС</h2>
          <p class="sub">Виртуальный SSD на сервере: Windows/Linux видят его как обычный диск, все данные пишутся на сервер. Один диск на MAC-адрес. TempOS подключает его автоматически, а пункт «TempOS SSD» загружает ОС с этого диска (iPXE).</p>
          <div class="callout ${tm.iscsi_ok ? 'info' : 'error'}">${icon(tm.iscsi_ok ? 'info' : 'alert')}<div>${tm.iscsi_ok ? `iSCSI-сервер активен: <code>${esc(tm.ssd_portal || '')}</code>, цель <code>iqn.2026-12.pxe-studio:&lt;MAC&gt;</code>` : `<strong>iSCSI-сервер не запущен:</strong> ${esc(tm.iscsi_error || 'ошибка')}`}</div></div>
          <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-top:12px">
            <button type="button" class="btn ${tm.ssd_entry && tm.ssd_entry.enabled ? 'btn-ghost' : 'btn-primary'}" data-tempos-ssd-toggle="${tm.ssd_entry && tm.ssd_entry.enabled ? '0' : '1'}">${tm.ssd_entry && tm.ssd_entry.enabled ? icon('x') + ' Выключить загрузку с сетевого SSD' : icon('plus') + ' Добавить загрузку с сетевого SSD (iSCSI)'}</button>
            <span class="chip">${tm.ssd_entry && tm.ssd_entry.enabled ? 'Пункт загрузки с SSD включён' : 'Пункта загрузки с SSD нет'}</span>
          </div>
          <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-top:12px">
            <label for="set-ssd-default-size" class="hint">Размер новых сетевых SSD:</label>
            <select id="set-ssd-default-size" style="padding:7px 9px;border:1px solid var(--border,#d0d0d0);border-radius:8px;background:var(--bg,#fff);color:inherit">${sizeList.map((z) => `<option value="${esc(z)}" ${(settingsDraft.ssd_default_size || '16G') === z ? 'selected' : ''}>${esc(z)}</option>`).join('')}</select>
            <span class="hint">используется при создании нового sparse-диска (8/16/32/64/128 ГБ)</span>
          </div>
          <div style="margin-top:12px"><strong>Диски компьютеров</strong>${ssds}</div>
          <div style="margin-top:12px"><strong>Золотые образы (Copy-on-Write)</strong>${basesHtml}</div>
          <div class="callout info" style="margin-top:12px">${icon('hard')}<div><strong>CHAP-аутентификация iSCSI:</strong> ${tm.chap_enabled ? `включена — логин <code>${esc(tm.chap_user || 'tempos')}</code>, пароль <code>${esc(tm.chap_secret || '')}</code>.` : 'выключена (любой в локальной сети может подключиться к диску, зная IQN/MAC).'} <button type="button" class="btn btn-sm ${tm.chap_enabled ? 'btn-ghost' : 'btn-primary'}" data-tempos-chap-toggle="${tm.chap_enabled ? '0' : '1'}" style="margin-left:8px">${tm.chap_enabled ? 'Выключить CHAP' : 'Включить CHAP (сгенерировать пароль)'}</button></div></div>
          <hr style="border:0;border-top:1px solid var(--border,#d0d0d0);margin:16px 0 10px">
          <h2 style="margin:0 0 6px">${icon('power', 'ico ico-sm')} Облачная установка ОС в iSCSI (сброс через 1 час)</h2>
          <p class="sub">Специальный облачный режим TempOS: для компьютера создаётся временный iSCSI-диск и отдельный overlay. Можно установить на него ОС или работать в TempOS; ровно через ${Math.max(1, Math.round((tm.cloud_ttl || 3600) / 60))} мин. вся система на iSCSI и облачный overlay автоматически стираются на сервере. В меню добавляются два пункта: «установка ОС на iSCSI» (TempOS Live с автоматическим подключением облачного SSD) и «загрузить ОС с iSCSI» (iPXE sanboot облачной цели).</p>
          <div class="callout info">${icon('info')}<div>Цель облачного диска: <code>iqn.2026-12.pxe-studio:cloud:&lt;MAC&gt;</code>, портал <code>${esc(tm.ssd_portal || '')}</code>. Таймер стартует при первом обращении к диску и не продлевается; по истечении часа сервер закрывает iSCSI-сессию и удаляет образ.</div></div>
          <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-top:12px">
            <button type="button" class="btn ${tm.cloud_enabled ? 'btn-ghost' : 'btn-primary'}" data-tempos-cloud-toggle="${tm.cloud_enabled ? '0' : '1'}">${tm.cloud_enabled ? icon('x') + ' Выключить облачный режим' : icon('plus') + ' Включить облачный режим (сброс через 1 час)'}</button>
            <span class="chip">${tm.cloud_enabled ? 'Облачные пункты в меню включены' : 'Облачный режим выключен'}</span>
          </div>
          <div style="margin-top:12px"><strong>Активные облачные системы</strong>${clouds}</div>
          <hr style="border:0;border-top:1px solid var(--border,#d0d0d0);margin:16px 0 10px">
          <h2 style="margin:0 0 6px">${icon('disc', 'ico ico-sm')} Другие ОС в TempOS (Linux squashfs rootfs)</h2>
          <p class="sub">Любой Linux rootfs, упакованный в squashfs (например, собранный из Alpine/Debian/Ubuntu rootfs), можно загрузить тем же ядром и initrd Gentoo Live. Изменения сохраняются на сервере в отдельном overlay-образе для каждого MAC и профиля; диск компьютера не трогается. Файл rootfs сначала загрузите во вкладке «Файлы» (корень TFTP).</p>
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-top:10px">
            <input type="text" id="tempos-prof-title" placeholder="Название ОС (например, Alpine Linux)" style="min-width:220px;flex:1 1 220px;padding:8px 10px;border:1px solid var(--border,#d0d0d0);border-radius:8px;background:var(--bg,#fff);color:inherit">
            <select id="tempos-prof-image" style="min-width:220px;flex:1 1 220px;padding:8px 10px;border:1px solid var(--border,#d0d0d0);border-radius:8px;background:var(--bg,#fff);color:inherit">${(S.files || []).filter((f) => /\.(squashfs|sqfs|img)$/i.test(f.name)).map((f) => `<option value="${esc(f.name)}">${esc(f.name)}</option>`).join('') || '<option value="">Нет squashfs-файлов в TFTP-корне</option>'}</select>
            <button type="button" class="btn btn-soft-accent" data-tempos-profile-add>${icon('plus')} Добавить профиль</button>
          </div>
          <div class="hint" style="margin-top:8px">Профиль появится в меню как отдельный пункт «TempOS Live — …». Для систем без OpenRC/systemd-интеграции сетевой SSD подключается вручную (iSCSI-портал и IQN — выше).</div>
        </div>`;
        })()}

        <div class="settings-footer">
          <button type="submit" class="btn btn-primary" id="settings-save">${spinners.settings ? '<span class="spinner"></span> Применяю…' : icon('check') + ' Сохранить и применить'}</button>
          <button type="button" class="btn btn-ghost" id="settings-reset">Сбросить изменения</button>
          <span class="dirty-note ${settingsDirty ? '' : 'hidden'}" id="dirty-note">Есть несохранённые изменения</span>
        </div>
      </form>
      <div class="fw-note">${icon('info')}<div>Веб-интерфейс и HTTP-раздача файлов работают на порту <code>${st.http.port}</code> по всем интерфейсам — не открывайте его в недоверенную сеть. TFTP слушает UDP-порт <code>${st.tftp.port}</code>, DHCP — UDP 67 (и 4011 в proxyDHCP).</div></div>`;
    wireSettings();
  }

  function wireSettings() {
    const form = $('#settings-form');
    if (!form) return;
    const markDirty = () => {
      settingsDirty = true;
      $('#dirty-note') && $('#dirty-note').classList.remove('hidden');
    };
    form.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      await saveSettings();
    });
    $('#settings-reset') && $('#settings-reset').addEventListener('click', () => {
      settingsDirty = false;
      settingsDraft = null;
      renderSettings();
    });
    $$('#mode-grid .mode-card', form).forEach((c) => c.addEventListener('click', () => {
      const mode = c.dataset.mode;
      settingsDraft.mode = mode;
      $$('#mode-grid .mode-card', form).forEach((x) => x.classList.toggle('selected', x === c));
      ['proxy', 'full', 'discovery'].forEach((m) => {
        const el = $('#mode-callout-' + m);
        if (el) el.style.display = m === mode ? '' : 'none';
      });
      markDirty();
    }));
    const bind = (sel, fn) => {
      const el = $(sel, form);
      if (!el) return;
      el.addEventListener('input', () => { fn(el.value); markDirty(); });
      el.addEventListener('change', () => { fn(el.value); markDirty(); });
    };
    const ifaceSel = $('#set-interface', form);
    if (ifaceSel) {
      ifaceSel.addEventListener('change', () => {
        const v = ifaceSel.value;
        settingsDraft.interface = v;
        const info = (S.status.interfaces || []).find((i) => i.name === v);
        const ipEl = $('#set-iface-ip', form);
        if (v) {
          // Suggest the interface's current address, or a private /24 for a bare interface.
          settingsDraft.iface_ip = (info && info.ip) ? `${info.ip}/${info.prefix}` : '192.168.100.1/24';
        } else {
          settingsDraft.iface_ip = '';
        }
        if (ipEl) ipEl.value = settingsDraft.iface_ip;
        markDirty();
      });
    }
    bind('#set-iface-ip', (v) => { settingsDraft.iface_ip = v.trim(); });
    $$('#set-platform .seg-btn', form).forEach((b) => b.addEventListener('click', () => {
      settingsDraft.platform = b.dataset.platform;
      $$('#set-platform .seg-btn', form).forEach((x) => x.classList.toggle('active', x === b));
      markDirty();
    }));
    bind('#set-timeout', (v) => { settingsDraft.menu_timeout = v; });
    bind('#set-default', (v) => { settingsDraft.default_entry = v; });
    bind('#set-pool-start', (v) => { settingsDraft.pool.start = v; });
    bind('#set-pool-end', (v) => { settingsDraft.pool.end = v; });
    bind('#set-netmask', (v) => { settingsDraft.pool.netmask = v; });
    bind('#set-gateway', (v) => { settingsDraft.pool.gateway = v; });
    bind('#set-dns', (v) => { settingsDraft.pool.dns = v; });
    bind('#set-lease', (v) => { settingsDraft.pool.lease_time = v; });
    const tmToggle = $('[data-tempos-toggle]', form);
    if (tmToggle) {
      tmToggle.addEventListener('click', async () => {
        const enabled = tmToggle.dataset.temposToggle === '1';
        try {
          await api('POST', '/api/tempos/enable', { enabled });
          toast(enabled ? 'TempOS добавлен в меню загрузки' : 'Запись TempOS выключена', 'success');
          settingsDirty = false;
          settingsDraft = null;
          renderSettings();
        } catch (e) { toast(e.message, 'error'); }
      });
    }
    $$('[data-tempos-reset]', form).forEach((btn) => btn.addEventListener('click', async () => {
      const mac = btn.dataset.temposReset;
      if (!confirm(`Удалить сохранённую систему TempOS для ${mac}? Все данные в ней будут потеряны.`)) return;
      try {
        await api('POST', '/api/tempos/reset', { mac });
        toast('Образ TempOS удалён', 'success');
        settingsDirty = false;
        settingsDraft = null;
        renderSettings();
      } catch (e) { toast(e.message, 'error'); }
    }));
    const ssdToggle = $('[data-tempos-ssd-toggle]', form);
    if (ssdToggle) {
      ssdToggle.addEventListener('click', async () => {
        const enabled = ssdToggle.dataset.temposSsdToggle === '1';
        try {
          await api('POST', '/api/tempos/ssd/enable', { enabled });
          toast(enabled ? 'Пункт загрузки с сетевого SSD добавлен' : 'Пункт загрузки с сетевого SSD выключен', 'success');
          settingsDirty = false;
          settingsDraft = null;
          renderSettings();
        } catch (e) { toast(e.message, 'error'); }
      });
    }
    $$('[data-tempos-ssd-reset]', form).forEach((btn) => btn.addEventListener('click', async () => {
      const mac = btn.dataset.temposSsdReset;
      if (!confirm(`Удалить сетевой SSD для ${mac}? Все данные на нём будут потеряны.`)) return;
      try {
        await api('POST', '/api/tempos/ssd/reset', { mac });
        toast('Сетевой SSD удалён', 'success');
        settingsDirty = false;
        settingsDraft = null;
        renderSettings();
      } catch (e) { toast(e.message, 'error'); }
    }));
    const cloudToggle = $('[data-tempos-cloud-toggle]', form);
    if (cloudToggle) {
      cloudToggle.addEventListener('click', async () => {
        const enabled = cloudToggle.dataset.temposCloudToggle === '1';
        try {
          await api('POST', '/api/tempos/cloud/enable', { enabled });
          toast(enabled ? 'Облачный режим TempOS включён (сброс через 1 час)' : 'Облачный режим TempOS выключен', 'success');
          settingsDirty = false;
          settingsDraft = null;
          renderSettings();
        } catch (e) { toast(e.message, 'error'); }
      });
    }
    $$('[data-tempos-cloud-reset]', form).forEach((btn) => btn.addEventListener('click', async () => {
      const mac = btn.dataset.temposCloudReset;
      if (!confirm(`Стереть облачную систему на iSCSI для ${mac} прямо сейчас?`)) return;
      try {
        await api('POST', '/api/tempos/cloud/reset', { mac });
        toast('Облачная система стёрта', 'success');
        settingsDirty = false;
        settingsDraft = null;
        renderSettings();
      } catch (e) { toast(e.message, 'error'); }
    }));
    const ssdAction = async (url, body, okMsg) => {
      try {
        await api('POST', url, body);
        toast(okMsg, 'success');
        settingsDirty = false;
        settingsDraft = null;
        renderSettings();
      } catch (e) { toast(e.message, 'error'); }
    };
    $$('[data-tempos-ssd-attach]', form).forEach((btn) => btn.addEventListener('click', async () => {
      const mac = btn.dataset.temposSsdAttach;
      const sel = $(`[data-tempos-ssd-base="${mac}"]`, form);
      const base = sel ? sel.value : '';
      if (!base) { toast('Выберите золотой образ (эталон)', 'error'); return; }
      if (!confirm(`Сбросить диск ${mac} к эталону «${base}»? Все изменения после снимка будут потеряны.`)) return;
      await ssdAction('/api/tempos/ssd/attach', { mac, base }, 'Диск сброшен к эталону');
    }));
    $$('[data-tempos-ssd-snapshot]', form).forEach((btn) => btn.addEventListener('click', async () => {
      const mac = btn.dataset.temposSsdSnapshot;
      const name = window.prompt('Название золотого образа:', 'base-' + mac.slice(-6));
      if (!name) return;
      await ssdAction('/api/tempos/ssd/snapshot', { mac, name }, 'Золотой образ создан');
    }));
    $$('[data-tempos-ssd-recreate]', form).forEach((btn) => btn.addEventListener('click', async () => {
      const mac = btn.dataset.temposSsdRecreate;
      const sel = $(`[data-tempos-ssd-size="${mac}"]`, form);
      const size = sel ? sel.value : '16G';
      if (!confirm(`Пересоздать SSD ${mac} размером ${size}? Все данные на диске будут стёрты.`)) return;
      await ssdAction('/api/tempos/ssd/create', { mac, size }, `SSD пересоздан (${size})`);
    }));
    $$('[data-tempos-ssd-cdrom]', form).forEach((sel) => sel.addEventListener('change', async () => {
      await ssdAction('/api/tempos/ssd/cdrom', { mac: sel.dataset.temposSsdCdrom, iso: sel.value }, sel.value ? 'Виртуальный CD-ROM подключён (LUN 1)' : 'Виртуальный CD-ROM отключён');
    }));
    $$('[data-tempos-base-delete]', form).forEach((btn) => btn.addEventListener('click', async () => {
      if (!confirm(`Удалить золотой образ ${btn.dataset.temposBaseDelete}?`)) return;
      await ssdAction('/api/tempos/bases/delete', { slug: btn.dataset.temposBaseDelete }, 'Золотой образ удалён');
    }));
    const chapToggle = $('[data-tempos-chap-toggle]', form);
    if (chapToggle) {
      chapToggle.addEventListener('click', async () => {
        const enabled = chapToggle.dataset.temposChapToggle === '1';
        if (enabled && !confirm('Включить CHAP? Пароль будет показан в настройках; его нужно будет прописать в iSCSI-инициаторе (TempOS и iPXE получают его автоматически).')) return;
        await ssdAction('/api/tempos/chap', { enabled }, enabled ? 'CHAP включён' : 'CHAP выключен');
      });
    }
    bind('#set-ssd-default-size', (v) => { settingsDraft.ssd_default_size = v; });
    const profBtn = $('[data-tempos-profile-add]', form);
    if (profBtn) {
      profBtn.addEventListener('click', async () => {
        const title = ($('#tempos-prof-title', form) || {}).value || '';
        const image = ($('#tempos-prof-image', form) || {}).value || '';
        if (!image) { toast('Сначала загрузите squashfs rootfs во вкладке «Файлы»', 'error'); return; }
        try {
          await api('POST', '/api/tempos/profiles', { title, image });
          toast('Профиль TempOS добавлен в меню загрузки', 'success');
          settingsDirty = false;
          settingsDraft = null;
          renderSettings();
        } catch (e) { toast(e.message, 'error'); }
      });
    }
    $('#btn-autofill') && $('#btn-autofill').addEventListener('click', () => {
      const name = settingsDraft.interface;
      const iface = (S.status.interfaces || []).find((i) => i.name === name);
      if (!iface) { toast('Сначала выберите сетевой интерфейс в списке', 'error'); return; }
      const set = (sel, v) => { const el = $(sel, form); if (el) el.value = v; };
      // If the user already typed a valid CIDR, derive the pool from it;
      // otherwise use the interface's current address (or a private /24).
      let useIp = '', usePrefix = 24;
      const typed = String(settingsDraft.iface_ip || '').trim();
      const m = /^(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})(?:\/(\d{1,2}))?$/.exec(typed);
      if (m && !Number.isNaN(ipToInt(m[1])) && m[1].split('.').every((x) => Number(x) <= 255)) {
        useIp = m[1];
        usePrefix = m[2] ? Number(m[2]) : 24;
        if (usePrefix < 8 || usePrefix > 30) { useIp = ''; usePrefix = 24; }
      }
      if (!useIp) {
        useIp = iface.ip || '192.168.100.1';
        usePrefix = iface.ip ? iface.prefix : 24;
      }
      settingsDraft.iface_ip = `${useIp}/${usePrefix}`;
      set('#set-iface-ip', settingsDraft.iface_ip);
      const ipInt = ipToInt(useIp);
      const maskInt = (0xffffffff << (32 - usePrefix)) >>> 0;
      const netInt = (ipInt & maskInt) >>> 0;
      const bcastInt = (netInt | (~maskInt >>> 0)) >>> 0;
      const toIp = (n) => [(n >>> 24) & 255, (n >>> 16) & 255, (n >>> 8) & 255, n & 255].join('.');
      const lo = netInt + 1, hi = bcastInt - 1;
      const startInt = Math.min(Math.max(netInt + 100, lo + 1), hi);
      const endInt = Math.min(Math.max(netInt + 200, startInt), hi);
      const prevGw = settingsDraft.pool.gateway;
      const prevDns = settingsDraft.pool.dns;
      settingsDraft.pool.start = toIp(startInt);
      settingsDraft.pool.end = toIp(endInt);
      settingsDraft.pool.netmask = toIp(maskInt);
      const gwInt = netInt + 1;
      settingsDraft.pool.gateway = ((gwInt < startInt || gwInt > endInt) && gwInt > netInt && gwInt < bcastInt) ? toIp(gwInt) : '';
      // Keep a custom DNS; replace an empty one or one that was auto-filled from the old gateway.
      if (!prevDns || prevDns === prevGw || !/^(\d+\.){3}\d+$/.test(String(prevDns))) {
        settingsDraft.pool.dns = settingsDraft.pool.gateway || '1.1.1.1';
      }
      set('#set-pool-start', settingsDraft.pool.start);
      set('#set-pool-end', settingsDraft.pool.end);
      set('#set-netmask', settingsDraft.pool.netmask);
      set('#set-gateway', settingsDraft.pool.gateway);
      set('#set-dns', settingsDraft.pool.dns);
      markDirty();
      toast('Поля IP и пула заполнены по интерфейсу — проверьте и сохраните', 'info');
    });
  }

  function ipToInt(ip) {
    const p = String(ip || '').split('.').map(Number);
    if (p.length !== 4 || p.some((n) => !Number.isInteger(n) || n < 0 || n > 255)) return NaN;
    return ((p[0] << 24) | (p[1] << 16) | (p[2] << 8) | p[3]) >>> 0;
  }

  async function saveSettings() {
    if (!settingsDraft || spinners.settings) return;
    const d = settingsDraft;
    const payload = {
      mode: d.mode,
      interface: d.interface || '',
      iface_ip: String(d.iface_ip || '').trim(),
      platform: d.platform || 'both',
      tempos_ssd_size: d.ssd_default_size || '16G',
      menu_timeout: Number(d.menu_timeout),
      default_entry: d.default_entry || '',
      pool: {
        start: String(d.pool.start || '').trim(),
        end: String(d.pool.end || '').trim(),
        netmask: String(d.pool.netmask || '').trim(),
        gateway: String(d.pool.gateway || '').trim(),
        dns: String(d.pool.dns || '').trim(),
        lease_time: Number(d.pool.lease_time),
      },
    };
    spinners.settings = true;
    renderSettings();
    try {
      await api('POST', '/api/settings', payload);
      settingsDirty = false;
      settingsDraft = null;
      toast('Настройки применены', 'success');
    } catch (e) {
      toast(e.message, 'error');
    } finally {
      delete spinners.settings;
      renderSettings();
    }
  }

  // ---------------------------------------------------------------------
  // MODALS: preview / confirm
  // ---------------------------------------------------------------------
  function openPreview(fw) {
    previewFw = fw || S.firmware.active || 'ipxe';
    modalKind = 'preview';
    renderPreviewModal();
  }

  async function renderPreviewModal() {
    const root = $('#modal-root');
    root.classList.remove('hidden');
    const tabs = (S.firmware.order || ['ipxe', 'pxelinux', 'grub2']).map((id) => {
      const item = S.firmware.items.find((f) => f.id === id) || {};
      return `<button type="button" class="seg-btn ${id === previewFw ? 'active' : ''}" data-preview-fw="${id}">${esc(item.name || id)}</button>`;
    }).join('');
    root.innerHTML = `
      <div class="modal-backdrop" data-close="1"></div>
      <div class="modal modal-lg" role="dialog" aria-modal="true">
        <div class="modal-head">
          <div>
            <div class="modal-title">Сгенерированные конфиги меню</div>
            <div class="modal-sub">Именно эти файлы сервер отдаёт загрузчикам. Обновляются автоматически при любом изменении записей и настроек.</div>
          </div>
          <button class="modal-close" type="button" data-close="1" title="Закрыть">${icon('x')}</button>
        </div>
        <div class="modal-body">
          <div class="segmented">${tabs}</div>
          <div class="preview-file" id="preview-file">загрузка…</div>
          <pre class="preview-pre" id="preview-pre"></pre>
        </div>
        <div class="modal-foot">
          <button class="btn" type="button" id="preview-copy">${icon('file')} Копировать</button>
          <button class="btn btn-primary" type="button" data-close="1">Закрыть</button>
        </div>
      </div>`;
    $$('[data-close]', root).forEach((b) => b.addEventListener('click', closeModal));
    $$('[data-preview-fw]', root).forEach((b) => b.addEventListener('click', () => { previewFw = b.dataset.previewFw; renderPreviewModal(); }));
    const copyBtn = $('#preview-copy', root);
    copyBtn.addEventListener('click', async () => {
      const text = $('#preview-pre', root).textContent || '';
      try { await navigator.clipboard.writeText(text); toast('Скопировано в буфер обмена', 'success'); }
      catch (e) { toast('Не удалось скопировать', 'error'); }
    });
    try {
      const resp = await fetch(`/api/preview?fw=${encodeURIComponent(previewFw)}`);
      const data = await resp.json();
      if (modalKind !== 'preview') return;
      if (!resp.ok) throw new Error(data.error || 'Ошибка');
      $('#preview-file', root).textContent = `/tftp/${data.filename}`;
      $('#preview-pre', root).textContent = data.text;
    } catch (e) {
      if (modalKind !== 'preview') return;
      $('#preview-file', root).textContent = '';
      $('#preview-pre', root).textContent = 'Не удалось получить конфиг: ' + e.message;
    }
  }

  let confirmResolve = null;
  function confirmDialog(title, text, confirmLabel = 'Подтвердить') {
    return new Promise((resolve) => {
      if (confirmResolve) { confirmResolve(false); confirmResolve = null; }
      confirmResolve = resolve;
      modalKind = 'confirm';
      const root = $('#modal-root');
      root.classList.remove('hidden');
      root.innerHTML = `
        <div class="modal-backdrop" data-cancel="1"></div>
        <div class="modal modal-sm" role="alertdialog" aria-modal="true">
          <div class="modal-head">
            <div><div class="modal-title">${esc(title)}</div></div>
            <button class="modal-close" type="button" data-cancel="1">${icon('x')}</button>
          </div>
          <div class="modal-body"><div class="confirm-text">${esc(text)}</div></div>
          <div class="modal-foot">
            <button class="btn btn-ghost" type="button" data-cancel="1">Отмена</button>
            <button class="btn btn-danger" type="button" id="confirm-ok">${esc(confirmLabel)}</button>
          </div>
        </div>`;
      const finish = (val) => {
        const r = confirmResolve;
        confirmResolve = null;
        modalKind = null;
        root.classList.add('hidden');
        root.innerHTML = '';
        if (r) r(val);
      };
      $$('[data-cancel]', root).forEach((b) => b.addEventListener('click', () => finish(false)));
      $('#confirm-ok', root).addEventListener('click', () => finish(true));
    });
  }

  // ---------------------------------------------------------------------
  // global drag & drop
  // ---------------------------------------------------------------------
  function hasFiles(ev) {
    return ev.dataTransfer && Array.from(ev.dataTransfer.types || []).includes('Files');
  }
  function initGlobalDnD() {
    const overlay = $('#drop-overlay');
    let depth = 0;
    let overlayAllowed = false;
    const hide = () => { depth = 0; overlayAllowed = false; overlay.classList.add('hidden'); };
    window.__hideDropOverlay = hide;
    window.addEventListener('dragenter', (ev) => {
      if (!hasFiles(ev)) return;
      if (ev.target.closest && ev.target.closest('.file-field, .fw-card, .entry-card')) return;
      if (modalKind) return;
      depth++;
      overlayAllowed = true;
      overlay.classList.remove('hidden');
    });
    window.addEventListener('dragleave', (ev) => {
      if (!hasFiles(ev)) return;
      if (depth > 0) depth--;
      if (depth === 0) hide();
    });
    window.addEventListener('dragover', (ev) => {
      if (!hasFiles(ev)) return;
      if (ev.target.closest && ev.target.closest('.file-field, .fw-card, .entry-card')) return;
      if (modalKind) return;
      ev.preventDefault();
      ev.dataTransfer.dropEffect = 'copy';
    });
    window.addEventListener('drop', (ev) => {
      const local = ev.target.closest && ev.target.closest('.file-field, .fw-card, .entry-card');
      if (local) { hide(); return; }
      if (modalKind) { hide(); return; }
      if (!hasFiles(ev)) return;
      ev.preventDefault();
      hide();
      const files = Array.from(ev.dataTransfer.files || []);
      if (!files.length) return;
      files.forEach((f) => enqueueUpload(f));
    });
    // also keep overlay hidden if drag ends outside the window
    document.addEventListener('dragend', hide);
    window.addEventListener('blur', hide);
  }

  // ---------------------------------------------------------------------
  // event wiring
  // ---------------------------------------------------------------------
  function initEvents() {
    $$('[data-icon]').forEach((el) => { el.innerHTML = icon(el.dataset.icon, el.classList.contains('drop-overlay-ico') ? 'ico-lg' : 'ico'); });

    $('#nav').addEventListener('click', (ev) => {
      const btn = ev.target.closest('.nav-item');
      if (!btn) return;
      setTab(btn.dataset.tab);
    });

    // hosts tab
    $('#tab-hosts').addEventListener('click', (ev) => {
      const act = ev.target.closest('[data-action]');
      if (act && act.dataset.action === 'scan') { doScan(); return; }
      if (act && act.dataset.action === 'wol') {
        ev.stopPropagation();
        const mac = act.dataset.mac;
        api('POST', '/api/wol', { mac }).then(() => toast(`Magic packet отправлен на ${mac}`, 'success')).catch((e) => toast(e.message, 'error'));
        return;
      }
      const row = ev.target.closest('tr.host-row');
      if (!row) return;
      const key = row.dataset.key;
      if (expanded.has(key)) expanded.delete(key); else expanded.add(key);
      renderHosts();
    });

    $('#tab-hosts').addEventListener('change', async (ev) => {
      const sel = ev.target.closest('select[data-host-profile]');
      if (!sel) return;
      try {
        await api('POST', '/api/hosts/profile', { mac: sel.dataset.hostProfile, entry_id: sel.value });
        toast(sel.value ? 'Профиль хоста сохранён' : 'Профиль хоста сброшен', 'success');
      } catch (e) { toast(e.message, 'error'); }
    });

    // entries tab
    const entriesRoot = $('#tab-entries');
    entriesRoot.addEventListener('click', (ev) => {
      const act = ev.target.closest('[data-action]');
      if (!act) return;
      const a = act.dataset.action;
      if (a === 'entry-new') { openEntryModal(null); return; }
      if (a === 'preview-open') { openPreview(); return; }
      if (a === 'quick-save') { quickSave(); return; }
      if (['entry-default', 'entry-up', 'entry-down', 'entry-edit', 'entry-delete'].includes(a)) {
        entryAction(a, act.dataset.id, act);
      }
    });
    entriesRoot.addEventListener('change', (ev) => {
      const t = ev.target.closest('[data-action="entry-toggle"]');
      if (t) entryAction('entry-toggle', t.dataset.id, t);
    });
    wireEntriesDnD();

    // firmware tab
    const fwRoot = $('#tab-firmware');
    fwRoot.addEventListener('click', (ev) => {
      const act = ev.target.closest('[data-action]');
      if (!act) return;
      const a = act.dataset.action;
      if (a === 'fw-select') fwSelect(act.dataset.id);
      else if (a === 'fw-install') fwInstall(act.dataset.id);
      else if (a === 'fw-browse') { pendingFwId = act.dataset.id; const inp = $('#fw-file-input'); inp.value = ''; inp.click(); }
      else if (a === 'preview-open') openPreview();
    });
    // drag&drop of bootloader files onto cards
    fwRoot.addEventListener('dragover', (ev) => {
      const card = ev.target.closest('.fw-card');
      if (!card || !hasFiles(ev)) return;
      const id = card.dataset.fw;
      if (!(id === 'ipxe' || id === 'pxelinux')) return;
      ev.preventDefault();
      ev.stopPropagation();
      ev.dataTransfer.dropEffect = 'copy';
      fwDragId = id;
      $$('.fw-card', fwRoot).forEach((c) => c.classList.toggle('drag-over', c === card));
    });
    fwRoot.addEventListener('dragleave', (ev) => {
      const card = ev.target.closest('.fw-card');
      if (card && !card.contains(ev.relatedTarget)) card.classList.remove('drag-over');
    });
    fwRoot.addEventListener('drop', (ev) => {
      const card = ev.target.closest('.fw-card');
      if (!card) return;
      const id = card.dataset.fw;
      if (!(id === 'ipxe' || id === 'pxelinux')) return;
      ev.preventDefault();
      ev.stopPropagation();
      ev.stopImmediatePropagation();
      if (window.__hideDropOverlay) window.__hideDropOverlay();
      $$('.fw-card', fwRoot).forEach((c) => c.classList.remove('drag-over'));
      const file = ev.dataTransfer.files && ev.dataTransfer.files[0];
      if (file) fwUploadBootloader(id, file);
    });

    // files tab
    const filesRoot = $('#tab-files');
    filesRoot.addEventListener('click', (ev) => {
      const act = ev.target.closest('[data-action]');
      if (!act) return;
      if (act.dataset.action === 'files-browse') { const inp = $('#global-file-input'); inp.value = ''; inp.click(); }
      else if (act.dataset.action === 'file-delete') deleteFile(act.dataset.name);
    });
    filesRoot.addEventListener('dragover', (ev) => {
      if (!hasFiles(ev)) return;
      ev.preventDefault();
      const dz = $('#dropzone');
      if (dz) dz.classList.add('drag-over');
      ev.stopPropagation();
    });
    filesRoot.addEventListener('dragleave', (ev) => {
      const dz = $('#dropzone');
      if (dz && !filesRoot.contains(ev.relatedTarget)) dz.classList.remove('drag-over');
    });
    filesRoot.addEventListener('drop', (ev) => {
      if (!hasFiles(ev)) return;
      const dz = $('#dropzone');
      if (dz) dz.classList.remove('drag-over');
      // let the window handler enqueue; do not stop propagation, but prevent default here
    });
    filesRoot.addEventListener('dragend', () => { const dz = $('#dropzone'); if (dz) dz.classList.remove('drag-over'); });

    // logs tab
    $('#tab-logs').addEventListener('click', async (ev) => {
      const act = ev.target.closest('[data-action]');
      if (!act) return;
      if (act.dataset.action === 'log-filter') { logFilter = act.dataset.filter; renderLogs(); }
      else if (act.dataset.action === 'logs-clear') {
        const ok = await confirmDialog('Очистить журнал?', 'Все записи журнала будут удалены. Компьютеры и загрузочные записи останутся.', 'Очистить');
        if (!ok) return;
        try { await api('POST', '/api/logs/clear', {}); toast('Журнал очищен', 'success'); }
        catch (e) { toast(e.message, 'error'); }
      }
      else if (act.dataset.action === 'netconsole-clear') {
        try { await api('POST', '/api/netconsole/clear', {}); toast('Консоль очищена', 'success'); renderLogs(); }
        catch (e) { toast(e.message, 'error'); }
      }
    });

    // hidden file inputs
    $('#global-file-input').addEventListener('change', (ev) => {
      const files = Array.from(ev.target.files || []);
      ev.target.value = '';
      files.forEach((f) => enqueueUpload(f));
    });
    $('#fw-file-input').addEventListener('change', (ev) => {
      const file = ev.target.files && ev.target.files[0];
      const id = pendingFwId;
      ev.target.value = '';
      pendingFwId = null;
      if (file && id) fwUploadBootloader(id, file);
    });
    $('#modal-root').addEventListener('change', (ev) => {
      if (ev.target && ev.target.id === 'modal-file-input') {
        const file = ev.target.files && ev.target.files[0];
        const field = pendingEntryField;
        pendingEntryField = null;
        if (!file || !field || !entryModal) return;
        const ff = $(`.file-field[data-field="${field}"]`, $('#modal-root'));
        if (ff) uploadForField(ff, field, file);
      }
    });
    document.addEventListener('keydown', (ev) => {
      if (ev.key === 'Escape' && modalKind) {
        if (modalKind === 'confirm' && confirmResolve) { const r = confirmResolve; confirmResolve = null; modalKind = null; $('#modal-root').classList.add('hidden'); $('#modal-root').innerHTML = ''; r(false); }
        else closeModal();
      }
    });
  }

  // ---------------------------------------------------------------------
  // SSE + polling fallback
  // ---------------------------------------------------------------------
  let es = null;
  let pollTimer = null;
  let pollEvery = 2500;
  function startPolling() {
    if (pollTimer) return;
    pollTimer = setInterval(async () => {
      try {
        const r = await fetch('/api/state');
        if (r.ok) { const st = await r.json(); if (!S || st.rev !== S.rev) applyState(st); }
      } catch (e) { /* server down; keep trying */ }
    }, pollEvery);
  }
  function stopPolling() { if (pollTimer) { clearInterval(pollTimer); pollTimer = null; } }

  function startSSE() {
    if (!window.EventSource) { startPolling(); return; }
    try { es = new EventSource('/api/events'); } catch (e) { startPolling(); return; }
    es.addEventListener('state', (ev) => {
      try { applyState(JSON.parse(ev.data)); } catch (e) { /* ignore */ }
    });
    es.onopen = () => { stopPolling(); };
    es.onerror = () => { startPolling(); };
  }

  // ---------------------------------------------------------------------
  // boot
  // ---------------------------------------------------------------------
  async function boot() {
    initEvents();
    initGlobalDnD();
    try {
      const r = await fetch('/api/state');
      const st = await r.json();
      S = st;
      renderChrome();
      setTab('hosts');
    } catch (e) {
      $('#tab-hosts').innerHTML = `<div class="empty"><div class="empty-ico">${icon('alert', 'ico-lg')}</div><h3>Нет связи с сервером</h3><p>${esc(e.message || e)}</p></div>`;
    }
    startSSE();
    setInterval(() => {
      if (S && tab === 'hosts' && !expanded.size) renderHosts();
      else if (S && tab === 'hosts') renderHosts();
    }, 5000);
  }

  // expose a few internals for debugging / automated tests
  window.__pxe = { get state() { return S; }, setTab, toast, api, enqueueUpload, openEntryModal, openPreview };

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
