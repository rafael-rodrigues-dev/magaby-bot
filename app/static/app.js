const STORAGE_KEY = 'magaby_admin_key';

const state = {
  apiKey: localStorage.getItem(STORAGE_KEY) || '',
  view: 'overview',
  overview: null,
  contacts: [],
  appointments: [],
  calendarEvents: [],
  crmMode: 'table',
  selectedPhone: null,
  rescheduleEvent: null,
  editingContact: null,
  editingServiceId: null,
  simHistory: [],
};

const VIEW_META = {
  overview: ['Visão Geral', 'Acompanhe o movimento do studio em tempo real'],
  agenda: ['Agenda', 'Agendamentos locais e sincronização com o Google Agenda'],
  crm: ['Clientes & Funil', 'Gestão comercial integrada ao Google Sheets'],
  inbox: ['Conversas', 'Histórico do WhatsApp e controle de atendimento humano'],
  simulator: ['Simulador IA', 'Teste respostas da assistente Gemini antes de publicar'],
  services: ['Serviços & Ajustes', 'Catálogo do studio, regras de agenda e lembretes'],
};

const $ = (id) => document.getElementById(id);

function escapeHtml(value) {
  return String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

function formatMoney(value) {
  const num = Number(value || 0);
  return num.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
}

function formatDateTime(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString('pt-BR', {
    day: '2-digit',
    month: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function formatDateInput(dateObj) {
  const y = dateObj.getFullYear();
  const m = String(dateObj.getMonth() + 1).padStart(2, '0');
  const d = String(dateObj.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

function toast(message, isError = false) {
  const root = $('toast-root');
  const el = document.createElement('div');
  el.className = `toast${isError ? ' error' : ''}`;
  el.textContent = message;
  root.appendChild(el);
  setTimeout(() => el.remove(), 3400);
}

async function api(path, options = {}) {
  const headers = {
    'x-api-key': state.apiKey,
    ...(options.body ? { 'Content-Type': 'application/json' } : {}),
    ...(options.headers || {}),
  };
  const res = await fetch(path, { ...options, headers });
  if (res.status === 401) {
    logout('Chave de administrador inválida ou expirada.');
    throw new Error('Não autorizado');
  }
  const text = await res.text();
  let data = {};
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = { detail: text };
  }
  if (!res.ok) {
    throw new Error(data.detail || `Erro HTTP ${res.status}`);
  }
  return data;
}

function logout(errorMessage = '') {
  state.apiKey = '';
  localStorage.removeItem(STORAGE_KEY);
  $('app-shell').classList.add('hidden');
  $('auth-screen').classList.remove('hidden');
  if (errorMessage) {
    $('auth-error').textContent = errorMessage;
    $('auth-error').classList.remove('hidden');
  } else {
    $('auth-error').classList.add('hidden');
  }
}

function switchView(viewName) {
  state.view = viewName;
  document.querySelectorAll('.nav-item').forEach((btn) => {
    btn.classList.toggle('active', btn.dataset.view === viewName);
  });
  document.querySelectorAll('.view').forEach((sec) => {
    sec.classList.toggle('active', sec.id === `view-${viewName}`);
  });
  const [title, subtitle] = VIEW_META[viewName] || ['Painel', ''];
  $('view-title').textContent = title;
  $('view-subtitle').textContent = subtitle;
  closeMobileSidebar();

  if (viewName === 'agenda') loadAgendaView();
  if (viewName === 'crm') renderCrm();
  if (viewName === 'inbox') renderInboxList();
  if (viewName === 'services') renderServicesView();
}

function openMobileSidebar() {
  $('sidebar').classList.add('open');
  $('sidebar-backdrop').classList.remove('hidden');
}

function closeMobileSidebar() {
  $('sidebar').classList.remove('open');
  $('sidebar-backdrop').classList.add('hidden');
}

function openModal(id) {
  $(id).classList.remove('hidden');
}

function closeModal(id) {
  $(id).classList.add('hidden');
}

async function bootstrapDashboard() {
  const [overview, contacts, appointments] = await Promise.all([
    api('/admin/overview'),
    api('/admin/contacts/summary'),
    api('/admin/appointments'),
  ]);
  state.overview = overview;
  state.contacts = contacts;
  state.appointments = appointments;

  populateCatalogControls();
  renderOverview();
  renderCrm();
  renderInboxList();
  renderServicesView();

  const handoffCount = overview.stats.handoff_count || 0;
  const badge = $('nav-handoff-badge');
  badge.textContent = handoffCount;
  badge.classList.toggle('hidden', handoffCount === 0);

  if (overview.integrations.google_sheets_url) {
    const link = $('open-sheets-link');
    link.href = overview.integrations.google_sheets_url;
    link.classList.remove('hidden');
  }
}

function populateCatalogControls() {
  const stages = state.overview?.catalog?.funnel_stages || [];
  const crmFilter = $('crm-stage-filter');
  const currentFilter = crmFilter.value;
  crmFilter.innerHTML = `<option value="">Todas as etapas</option>${stages
    .map((s) => `<option value="${escapeHtml(s)}">${escapeHtml(s)}</option>`)
    .join('')}`;
  crmFilter.value = currentFilter;

  $('contact-stage').innerHTML = stages
    .map((s) => `<option value="${escapeHtml(s)}">${escapeHtml(s)}</option>`)
    .join('');

  const services = state.overview?.catalog?.services || [];
  $('book-services-picker').innerHTML = services
    .map(
      (s) => `
      <label class="service-check">
        <input type="checkbox" name="book-service" value="${escapeHtml(s.id)}" data-minutes="${s.duration_minutes}" data-price="${s.price_brl}" />
        <div>
          <strong>${escapeHtml(s.name)}</strong>
          <div class="muted-sm">${escapeHtml(s.duration_label)} · ${escapeHtml(s.price_label)}</div>
        </div>
      </label>`
    )
    .join('');
}

function renderOverview() {
  if (!state.overview) return;
  const { stats, upcoming_appointments: upcoming, integrations, catalog } = state.overview;

  $('kpi-today').textContent = stats.today_appointments;
  $('kpi-confirmed').textContent = stats.confirmed_appointments;
  $('kpi-revenue').textContent = formatMoney(stats.projected_revenue);
  $('kpi-handoff').textContent = stats.handoff_count;
  $('overview-updated').textContent = `Atualizado em ${formatDateTime(state.overview.now_iso)}`;

  const upcomingEl = $('overview-upcoming');
  if (!upcoming.length) {
    upcomingEl.innerHTML = '<div class="empty-state">Nenhum agendamento confirmado por enquanto.</div>';
  } else {
    upcomingEl.innerHTML = upcoming
      .map(
        (appt) => `
        <div class="item-row">
          <div>
            <div class="item-title">${escapeHtml(appt.customer_name || appt.phone)}</div>
            <div class="item-meta">${escapeHtml((appt.services || []).join(' + '))} · ${formatMoney(appt.total_price)}</div>
            <div class="item-meta">🗓 ${formatDateTime(appt.start_iso)}</div>
          </div>
          <span class="pill pill-ok">Confirmado</span>
        </div>`
      )
      .join('');
  }

  const maxCount = Math.max(1, ...Object.values(stats.funnel_counts || { a: 1 }));
  $('overview-funnel').innerHTML = (catalog.funnel_stages || [])
    .map((stage) => {
      const count = stats.funnel_counts?.[stage] || 0;
      const pct = Math.round((count / maxCount) * 100);
      return `
        <div class="funnel-row">
          <span>${escapeHtml(stage)}</span>
          <div class="funnel-track"><div class="funnel-fill" style="width:${pct}%"></div></div>
          <strong>${count}</strong>
        </div>`;
    })
    .join('');

  const tiles = [
    {
      name: 'WhatsApp',
      status: integrations.whatsapp_configured ? 'Conectado' : 'Pendente',
      cls: integrations.whatsapp_configured ? 'pill-ok' : 'pill-warn',
      sub: `Provedor: ${integrations.whatsapp_provider}`,
    },
    {
      name: 'Google Gemini',
      status: integrations.gemini_configured ? 'Ativo' : 'Sem chave',
      cls: integrations.gemini_configured ? 'pill-ok' : 'pill-err',
      sub: integrations.gemini_model,
    },
    {
      name: 'Google Agenda',
      status: integrations.google_calendar_mode === 'live' ? 'Ao vivo' : 'Modo mock',
      cls: integrations.google_calendar_mode === 'live' ? 'pill-ok' : 'pill-warn',
      sub: integrations.google_calendar_id,
    },
    {
      name: 'Google Sheets',
      status: integrations.google_sheets_mode === 'live' ? 'Ao vivo' : 'Modo mock',
      cls: integrations.google_sheets_mode === 'live' ? 'pill-ok' : 'pill-warn',
      sub: `Aba: ${integrations.google_sheets_tab}`,
    },
  ];

  $('overview-integrations').innerHTML = tiles
    .map(
      (t) => `
      <div class="integration-tile">
        <div class="integration-name">${escapeHtml(t.name)}</div>
        <div><span class="pill ${t.cls}">${escapeHtml(t.status)}</span></div>
        <div class="muted-sm">${escapeHtml(t.sub)}</div>
      </div>`
    )
    .join('');
}

async function loadAgendaView() {
  const statusFilter = $('agenda-status-filter').value;
  const start = $('agenda-start').value;
  const end = $('agenda-end').value;

  const [appts, calData] = await Promise.all([
    api(`/admin/appointments${statusFilter ? `?status=${encodeURIComponent(statusFilter)}` : ''}`),
    api(`/admin/calendar/events?start=${encodeURIComponent(start)}&end=${encodeURIComponent(end)}`),
  ]);

  state.appointments = appts;
  state.calendarEvents = calData.events || [];

  const modePill = $('calendar-mode-pill');
  if (calData.mode === 'live') {
    modePill.className = 'pill pill-ok';
    modePill.textContent = 'Google Agenda (ao vivo)';
  } else if (calData.mode === 'error') {
    modePill.className = 'pill pill-err';
    modePill.textContent = 'Erro no Google Agenda';
  } else {
    modePill.className = 'pill pill-warn';
    modePill.textContent = 'Google Agenda (mock)';
  }

  const notice = $('google-events-notice');
  if (calData.error) {
    notice.textContent = `Não foi possível ler o Google Agenda: ${calData.error}`;
    notice.classList.remove('hidden');
  } else if (calData.mode === 'mock') {
    notice.textContent = 'O backend está em MOCK_GOOGLE=true. Os eventos reais aparecerão quando as credenciais Google estiverem ativas.';
    notice.classList.remove('hidden');
  } else {
    notice.classList.add('hidden');
  }

  const apptEl = $('agenda-appointments-list');
  if (!appts.length) {
    apptEl.innerHTML = '<div class="empty-state">Nenhum agendamento encontrado para este filtro.</div>';
  } else {
    apptEl.innerHTML = appts
      .map((a) => {
        const isConfirmed = a.status === 'confirmed';
        return `
          <div class="item-row">
            <div>
              <div class="item-title">${escapeHtml(a.customer_name || a.phone)}</div>
              <div class="item-meta">${escapeHtml((a.services || []).join(' + '))} · ${formatMoney(a.total_price)} · ${a.total_minutes} min</div>
              <div class="item-meta">🗓 ${formatDateTime(a.start_iso)} → ${formatDateTime(a.end_iso)} · ${escapeHtml(a.phone)}</div>
            </div>
            <div class="item-actions">
              <span class="pill ${isConfirmed ? 'pill-ok' : 'pill-err'}">${isConfirmed ? 'Confirmado' : 'Cancelado'}</span>
              ${
                isConfirmed
                  ? `<button class="btn btn-outline btn-sm" data-reschedule="${escapeHtml(a.calendar_event_id)}">Reagendar</button>
                     <button class="btn btn-danger btn-sm" data-cancel="${escapeHtml(a.calendar_event_id)}">Cancelar</button>`
                  : ''
              }
            </div>
          </div>`;
      })
      .join('');
  }

  const evEl = $('google-events-list');
  if (!state.calendarEvents.length) {
    evEl.innerHTML = '<div class="empty-state">Nenhum evento no Google Agenda neste período.</div>';
  } else {
    evEl.innerHTML = state.calendarEvents
      .map(
        (ev) => `
        <div class="item-row">
          <div>
            <div class="item-title">${escapeHtml(ev.summary)}</div>
            <div class="item-meta">🗓 ${formatDateTime(ev.start_iso)} → ${formatDateTime(ev.end_iso)}</div>
          </div>
          ${ev.html_link ? `<a class="btn btn-outline btn-sm" href="${escapeHtml(ev.html_link)}" target="_blank" rel="noopener">Abrir ↗</a>` : '<span class="pill pill-neutral">Local</span>'}
        </div>`
      )
      .join('');
  }
}

function getFilteredContacts() {
  const q = $('crm-search').value.trim().toLowerCase();
  const stage = $('crm-stage-filter').value;
  return state.contacts.filter((c) => {
    if (stage && c.funnel_stage !== stage) return false;
    if (!q) return true;
    return `${c.name || ''} ${c.phone || ''} ${c.last_services || ''}`.toLowerCase().includes(q);
  });
}

function renderCrm() {
  const filtered = getFilteredContacts();
  const isTable = state.crmMode === 'table';
  $('crm-table-wrap').classList.toggle('hidden', !isTable);
  $('crm-kanban-wrap').classList.toggle('hidden', isTable);

  if (isTable) {
    const tbody = $('crm-table-body');
    if (!filtered.length) {
      tbody.innerHTML = '<tr><td colspan="7" class="empty-state">Nenhuma cliente encontrada.</td></tr>';
    } else {
      tbody.innerHTML = filtered
        .map(
          (c) => `
          <tr>
            <td><strong>${escapeHtml(c.name || 'Sem nome')}</strong></td>
            <td>${escapeHtml(c.phone)}</td>
            <td><span class="pill pill-neutral">${escapeHtml(c.funnel_stage)}</span></td>
            <td>${escapeHtml(c.last_services || '—')}</td>
            <td>${c.last_total_value ? formatMoney(c.last_total_value) : '—'}</td>
            <td><span class="pill ${c.handoff_active ? 'pill-warn' : 'pill-ok'}">${c.handoff_active ? 'Pausada' : 'Ativa'}</span></td>
            <td>
              <button class="btn btn-outline btn-sm" data-edit-contact="${escapeHtml(c.phone)}">Editar</button>
              <button class="btn btn-ghost btn-sm" data-open-chat="${escapeHtml(c.phone)}">Chat</button>
            </td>
          </tr>`
        )
        .join('');
    }
  } else {
    const stages = state.overview?.catalog?.funnel_stages || [];
    $('crm-kanban-wrap').innerHTML = stages
      .map((stage) => {
        const cards = filtered.filter((c) => c.funnel_stage === stage);
        return `
          <div class="kanban-col">
            <div class="kanban-col-header">
              <span>${escapeHtml(stage)}</span>
              <span>${cards.length}</span>
            </div>
            ${
              cards.length
                ? cards
                    .map(
                      (c) => `
                      <div class="kanban-card" data-edit-contact="${escapeHtml(c.phone)}">
                        <strong>${escapeHtml(c.name || 'Sem nome')}</strong>
                        <div class="muted-sm">${escapeHtml(c.phone)}</div>
                        ${c.last_services ? `<div class="muted-sm">${escapeHtml(c.last_services)}</div>` : ''}
                      </div>`
                    )
                    .join('')
                : '<div class="muted-sm">Sem clientes</div>'
            }
          </div>`;
      })
      .join('');
  }
}

async function loadSheetsPreview() {
  const card = $('sheets-preview-card');
  card.classList.remove('hidden');
  const data = await api('/admin/sheets/customers');
  const pill = $('sheets-mode-pill');
  const notice = $('sheets-notice');

  if (data.mode === 'live') {
    pill.className = 'pill pill-ok';
    pill.textContent = `Google Sheets (${data.tab_name})`;
    notice.classList.add('hidden');
  } else if (data.mode === 'error') {
    pill.className = 'pill pill-err';
    pill.textContent = 'Erro ao ler Sheets';
    notice.textContent = data.error || 'Falha ao acessar a planilha.';
    notice.classList.remove('hidden');
  } else {
    pill.className = 'pill pill-warn';
    pill.textContent = 'Modo mock';
    notice.textContent = 'Configure GOOGLE_SHEETS_SPREADSHEET_ID e MOCK_GOOGLE=false para ler as linhas reais da planilha.';
    notice.classList.remove('hidden');
  }

  const tbody = $('sheets-table-body');
  if (!data.rows || !data.rows.length) {
    tbody.innerHTML = '<tr><td colspan="9" class="empty-state">Nenhuma linha retornada do Google Sheets.</td></tr>';
  } else {
    tbody.innerHTML = data.rows
      .map(
        (r) => `
        <tr>
          <td>${escapeHtml(r.phone)}</td>
          <td>${escapeHtml(r.name)}</td>
          <td>${escapeHtml(r.funnel_stage)}</td>
          <td>${escapeHtml(r.services)}</td>
          <td>${escapeHtml(r.total_value)}</td>
          <td>${escapeHtml(r.appointment_dt)}</td>
          <td>${escapeHtml(r.status)}</td>
          <td>${escapeHtml(r.last_contact)}</td>
          <td>${escapeHtml(r.notes)}</td>
        </tr>`
      )
      .join('');
  }
}

function renderInboxList() {
  const q = $('inbox-search').value.trim().toLowerCase();
  const list = state.contacts.filter((c) => !q || `${c.name || ''} ${c.phone || ''}`.toLowerCase().includes(q));
  const el = $('inbox-contact-list');
  if (!list.length) {
    el.innerHTML = '<div class="empty-state">Nenhuma conversa ainda.</div>';
    return;
  }
  el.innerHTML = list
    .map(
      (c) => `
      <button class="contact-item ${state.selectedPhone === c.phone ? 'active' : ''}" data-select-phone="${escapeHtml(c.phone)}">
        <div class="contact-top">
          <strong>${escapeHtml(c.name || c.phone)}</strong>
          ${c.handoff_active ? '<span class="pill pill-warn">Humano</span>' : `<span class="muted-sm">${c.message_count || 0}</span>`}
        </div>
        <div class="contact-preview">${escapeHtml(c.last_message || 'Sem mensagens')}</div>
      </button>`
    )
    .join('');
}

async function openConversation(phone) {
  state.selectedPhone = phone;
  renderInboxList();
  const data = await api(`/admin/contacts/${encodeURIComponent(phone)}/messages`);
  const contact = data.contact || { phone, name: phone };

  $('inbox-empty').classList.add('hidden');
  $('inbox-active').classList.remove('hidden');
  $('thread-name').textContent = contact.name || contact.phone;
  $('thread-meta').textContent = `${contact.phone} · ${contact.funnel_stage || 'Entrou em contato'}`;

  const aiPill = $('thread-ai-pill');
  const toggleBtn = $('thread-toggle-ai-btn');
  if (contact.handoff_active) {
    aiPill.className = 'pill pill-warn';
    aiPill.textContent = 'IA Pausada';
    toggleBtn.textContent = 'Reativar IA';
  } else {
    aiPill.className = 'pill pill-ok';
    aiPill.textContent = 'IA Ativa';
    toggleBtn.textContent = 'Pausar IA';
  }

  const feed = $('thread-messages');
  if (!data.messages.length) {
    feed.innerHTML = '<div class="empty-state">Nenhuma mensagem registrada para esta cliente.</div>';
  } else {
    feed.innerHTML = data.messages
      .map(
        (m) => `
        <div class="bubble ${m.role === 'user' ? 'bubble-user' : 'bubble-bot'}">
          <div>${escapeHtml(m.content)}</div>
          <div class="bubble-time">${formatDateTime(m.created_at)}</div>
        </div>`
      )
      .join('');
    feed.scrollTop = feed.scrollHeight;
  }
}

function renderServicesView() {
  if (!state.overview) return;
  const { services, studio } = state.overview.catalog;

  const miniTitle = document.querySelector('.studio-mini-title');
  const miniSub = document.querySelector('.studio-mini-sub');
  if (miniTitle) miniTitle.textContent = studio.owner;
  if (miniSub) miniSub.textContent = `${studio.open_days_label} · ${studio.open_time}–${studio.close_time}`;

  const remDesc = $('reminders-desc');
  if (remDesc) {
    remDesc.textContent = `O agendador envia um lembrete automático ${studio.reminder_hours_before} horas antes de cada horário confirmado.`;
  }

  const listEl = $('services-catalog-list');
  if (!services.length) {
    listEl.innerHTML = '<div class="empty-state">Nenhum serviço cadastrado. Clique em "+ Novo serviço".</div>';
  } else {
    listEl.innerHTML = services
      .map(
        (s) => `
        <div class="service-tile">
          <div class="item-title">${escapeHtml(s.name)}</div>
          <div class="muted-sm">Duração: ${escapeHtml(s.duration_label)} (${s.duration_minutes} min)</div>
          <div class="service-price">${escapeHtml(s.price_label)}</div>
          <div class="service-tile-actions">
            <button class="btn btn-outline btn-sm" data-edit-service="${escapeHtml(s.id)}">Editar</button>
            <button class="btn btn-danger btn-sm" data-delete-service="${escapeHtml(s.id)}">Excluir</button>
          </div>
        </div>`
      )
      .join('');
  }

  const rows = [
    ['Estúdio', studio.name],
    ['Profissional', studio.owner],
    ['Endereço', studio.address],
    ['Instagram', studio.instagram],
    ['Estacionamento', studio.parking],
    ['Dias de atendimento', studio.open_days_label],
    ['Horário de início', `${studio.open_time} até ${studio.close_time}`],
    ['Antecedência mínima', `${studio.min_advance_hours} horas`],
    ['Intervalo entre clientes', `${studio.buffer_minutes} minutos`],
    ['Lembrete WhatsApp', `${studio.reminder_hours_before} horas antes`],
    ['Pagamento', studio.payment_methods],
  ];

  $('studio-info-list').innerHTML = rows
    .map(
      ([k, v]) => `
      <div class="info-row">
        <span class="info-key">${escapeHtml(k)}</span>
        <span class="info-val">${escapeHtml(v || '—')}</span>
      </div>`
    )
    .join('');
}

function openServiceModal(service = null) {
  state.editingServiceId = service ? service.id : null;
  $('service-modal-title').textContent = service ? 'Editar serviço' : 'Novo serviço';
  $('service-error').classList.add('hidden');
  $('service-name').value = service ? service.name : '';
  $('service-category').value = service ? service.category : 'cabelo';
  $('service-duration').value = service ? service.duration_minutes : 60;
  $('service-price').value = service ? service.price_brl : 50;
  $('service-aliases').value = service && service.aliases ? service.aliases.join(', ') : '';
  openModal('service-modal');
}

function openStudioModal() {
  const studio = state.overview?.catalog?.studio;
  if (!studio) return;
  $('studio-error').classList.add('hidden');
  $('studio-name').value = studio.name || '';
  $('studio-owner').value = studio.owner || '';
  $('studio-address').value = studio.address || '';
  $('studio-instagram').value = studio.instagram || '';
  $('studio-payment').value = studio.payment_methods || '';
  $('studio-parking').value = studio.parking || '';
  $('studio-open-time').value = studio.open_time || '08:00';
  $('studio-close-time').value = studio.close_time || '19:00';
  $('studio-min-advance').value = studio.min_advance_hours ?? 6;
  $('studio-buffer').value = studio.buffer_minutes ?? 30;
  $('studio-reminder-hours').value = studio.reminder_hours_before ?? 3;
  const activeDays = new Set(studio.open_weekdays || [0, 1, 2, 3, 4, 5]);
  document.querySelectorAll('#studio-weekdays input[type="checkbox"]').forEach((cb) => {
    cb.checked = activeDays.has(Number(cb.value));
  });
  openModal('studio-modal');
}

function updateBookSummary() {
  const checked = [...document.querySelectorAll('input[name="book-service"]:checked')];
  if (!checked.length) {
    $('book-services-summary').textContent = 'Selecione pelo menos 1 serviço.';
    return;
  }
  const minutes = checked.reduce((sum, el) => sum + Number(el.dataset.minutes || 0), 0);
  const price = checked.reduce((sum, el) => sum + Number(el.dataset.price || 0), 0);
  $('book-services-summary').textContent = `Total estimado: ${minutes} min · ${formatMoney(price)}`;
}

function openBookModal(prefill = {}) {
  $('book-form').reset();
  $('book-error').classList.add('hidden');
  $('book-slots-container').innerHTML = '';
  $('book-date').value = formatDateInput(new Date(Date.now() + 86400000));
  if (prefill.name) $('book-name').value = prefill.name;
  if (prefill.phone) $('book-phone').value = prefill.phone;
  updateBookSummary();
  openModal('book-modal');
}

function openContactModal(phone) {
  const c = state.contacts.find((item) => item.phone === phone);
  if (!c) return;
  state.editingContact = c;
  $('contact-name').value = c.name || '';
  $('contact-stage').value = c.funnel_stage || 'Entrou em contato';
  $('contact-notes').value = c.notes || '';
  openModal('contact-modal');
}

function wireEvents() {
  $('auth-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    state.apiKey = $('auth-key-input').value.trim();
    try {
      await bootstrapDashboard();
      localStorage.setItem(STORAGE_KEY, state.apiKey);
      $('auth-error').classList.add('hidden');
      $('auth-screen').classList.add('hidden');
      $('app-shell').classList.remove('hidden');
      toast('Bem-vinda ao painel Magaby Beauty!');
    } catch (err) {
      $('auth-error').textContent = err.message || 'Falha ao autenticar.';
      $('auth-error').classList.remove('hidden');
    }
  });

  $('logout-btn').addEventListener('click', () => logout());
  $('menu-toggle').addEventListener('click', openMobileSidebar);
  $('sidebar-backdrop').addEventListener('click', closeMobileSidebar);

  document.querySelectorAll('.nav-item').forEach((btn) => {
    btn.addEventListener('click', () => switchView(btn.dataset.view));
  });

  document.querySelectorAll('[data-goto]').forEach((btn) => {
    btn.addEventListener('click', () => switchView(btn.dataset.goto));
  });

  document.querySelectorAll('[data-close-modal]').forEach((el) => {
    el.addEventListener('click', () => closeModal(el.dataset.closeModal));
  });

  $('refresh-btn').addEventListener('click', async () => {
    try {
      await bootstrapDashboard();
      if (state.view === 'agenda') await loadAgendaView();
      if (state.selectedPhone) await openConversation(state.selectedPhone);
      toast('Dados atualizados.');
    } catch (err) {
      toast(err.message, true);
    }
  });

  $('quick-book-btn').addEventListener('click', () => openBookModal());
  $('agenda-new-btn').addEventListener('click', () => openBookModal());
  $('new-service-btn').addEventListener('click', () => openServiceModal());
  $('edit-studio-btn').addEventListener('click', () => openStudioModal());
  $('agenda-load-btn').addEventListener('click', () => loadAgendaView().catch((e) => toast(e.message, true)));
  $('agenda-status-filter').addEventListener('change', () => loadAgendaView().catch((e) => toast(e.message, true)));

  $('crm-search').addEventListener('input', renderCrm);
  $('crm-stage-filter').addEventListener('change', renderCrm);
  $('sync-sheets-btn').addEventListener('click', () => loadSheetsPreview().catch((e) => toast(e.message, true)));

  document.querySelectorAll('[data-crm-mode]').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.crmMode = btn.dataset.crmMode;
      document.querySelectorAll('[data-crm-mode]').forEach((b) => b.classList.toggle('active', b === btn));
      renderCrm();
    });
  });

  $('inbox-search').addEventListener('input', renderInboxList);

  document.body.addEventListener('click', async (e) => {
    const editBtn = e.target.closest('[data-edit-contact]');
    if (editBtn) return openContactModal(editBtn.dataset.editContact);

    const chatBtn = e.target.closest('[data-open-chat]');
    if (chatBtn) {
      switchView('inbox');
      return openConversation(chatBtn.dataset.openChat).catch((err) => toast(err.message, true));
    }

    const selectPhone = e.target.closest('[data-select-phone]');
    if (selectPhone) {
      return openConversation(selectPhone.dataset.selectPhone).catch((err) => toast(err.message, true));
    }

    const reschedBtn = e.target.closest('[data-reschedule]');
    if (reschedBtn) {
      const appt = state.appointments.find((a) => a.calendar_event_id === reschedBtn.dataset.reschedule);
      if (!appt) return;
      state.rescheduleEvent = appt;
      $('reschedule-summary').textContent = `${appt.customer_name || appt.phone} · ${(appt.services || []).join(' + ')}`;
      $('reschedule-date').value = appt.start_iso.slice(0, 10);
      $('reschedule-time').value = appt.start_iso.slice(11, 16);
      $('reschedule-error').classList.add('hidden');
      return openModal('reschedule-modal');
    }

    const cancelBtn = e.target.closest('[data-cancel]');
    if (cancelBtn) {
      if (!confirm('Deseja cancelar este agendamento no studio e no Google Agenda?')) return;
      try {
        await api(`/admin/appointments/${encodeURIComponent(cancelBtn.dataset.cancel)}`, { method: 'DELETE' });
        await bootstrapDashboard();
        await loadAgendaView();
        toast('Agendamento cancelado.');
      } catch (err) {
        toast(err.message, true);
      }
    }

    const editServiceBtn = e.target.closest('[data-edit-service]');
    if (editServiceBtn) {
      const svc = (state.overview?.catalog?.services || []).find((s) => s.id === editServiceBtn.dataset.editService);
      if (svc) openServiceModal(svc);
      return;
    }

    const deleteServiceBtn = e.target.closest('[data-delete-service]');
    if (deleteServiceBtn) {
      const svc = (state.overview?.catalog?.services || []).find((s) => s.id === deleteServiceBtn.dataset.deleteService);
      if (!svc) return;
      if (!confirm(`Deseja excluir o serviço "${svc.name}"?`)) return;
      try {
        const res = await api(`/admin/services/${encodeURIComponent(svc.id)}`, { method: 'DELETE' });
        state.overview.catalog = res.catalog;
        populateCatalogControls();
        renderServicesView();
        toast('Serviço excluído e sincronizado.');
      } catch (err) {
        toast(err.message, true);
      }
      return;
    }

    const slotBtn = e.target.closest('[data-slot-time]');
    if (slotBtn) {
      document.querySelectorAll('.slot-btn').forEach((b) => b.classList.remove('active'));
      slotBtn.classList.add('active');
      $('book-time').value = slotBtn.dataset.slotTime;
    }
  });

  $('book-services-picker').addEventListener('change', updateBookSummary);

  $('check-slots-btn').addEventListener('click', async () => {
    const services = [...document.querySelectorAll('input[name="book-service"]:checked')].map((el) => el.value);
    const targetDate = $('book-date').value;
    if (!services.length || !targetDate) {
      toast('Selecione serviços e data primeiro.', true);
      return;
    }
    try {
      const data = await api(`/admin/slots?target_date=${encodeURIComponent(targetDate)}&services=${encodeURIComponent(services.join(','))}`);
      const container = $('book-slots-container');
      if (!data.slots.length) {
        container.innerHTML = '<div class="muted-sm">Nenhum horário livre encontrado com as regras padrão nesta data.</div>';
      } else {
        container.innerHTML = data.slots
          .map((s) => `<button type="button" class="slot-btn" data-slot-time="${escapeHtml(s.label)}">${escapeHtml(s.label)}</button>`)
          .join('');
      }
    } catch (err) {
      toast(err.message, true);
    }
  });

  $('book-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const services = [...document.querySelectorAll('input[name="book-service"]:checked')].map((el) => el.value);
    if (!services.length) {
      $('book-error').textContent = 'Selecione pelo menos 1 serviço.';
      $('book-error').classList.remove('hidden');
      return;
    }
    const startIso = `${$('book-date').value}T${$('book-time').value}:00`;
    try {
      await api('/admin/appointments', {
        method: 'POST',
        body: JSON.stringify({
          customer_name: $('book-name').value.trim(),
          phone: $('book-phone').value.trim(),
          services,
          start_iso: startIso,
          notes: $('book-notes').value.trim(),
          force: $('book-force').checked,
        }),
      });
      closeModal('book-modal');
      await bootstrapDashboard();
      if (state.view === 'agenda') await loadAgendaView();
      toast('Agendamento criado e sincronizado!');
    } catch (err) {
      $('book-error').textContent = err.message;
      $('book-error').classList.remove('hidden');
    }
  });

  $('reschedule-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    if (!state.rescheduleEvent) return;
    const startIso = `${$('reschedule-date').value}T${$('reschedule-time').value}:00`;
    try {
      await api(`/admin/appointments/${encodeURIComponent(state.rescheduleEvent.calendar_event_id)}`, {
        method: 'PATCH',
        body: JSON.stringify({ start_iso: startIso, force: $('reschedule-force').checked }),
      });
      closeModal('reschedule-modal');
      await bootstrapDashboard();
      await loadAgendaView();
      toast('Horário reagendado com sucesso.');
    } catch (err) {
      $('reschedule-error').textContent = err.message;
      $('reschedule-error').classList.remove('hidden');
    }
  });

  $('contact-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    if (!state.editingContact) return;
    try {
      await api(`/admin/contacts/${encodeURIComponent(state.editingContact.phone)}`, {
        method: 'PATCH',
        body: JSON.stringify({
          name: $('contact-name').value.trim(),
          funnel_stage: $('contact-stage').value,
          notes: $('contact-notes').value.trim(),
        }),
      });
      closeModal('contact-modal');
      await bootstrapDashboard();
      toast('Cliente atualizada e sincronizada.');
    } catch (err) {
      toast(err.message, true);
    }
  });

  $('thread-toggle-ai-btn').addEventListener('click', async () => {
    if (!state.selectedPhone) return;
    const contact = state.contacts.find((c) => c.phone === state.selectedPhone);
    try {
      if (contact?.handoff_active) {
        await api(`/admin/contacts/${encodeURIComponent(state.selectedPhone)}/resume`, { method: 'POST' });
        toast('IA reativada para esta conversa.');
      } else {
        await api(`/admin/contacts/${encodeURIComponent(state.selectedPhone)}/handoff`, {
          method: 'POST',
          body: JSON.stringify({ reason: 'Pausada manualmente pelo painel web.' }),
        });
        toast('IA pausada. Atendimento humano ativado.');
      }
      await bootstrapDashboard();
      await openConversation(state.selectedPhone);
    } catch (err) {
      toast(err.message, true);
    }
  });

  $('thread-open-crm-btn').addEventListener('click', () => {
    if (state.selectedPhone) openContactModal(state.selectedPhone);
  });

  $('thread-book-btn').addEventListener('click', () => {
    const contact = state.contacts.find((c) => c.phone === state.selectedPhone);
    if (contact) openBookModal({ name: contact.name, phone: contact.phone });
  });

  $('sim-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const input = $('sim-input');
    const message = input.value.trim();
    const phone = $('sim-phone').value.trim() || '5511999990000';
    if (!message) return;

    const feed = $('sim-feed');
    feed.insertAdjacentHTML('beforeend', `<div class="bubble bubble-user"><div>${escapeHtml(message)}</div></div>`);
    input.value = '';
    feed.scrollTop = feed.scrollHeight;

    try {
      const res = await api('/admin/simulate', {
        method: 'POST',
        body: JSON.stringify({ phone, message, history: state.simHistory }),
      });
      const reply = res.reply || (res.handoff_triggered ? '[Transbordo humano acionado]' : 'Sem resposta da IA.');
      state.simHistory.push({ role: 'user', content: message });
      state.simHistory.push({ role: 'model', content: reply });
      feed.insertAdjacentHTML('beforeend', `<div class="bubble bubble-bot"><div>${escapeHtml(reply)}</div></div>`);
      feed.scrollTop = feed.scrollHeight;
    } catch (err) {
      toast(err.message, true);
    }
  });

  $('service-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const aliases = $('service-aliases')
      .value.split(',')
      .map((s) => s.trim())
      .filter(Boolean);
    const payload = {
      name: $('service-name').value.trim(),
      category: $('service-category').value.trim() || 'geral',
      duration_minutes: Number($('service-duration').value),
      price_brl: Number($('service-price').value),
      aliases,
    };
    try {
      const isEdit = Boolean(state.editingServiceId);
      const res = await api(
        isEdit ? `/admin/services/${encodeURIComponent(state.editingServiceId)}` : '/admin/services',
        {
          method: isEdit ? 'PATCH' : 'POST',
          body: JSON.stringify(payload),
        }
      );
      state.overview.catalog = res.catalog;
      populateCatalogControls();
      renderServicesView();
      closeModal('service-modal');
      toast(isEdit ? 'Serviço atualizado e sincronizado!' : 'Serviço criado e sincronizado!');
    } catch (err) {
      $('service-error').textContent = err.message;
      $('service-error').classList.remove('hidden');
    }
  });

  $('studio-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const openWeekdays = [...document.querySelectorAll('#studio-weekdays input[type="checkbox"]:checked')].map((el) =>
      Number(el.value)
    );
    if (!openWeekdays.length) {
      $('studio-error').textContent = 'Selecione pelo menos 1 dia de atendimento.';
      $('studio-error').classList.remove('hidden');
      return;
    }
    const payload = {
      name: $('studio-name').value.trim(),
      owner: $('studio-owner').value.trim(),
      address: $('studio-address').value.trim(),
      instagram: $('studio-instagram').value.trim(),
      payment_methods: $('studio-payment').value.trim(),
      parking: $('studio-parking').value.trim(),
      open_weekdays: openWeekdays,
      open_days_label: '',
      open_time: $('studio-open-time').value,
      close_time: $('studio-close-time').value,
      min_advance_hours: Number($('studio-min-advance').value),
      buffer_minutes: Number($('studio-buffer').value),
      reminder_hours_before: Number($('studio-reminder-hours').value),
    };
    try {
      const res = await api('/admin/studio', {
        method: 'PATCH',
        body: JSON.stringify(payload),
      });
      state.overview.catalog = res.catalog;
      populateCatalogControls();
      renderServicesView();
      closeModal('studio-modal');
      toast('Informações do studio salvas e sincronizadas!');
    } catch (err) {
      $('studio-error').textContent = err.message;
      $('studio-error').classList.remove('hidden');
    }
  });

  $('run-reminders-btn').addEventListener('click', async () => {
    try {
      const res = await api('/admin/reminders/run', { method: 'POST' });
      $('reminders-result').textContent = `Execução concluída: ${res.sent} lembrete(s) enviado(s).`;
      toast(`${res.sent} lembrete(s) enviado(s).`);
    } catch (err) {
      toast(err.message, true);
    }
  });
}

(async function init() {
  const today = new Date();
  const nextWeek = new Date(Date.now() + 7 * 86400000);
  $('agenda-start').value = formatDateInput(today);
  $('agenda-end').value = formatDateInput(nextWeek);

  wireEvents();

  if (state.apiKey) {
    try {
      await bootstrapDashboard();
      $('auth-screen').classList.add('hidden');
      $('app-shell').classList.remove('hidden');
    } catch {
      logout();
    }
  }
})();
