const STORAGE_KEY = 'magaby_admin_key';
const INSTALL_DISMISS_KEY = 'magaby_install_banner_dismissed';
const MOBILE_MQ = window.matchMedia('(max-width: 780px)');

function isMobileViewport() {
  return MOBILE_MQ.matches;
}

function isStandaloneApp() {
  return Boolean(window.navigator.standalone) || window.matchMedia('(display-mode: standalone)').matches;
}

function getPlatformInstallInfo() {
  const ua = navigator.userAgent || '';
  const isIOS = /iPad|iPhone|iPod/.test(ua) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  const isCriOS = /CriOS|FxiOS|EdgiOS|OPiOS|Instagram|FBAN|FBAV|WhatsApp/i.test(ua);
  return {
    isIOS,
    isNonSafariIOS: isIOS && isCriOS,
    isStandalone: isStandaloneApp(),
  };
}

const state = {
  apiKey: localStorage.getItem(STORAGE_KEY) || '',
  view: 'overview',
  overview: null,
  contacts: [],
  appointments: [],
  calendarEvents: [],
  crmMode: 'list',
  selectedPhone: null,
  rescheduleEvent: null,
  editingContact: null,
  editingServiceId: null,
  simHistory: [],
  calMode: 'week',
  calAnchorDate: new Date(),
  mergedEvents: [],
  serviceTab: 'cabelo',
  simAttachment: null,
  deferredInstallPrompt: null,
  overviewStart: '',
  overviewEnd: '',
  weekdayMetric: 'count',
};

const VIEW_META = {
  overview: ['Visão Geral', 'Acompanhe o movimento do studio em tempo real'],
  agenda: ['Agenda', 'Agendamentos locais e sincronização com o Google Agenda'],
  crm: ['Clientes & Funil', 'Gestão comercial integrada ao Google Sheets'],
  inbox: ['Conversas', 'Histórico do WhatsApp e controle de atendimento humano'],
  simulator: ['Simulador IA', 'Teste respostas da assistente Gemini antes de publicar'],
  services: ['Serviços & Ajustes', 'Catálogo do studio, regras de agenda e lembretes'],
};

const VIEW_MOBILE_TITLE = {
  overview: 'Visão Geral',
  agenda: 'Agenda',
  crm: 'Clientes',
  inbox: 'Conversas',
  simulator: 'Simulador IA',
  services: 'Serviços',
};

function updateViewHeader(viewName) {
  const [title, subtitle] = VIEW_META[viewName] || ['Painel', ''];
  $('view-title').textContent = isMobileViewport() ? (VIEW_MOBILE_TITLE[viewName] || title) : title;
  $('view-subtitle').textContent = subtitle;
}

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
  document.querySelectorAll('.nav-item, .mobile-tab').forEach((btn) => {
    btn.classList.toggle('active', btn.dataset.view === viewName);
  });
  document.querySelectorAll('.view').forEach((sec) => {
    sec.classList.toggle('active', sec.id === `view-${viewName}`);
  });
  updateViewHeader(viewName);
  closeMobileSidebar();

  if (viewName === 'agenda') loadAgendaView();
  if (viewName === 'crm') renderCrm();
  if (viewName === 'inbox') {
    closeMobileInboxThread();
    renderInboxList();
  }
  if (viewName === 'services') renderServicesView();

  if (isMobileViewport()) {
    window.scrollTo({ top: 0, behavior: 'instant' });
  }
}

function updateBodyScrollLock() {
  const sidebarOpen = $('sidebar')?.classList.contains('open');
  const modalOpen = Boolean(document.querySelector('.modal:not(.hidden)'));
  document.body.classList.toggle('scroll-locked', Boolean(sidebarOpen || modalOpen));
}

function openMobileSidebar() {
  $('sidebar').classList.add('open');
  $('sidebar-backdrop').classList.remove('hidden');
  updateBodyScrollLock();
}

function closeMobileSidebar() {
  $('sidebar').classList.remove('open');
  $('sidebar-backdrop').classList.add('hidden');
  updateBodyScrollLock();
}

function openModal(id) {
  $(id).classList.remove('hidden');
  updateBodyScrollLock();
}

function closeModal(id) {
  $(id).classList.add('hidden');
  updateBodyScrollLock();
}

function closeMobileInboxThread() {
  $('inbox-layout')?.classList.remove('is-thread-open');
}

function buildOverviewUrl() {
  const params = new URLSearchParams();
  if (state.overviewStart) params.set('start', state.overviewStart);
  if (state.overviewEnd) params.set('end', state.overviewEnd);
  const qs = params.toString();
  return qs ? `/admin/overview?${qs}` : '/admin/overview';
}

async function refreshOverviewForPeriod() {
  const overview = await api(buildOverviewUrl());
  state.overview = overview;
  renderOverview();
}

async function bootstrapDashboard() {
  const [overview, contacts, appointments] = await Promise.all([
    api(buildOverviewUrl()),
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
  ['nav-handoff-badge', 'mobile-handoff-badge'].forEach((badgeId) => {
    const badge = $(badgeId);
    if (!badge) return;
    badge.textContent = handoffCount > 99 ? '99+' : handoffCount;
    badge.classList.toggle('hidden', handoffCount === 0);
  });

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

function formatShortBrDate(isoDate) {
  if (!isoDate || !isoDate.includes('-')) return isoDate || '';
  const [, m, d] = isoDate.split('-');
  return `${d}/${m}`;
}

function formatCompactMoney(value) {
  const num = Number(value || 0);
  if (num >= 1000) {
    return `R$ ${Math.round(num).toLocaleString('pt-BR')}`;
  }
  return `R$ ${Math.round(num)}`;
}

function renderOverviewAnalytics() {
  if (!state.overview) return;
  const { stats, analytics } = state.overview;
  const weekdays = analytics?.weekdays || [];
  const weekly = analytics?.weekly || [];
  const avgTicket = Number(analytics?.avg_ticket || 0);
  const goalBrl = Number(analytics?.monthly_goal_brl || 8000);
  const totalRevenue = Number(stats?.projected_revenue || 0);

  // --- Spike 2: Movimento por Dia da Semana ---
  const metric = state.weekdayMetric === 'revenue' ? 'revenue' : 'count';
  document.querySelectorAll('[data-weekday-mode]').forEach((btn) => {
    btn.classList.toggle('active', btn.dataset.weekdayMode === metric);
  });

  const wdChart = $('overview-weekday-chart');
  const wdInsights = $('overview-weekday-insights');
  if (wdChart) {
    wdChart.style.setProperty('--vbar-cols', String(Math.max(1, weekdays.length)));
    const maxVal = Math.max(1, ...weekdays.map((d) => Number(d[metric] || 0)));
    const hasAny = weekdays.some((d) => Number(d[metric] || 0) > 0);

    wdChart.innerHTML = weekdays
      .map((d) => {
        const val = Number(d[metric] || 0);
        const hPct = val > 0 ? Math.max(14, Math.round((val / maxVal) * 100)) : 0;
        const isPeak = hasAny && val === maxVal;
        const valText = metric === 'count' ? String(d.count) : formatCompactMoney(d.revenue);
        const tip = `${d.full_label}: ${d.count} atendimento(s) · ${formatMoney(d.revenue)}`;
        return `
          <div class="vbar-col" title="${escapeHtml(tip)}">
            <span class="vbar-val ${isPeak ? 'is-peak' : ''}">${escapeHtml(valText)}</span>
            <div class="vbar-track">
              <div class="vbar-bar ${isPeak ? 'is-peak' : ''} ${val === 0 ? 'is-empty' : ''}" style="height:${val > 0 ? `${hPct}%` : '4px'}"></div>
            </div>
            <span class="vbar-label">${escapeHtml(d.label)}</span>
          </div>`;
      })
      .join('');

    if (wdInsights) {
      if (!hasAny) {
        wdInsights.innerHTML = '<span class="muted-sm">Sem atendimentos registrados neste período.</span>';
      } else {
        const sortedDesc = [...weekdays].sort((a, b) => b.count - a.count || b.revenue - a.revenue);
        const best = sortedDesc[0];
        const workdays = weekdays.filter((d) => d.weekday <= 5);
        const quietest = [...workdays].sort((a, b) => a.count - b.count || a.revenue - b.revenue)[0];
        wdInsights.innerHTML = `
          <span>Mais forte: <strong>${escapeHtml(best.full_label)}</strong> (${best.count} atend. · ${formatMoney(best.revenue)})</span>
          ${quietest && quietest.weekday !== best.weekday ? `<span>Oportunidade: <strong class="insight-warn">${escapeHtml(quietest.full_label)}</strong> (${quietest.count} atend.)</span>` : ''}`;
      }
    }
  }

  // --- Spike 3: Evolução do Faturamento por Semana + Meta ---
  const goalSelect = $('overview-goal-select');
  if (goalSelect) {
    const goalKey = String(Math.round(goalBrl));
    if (![...goalSelect.options].some((o) => o.value === goalKey)) {
      const opt = document.createElement('option');
      opt.value = goalKey;
      opt.textContent = formatMoney(goalBrl);
      goalSelect.appendChild(opt);
    }
    goalSelect.value = goalKey;
  }

  const pctGoal = goalBrl > 0 ? Math.round((totalRevenue / goalBrl) * 100) : 0;
  const clampedPct = Math.min(100, Math.max(0, pctGoal));
  const goalLabelEl = $('overview-goal-label');
  const goalFillEl = $('overview-goal-fill');
  if (goalLabelEl) {
    goalLabelEl.textContent = `${pctGoal}% (${formatMoney(totalRevenue)} / ${formatMoney(goalBrl)})`;
  }
  if (goalFillEl) {
    goalFillEl.style.width = `${clampedPct}%`;
    goalFillEl.classList.toggle('is-reached', pctGoal >= 100);
  }

  const wkChart = $('overview-weekly-chart');
  const wkInsights = $('overview-weekly-insights');
  if (wkChart) {
    wkChart.style.setProperty('--vbar-cols', String(Math.max(1, weekly.length)));
    const maxRev = Math.max(1, ...weekly.map((w) => Number(w.revenue || 0)));
    const hasAnyRev = weekly.some((w) => Number(w.revenue || 0) > 0);

    wkChart.innerHTML = weekly
      .map((w) => {
        const rev = Number(w.revenue || 0);
        const hPct = rev > 0 ? Math.max(14, Math.round((rev / maxRev) * 100)) : 0;
        const isPeak = hasAnyRev && rev === maxRev;
        const tip = `${w.label} (${w.range}): ${w.count} atendimento(s) · ${formatMoney(rev)}`;
        return `
          <div class="vbar-col" title="${escapeHtml(tip)}">
            <span class="vbar-val ${isPeak ? 'is-peak' : ''}">${escapeHtml(formatCompactMoney(rev))}</span>
            <div class="vbar-track">
              <div class="vbar-bar vbar-bar-wide ${isPeak ? 'is-peak' : ''} ${rev === 0 ? 'is-empty' : ''}" style="height:${rev > 0 ? `${hPct}%` : '4px'}"></div>
            </div>
            <span class="vbar-label">${escapeHtml(w.label)}</span>
            <span class="vbar-sub">${escapeHtml(w.range)}</span>
          </div>`;
      })
      .join('');

    if (wkInsights) {
      if (!hasAnyRev) {
        wkInsights.innerHTML = '<span class="muted-sm">Sem faturamento registrado neste período.</span>';
      } else {
        const bestW = [...weekly].sort((a, b) => b.revenue - a.revenue)[0];
        wkInsights.innerHTML = `
          <span>Melhor período: <strong>${escapeHtml(bestW.label)}</strong> (${escapeHtml(bestW.range)} · ${formatMoney(bestW.revenue)})</span>
          <span>Ticket médio: <strong>${formatMoney(avgTicket)}</strong></span>`;
      }
    }
  }
}

function renderOverview() {
  if (!state.overview) return;
  const { stats, upcoming_appointments: upcoming, integrations, period } = state.overview;

  $('kpi-today').textContent = stats.today_appointments;
  $('kpi-confirmed').textContent = stats.confirmed_appointments;
  $('kpi-revenue').textContent = formatMoney(stats.projected_revenue);

  if (period?.start && period?.end) {
    state.overviewStart = period.start;
    state.overviewEnd = period.end;
    const startInput = $('overview-start-date');
    const endInput = $('overview-end-date');
    if (startInput && startInput.value !== period.start) startInput.value = period.start;
    if (endInput && endInput.value !== period.end) endInput.value = period.end;
    const rangeLabel = `de ${formatShortBrDate(period.start)} a ${formatShortBrDate(period.end)}`;
    const confMeta = $('kpi-confirmed-meta');
    const revMeta = $('kpi-revenue-meta');
    if (confMeta) confMeta.textContent = rangeLabel;
    if (revMeta) revMeta.textContent = rangeLabel;
  }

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

  renderOverviewAnalytics();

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
      editableAction: 'gcal',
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
        <div class="integration-tile-head">
          <div class="integration-name">${escapeHtml(t.name)}</div>
          ${t.editableAction === 'gcal' ? '<button type="button" class="btn btn-outline btn-xs integration-edit-btn" data-edit-gcal aria-label="Editar e-mail do Google Agenda">Editar</button>' : ''}
        </div>
        <div><span class="pill ${t.cls}">${escapeHtml(t.status)}</span></div>
        <div class="muted-sm" title="${escapeHtml(t.sub)}">${escapeHtml(t.sub)}</div>
      </div>`
    )
    .join('');

  updateInstallBannerVisibility();
}

function updateInstallBannerVisibility() {
  const banner = $('install-app-banner');
  if (!banner) return;
  const dismissed = localStorage.getItem(INSTALL_DISMISS_KEY) === '1';
  banner.classList.toggle('hidden', isStandaloneApp() || dismissed);
}

function openGoogleCalendarModal() {
  const integrations = state.overview?.integrations || {};
  $('gcal-error').classList.add('hidden');
  $('gcal-email-input').value = integrations.google_calendar_id || '';
  const saEmail = integrations.google_service_account_email || '';
  const saBox = $('gcal-sa-box');
  if (saEmail) {
    $('gcal-sa-email').textContent = saEmail;
    saBox.classList.remove('hidden');
  } else {
    saBox.classList.add('hidden');
  }
  openModal('google-calendar-modal');
  setTimeout(() => $('gcal-email-input')?.focus(), 60);
}

function openInstallAppModal() {
  const info = getPlatformInstallInfo();
  const statusPill = $('install-status-pill');
  const nativeBtn = $('install-native-btn');
  const safariNotice = $('install-safari-notice');

  if (info.isStandalone) {
    statusPill.className = 'pill pill-ok';
    statusPill.textContent = 'Já instalado como App';
  } else if (info.isIOS) {
    statusPill.className = 'pill pill-ok';
    statusPill.textContent = 'Pronto para iPhone';
  } else {
    statusPill.className = 'pill pill-neutral';
    statusPill.textContent = 'Atalho de App (iPhone / Celular)';
  }

  nativeBtn.classList.toggle('hidden', !state.deferredInstallPrompt || info.isStandalone);
  safariNotice.classList.toggle('hidden', !info.isNonSafariIOS);
  closeMobileSidebar();
  openModal('install-app-modal');
}

async function copyTextToClipboard(text, successMsg) {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
    } else {
      const tmp = document.createElement('textarea');
      tmp.value = text;
      tmp.style.position = 'fixed';
      tmp.style.opacity = '0';
      document.body.appendChild(tmp);
      tmp.select();
      document.execCommand('copy');
      tmp.remove();
    }
    toast(successMsg);
  } catch {
    toast('Não foi possível copiar automaticamente.', true);
  }
}

const DOW_SHORT = ['Dom', 'Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb'];
const MONTH_NAMES = [
  'Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho',
  'Julho', 'Agosto', 'Setembro', 'Outubro', 'Novembro', 'Dezembro',
];
const MONTH_SHORT = ['Jan', 'Fev', 'Mar', 'Abr', 'Mai', 'Jun', 'Jul', 'Ago', 'Set', 'Out', 'Nov', 'Dez'];

function startOfDay(d) {
  return new Date(d.getFullYear(), d.getMonth(), d.getDate());
}

function addDays(d, n) {
  return new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);
}

function getMonday(d) {
  const day = d.getDay(); // 0=Dom .. 6=Sáb
  const diff = day === 0 ? -6 : 1 - day;
  return addDays(d, diff);
}

function isSameDay(a, b) {
  return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
}

function formatHHMM(d) {
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
}

function classifyEventColor(ev) {
  const catalogServices = state.overview?.catalog?.services || [];
  const rawNames = (ev.rawAppointment?.services || []).map((s) => String(s || '').trim().toLowerCase());
  if (rawNames.length && catalogServices.length) {
    const matched = catalogServices.filter(
      (s) => rawNames.includes(s.name.toLowerCase()) || rawNames.includes(s.id.toLowerCase())
    );
    if (matched.some((s) => normalizeServiceCategory(s.category) === 'unha')) {
      return 'ev-unha';
    }
    if (matched.some((s) => normalizeServiceCategory(s.category) === 'cabelo')) {
      return 'ev-cabelo';
    }
  }
  const text = `${ev.servicesLabel || ''} ${ev.title || ''}`.toLowerCase();
  const nailKeywords = [
    'unha', 'gel', 'blindagem', 'molde', 'fibra', 'francesinha',
    'encapsulada', 'cromado', 'esmalta', 'alongamento', 'remoção', 'remocao',
  ];
  if (nailKeywords.some((kw) => text.includes(kw))) {
    return 'ev-unha';
  }
  return 'ev-cabelo';
}

function classifyEventDotColor(ev) {
  return classifyEventColor(ev) === 'ev-unha' ? 'dot-unha' : 'dot-cabelo';
}

function getCalRange() {
  const anchor = startOfDay(state.calAnchorDate);
  if (state.calMode === 'day') {
    const mon = getMonday(anchor);
    const sun = addDays(mon, 6);
    return { start: mon, end: sun, days: [anchor] };
  }
  if (state.calMode === 'month') {
    const firstOfMonth = new Date(anchor.getFullYear(), anchor.getMonth(), 1);
    const lastOfMonth = new Date(anchor.getFullYear(), anchor.getMonth() + 1, 0);
    const gridStart = getMonday(firstOfMonth);
    const lastDow = lastOfMonth.getDay();
    const gridEnd = lastDow === 0 ? lastOfMonth : addDays(lastOfMonth, 7 - lastDow);
    const days = [];
    for (let c = new Date(gridStart); c <= gridEnd; c = addDays(c, 1)) {
      days.push(new Date(c));
    }
    return { start: gridStart, end: gridEnd, days };
  }
  // week: Seg–Sáb (ou inclui Dom se hoje for domingo)
  const mon = getMonday(anchor);
  const days = [];
  const count = anchor.getDay() === 0 ? 7 : 6;
  for (let i = 0; i < count; i++) {
    days.push(addDays(mon, i));
  }
  return { start: days[0], end: days[days.length - 1], days };
}

function mergeAgendaEvents(appts, calEvents) {
  const merged = [];
  const seenIds = new Set();

  for (const a of appts) {
    if (a.status !== 'confirmed') continue;
    const start = new Date(a.start_iso);
    const end = new Date(a.end_iso);
    if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())) continue;
    seenIds.add(a.calendar_event_id);
    merged.push({
      id: a.calendar_event_id,
      kind: 'studio',
      title: a.customer_name || a.phone,
      servicesLabel: (a.services || []).join(' + '),
      phone: a.phone,
      price: a.total_price,
      minutes: a.total_minutes,
      start,
      end,
      rawAppointment: a,
      htmlLink: '',
    });
  }

  for (const ev of calEvents) {
    if (seenIds.has(ev.id)) continue;
    const start = new Date(ev.start_iso);
    const end = new Date(ev.end_iso);
    if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())) continue;
    merged.push({
      id: ev.id,
      kind: 'google',
      title: ev.summary || 'Evento Google',
      servicesLabel: ev.location || 'Google Agenda',
      phone: '',
      price: null,
      minutes: Math.max(15, Math.round((end - start) / 60000)),
      start,
      end,
      rawAppointment: null,
      htmlLink: ev.html_link || '',
      description: ev.description || '',
    });
  }

  merged.sort((a, b) => a.start - b.start);
  return merged;
}

function renderNextApptToast() {
  const el = $('next-appt-toast');
  if (!el) return;
  const now = new Date();
  const next = state.mergedEvents.find((ev) => ev.kind === 'studio' && ev.end > now);
  if (!next) {
    el.classList.add('hidden');
    el.dataset.eventId = '';
    return;
  }
  const diffMin = Math.round((next.start - now) / 60000);
  let whenLabel = formatDateTime(next.start.toISOString());
  if (diffMin <= 0) {
    whenLabel = 'em andamento agora';
  } else if (diffMin < 60) {
    whenLabel = `em ${diffMin} min`;
  } else if (diffMin < 1440 && isSameDay(next.start, now)) {
    const h = Math.floor(diffMin / 60);
    const m = diffMin % 60;
    whenLabel = m ? `em ${h}h${String(m).padStart(2, '0')}` : `em ${h}h`;
  }
  el.dataset.eventId = next.id;
  el.innerHTML = `
    <span class="next-appt-icon">◷</span>
    <div>
      <div class="next-appt-label">Próximo atendimento</div>
      <div class="next-appt-sub">${escapeHtml(next.title)} · ${escapeHtml(whenLabel)}</div>
    </div>`;
  el.classList.remove('hidden');
}

function layoutOverlappingEvents(dayEvents) {
  const sorted = [...dayEvents].sort((a, b) => a.start - b.start || b.end - a.end);
  const clusters = [];
  for (const ev of sorted) {
    let placed = false;
    for (const cluster of clusters) {
      if (cluster.maxEnd > ev.start) {
        cluster.items.push(ev);
        if (ev.end > cluster.maxEnd) cluster.maxEnd = ev.end;
        placed = true;
        break;
      }
    }
    if (!placed) {
      clusters.push({ items: [ev], maxEnd: ev.end });
    }
  }
  const positioned = [];
  for (const cluster of clusters) {
    const cols = [];
    for (const ev of cluster.items) {
      let colIdx = cols.findIndex((endTime) => endTime <= ev.start);
      if (colIdx === -1) {
        colIdx = cols.length;
        cols.push(ev.end);
      } else {
        cols[colIdx] = ev.end;
      }
      positioned.push({ ev, colIdx, totalCols: 0 });
    }
    const total = cols.length;
    for (const item of positioned.slice(positioned.length - cluster.items.length)) {
      item.totalCols = total;
    }
  }
  return positioned;
}

function renderMobileWeekStrip() {
  const strip = $('cal-mobile-week-strip');
  if (!strip) return;
  if (state.calMode !== 'day') {
    strip.classList.add('hidden');
    strip.innerHTML = '';
    return;
  }
  const anchor = startOfDay(state.calAnchorDate);
  const mon = getMonday(anchor);
  const today = startOfDay(new Date());
  const days = [];
  for (let i = 0; i < 7; i++) {
    days.push(addDays(mon, i));
  }

  strip.innerHTML = days
    .map((d) => {
      const isSelected = isSameDay(d, anchor);
      const isToday = isSameDay(d, today);
      const hasEvents = state.mergedEvents.some((ev) => isSameDay(ev.start, d));
      return `
        <button type="button"
          class="cal-strip-day ${isSelected ? 'is-selected' : ''} ${isToday ? 'is-today' : ''} ${hasEvents ? 'has-events' : ''}"
          data-cal-jump-day="${formatDateInput(d)}"
          aria-pressed="${isSelected ? 'true' : 'false'}">
          <span class="cal-strip-dow">${DOW_SHORT[d.getDay()]}</span>
          <span class="cal-strip-num">${d.getDate()}</span>
          <span class="cal-strip-dot" aria-hidden="true"></span>
        </button>`;
    })
    .join('');
  strip.classList.remove('hidden');
}

function renderTimeGrid(days) {
  const START_HOUR = 8;
  const END_HOUR = 20;
  const HOUR_HEIGHT = 60;
  const totalHeight = (END_HOUR - START_HOUR + 1) * HOUR_HEIGHT;
  const today = new Date();
  const minEventMins = isMobileViewport() ? 42 : 32;

  const hoursHtml = [];
  for (let h = START_HOUR; h <= END_HOUR; h++) {
    hoursHtml.push(`<div class="cal-hour-label">${String(h).padStart(2, '0')}:00</div>`);
  }

  const headerHtml = days
    .map((d) => {
      const todayCls = isSameDay(d, today) ? 'is-today' : '';
      return `
        <div class="cal-day-head ${todayCls}" data-cal-jump-day="${formatDateInput(d)}" title="Ver dia">
          <div class="cal-day-dow">${DOW_SHORT[d.getDay()]}</div>
          <div class="cal-day-num">${d.getDate()}</div>
        </div>`;
    })
    .join('');

  const colsHtml = days
    .map((d) => {
      const dateStr = formatDateInput(d);
      const isToday = isSameDay(d, today);
      const slots = [];
      for (let h = START_HOUR; h <= END_HOUR; h++) {
        const timeStr = `${String(h).padStart(2, '0')}:00`;
        slots.push(`<div class="cal-hour-slot" data-cal-slot-date="${dateStr}" data-cal-slot-time="${timeStr}" title="Agendar em ${dateStr} às ${timeStr}"></div>`);
      }

      let nowLine = '';
      if (isToday) {
        const minsNow = (today.getHours() - START_HOUR) * 60 + today.getMinutes();
        if (minsNow >= 0 && minsNow <= (END_HOUR - START_HOUR + 1) * 60) {
          nowLine = `<div class="cal-now-line" style="top:${minsNow}px"></div>`;
        }
      }

      const dayEvents = state.mergedEvents.filter((ev) => isSameDay(ev.start, d));
      const positioned = layoutOverlappingEvents(dayEvents);
      const eventsHtml = positioned
        .map(({ ev, colIdx, totalCols }) => {
          const startMins = (ev.start.getHours() - START_HOUR) * 60 + ev.start.getMinutes();
          const endMins = (ev.end.getHours() - START_HOUR) * 60 + ev.end.getMinutes();
          const clampedStart = Math.max(0, startMins);
          const clampedEnd = Math.min((END_HOUR - START_HOUR + 1) * 60, Math.max(clampedStart + minEventMins, endMins));
          const top = clampedStart;
          const height = clampedEnd - clampedStart;
          const widthPct = 100 / totalCols;
          const leftPct = colIdx * widthPct;
          const colorCls = classifyEventColor(ev);
          const compact = height < 52;
          return `
            <button type="button"
              class="cal-event ${colorCls}"
              data-cal-event-id="${escapeHtml(ev.id)}"
              style="top:${top}px;height:${height}px;left:calc(${leftPct}% + 3px);width:calc(${widthPct}% - 6px)">
              <div class="cal-event-title">${escapeHtml(ev.title)}</div>
              ${!compact ? `<div class="cal-event-sub">${escapeHtml(ev.servicesLabel)}</div>` : ''}
              <div class="cal-event-time">${formatHHMM(ev.start)} – ${formatHHMM(ev.end)}</div>
            </button>`;
        })
        .join('');

      return `
        <div class="cal-day-col ${isToday ? 'is-today' : ''}" style="height:${totalHeight}px">
          ${slots.join('')}
          ${nowLine}
          ${eventsHtml}
        </div>`;
    })
    .join('');

  return `
    <div class="cal-grid-wrap ${state.calMode === 'day' ? 'cal-mode-day' : ''}">
      <div class="cal-header-row" style="--cal-days:${days.length}">
        <div class="cal-time-spacer"></div>
        ${headerHtml}
      </div>
      <div class="cal-body-grid" style="--cal-days:${days.length}">
        <div class="cal-time-axis">${hoursHtml.join('')}</div>
        ${colsHtml}
      </div>
    </div>`;
}

function renderMonthGrid(days) {
  const today = new Date();
  const anchorMonth = state.calAnchorDate.getMonth();
  const dows = ['Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb', 'Dom']
    .map((d) => `<div class="cal-month-dow">${d}</div>`)
    .join('');

  const cells = days
    .map((d) => {
      const dateStr = formatDateInput(d);
      const isMuted = d.getMonth() !== anchorMonth;
      const isToday = isSameDay(d, today);
      const dayEvents = state.mergedEvents.filter((ev) => isSameDay(ev.start, d));
      const shown = dayEvents.slice(0, 3);
      const extra = dayEvents.length - shown.length;
      const dotsShown = dayEvents.slice(0, 4);
      const dotsExtra = dayEvents.length - dotsShown.length;

      const chips = shown
        .map(
          (ev) => `
          <div class="cal-month-chip ${classifyEventColor(ev)}" data-cal-event-id="${escapeHtml(ev.id)}" title="${escapeHtml(ev.title)}">
            ${formatHHMM(ev.start)} ${escapeHtml(ev.title)}
          </div>`
        )
        .join('');

      const dotsHtml = dayEvents.length
        ? `<div class="cal-month-dots" aria-label="${dayEvents.length} agendamento(s)">
            ${dotsShown.map((ev) => `<span class="cal-month-dot ${classifyEventDotColor(ev)}"></span>`).join('')}
            ${dotsExtra > 0 ? `<span class="cal-month-dot-extra">+${dotsExtra}</span>` : ''}
          </div>`
        : '';

      return `
        <div class="cal-month-cell ${isMuted ? 'is-muted' : ''} ${isToday ? 'is-today' : ''}" data-cal-jump-day="${dateStr}">
          <div class="cal-month-num">${d.getDate()}</div>
          ${chips}
          ${extra > 0 ? `<div class="cal-month-more">+${extra} mais</div>` : ''}
          ${dotsHtml}
        </div>`;
    })
    .join('');

  return `<div class="cal-month-grid">${dows}${cells}</div>`;
}

function updateCalPeriodLabel() {
  const a = state.calAnchorDate;
  const label = $('cal-period-label');
  if (!label) return;
  if (state.calMode === 'day') {
    if (isMobileViewport()) {
      label.textContent = `${DOW_SHORT[a.getDay()]}, ${a.getDate()} ${MONTH_SHORT[a.getMonth()]}`;
    } else {
      label.textContent = `${DOW_SHORT[a.getDay()]}, ${a.getDate()} de ${MONTH_NAMES[a.getMonth()]} ${a.getFullYear()}`;
    }
  } else {
    label.textContent = `${MONTH_NAMES[a.getMonth()]} ${a.getFullYear()}`;
  }
}

async function loadAgendaView() {
  const { start, end, days } = getCalRange();
  updateCalPeriodLabel();
  document.querySelectorAll('[data-cal-mode]').forEach((b) => {
    b.classList.toggle('active', b.dataset.calMode === state.calMode);
  });

  const [appts, calData] = await Promise.all([
    api('/admin/appointments?status=confirmed'),
    api(`/admin/calendar/events?start=${encodeURIComponent(formatDateInput(start))}&end=${encodeURIComponent(formatDateInput(end))}`),
  ]);

  state.appointments = appts;
  state.calendarEvents = calData.events || [];
  state.mergedEvents = mergeAgendaEvents(appts, state.calendarEvents);

  const notice = $('google-events-notice');
  if (calData.error) {
    notice.textContent = `Não foi possível ler o Google Agenda: ${calData.error}`;
    notice.classList.remove('hidden');
  } else {
    notice.classList.add('hidden');
  }

  renderNextApptToast();
  renderMobileWeekStrip();
  $('calendar-stage').innerHTML = state.calMode === 'month' ? renderMonthGrid(days) : renderTimeGrid(days);
}

function openEventDetailModal(eventId) {
  const ev = state.mergedEvents.find((item) => item.id === eventId);
  if (!ev) return;

  $('event-detail-title').textContent = ev.title;
  const rows = [
    ['Origem', ev.kind === 'studio' ? 'Agendamento do Studio' : 'Google Agenda'],
    ['Serviço / Local', ev.servicesLabel || '—'],
    ['Data', formatDateInput(ev.start).split('-').reverse().join('/')],
    ['Horário', `${formatHHMM(ev.start)} – ${formatHHMM(ev.end)} (${ev.minutes} min)`],
  ];
  if (ev.phone) rows.push(['WhatsApp', ev.phone]);
  if (ev.price !== null && ev.price !== undefined) rows.push(['Valor', formatMoney(ev.price)]);
  if (ev.description) rows.push(['Detalhes', ev.description]);

  const actions =
    ev.kind === 'studio'
      ? `
        ${ev.phone ? `<button class="btn btn-ghost btn-sm" data-open-chat="${escapeHtml(ev.phone)}" data-close-modal="event-detail-modal">Ver conversa</button>` : ''}
        <button class="btn btn-outline btn-sm" data-reschedule="${escapeHtml(ev.id)}" data-close-modal="event-detail-modal">Reagendar</button>
        <button class="btn btn-danger btn-sm" data-cancel="${escapeHtml(ev.id)}" data-close-modal="event-detail-modal">Cancelar</button>
      `
      : `
        ${ev.htmlLink ? `<a class="btn btn-primary btn-sm" href="${escapeHtml(ev.htmlLink)}" target="_blank" rel="noopener">Abrir no Google Agenda ↗</a>` : ''}
      `;

  $('event-detail-body').innerHTML = `
    <div class="detail-grid">
      ${rows.map(([k, v]) => `<div class="detail-row"><span class="info-key">${escapeHtml(k)}</span><span class="info-val">${escapeHtml(v)}</span></div>`).join('')}
    </div>
    <div class="detail-actions">
      <button type="button" class="btn btn-ghost btn-sm" data-close-modal="event-detail-modal">Fechar</button>
      ${actions}
    </div>`;

  openModal('event-detail-modal');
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

function getInitials(name, phone) {
  const clean = String(name || '').trim();
  if (clean) {
    const parts = clean.split(/\s+/).filter(Boolean);
    if (parts.length >= 2) {
      return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
    }
    return clean.slice(0, 2).toUpperCase();
  }
  const digits = String(phone || '').replace(/\D/g, '');
  return digits ? digits.slice(-2) : 'MB';
}

function renderCrm() {
  const filtered = getFilteredContacts();
  const isList = state.crmMode !== 'kanban';
  $('crm-list-wrap').classList.toggle('hidden', !isList);
  $('crm-kanban-wrap').classList.toggle('hidden', isList);

  if (isList) {
    const listEl = $('crm-list-body');
    if (!filtered.length) {
      listEl.innerHTML = '<div class="empty-state">Nenhuma cliente encontrada.</div>';
    } else {
      listEl.innerHTML = filtered
        .map((c) => {
          const initials = getInitials(c.name, c.phone);
          const aiTitle = c.handoff_active ? 'IA Pausada (atendimento humano)' : 'IA Ativa';
          return `
          <div class="crm-list-item">
            <div class="crm-avatar" aria-hidden="true">${escapeHtml(initials)}</div>
            <div class="crm-list-main">
              <div class="crm-list-top">
                <strong class="crm-list-name">${escapeHtml(c.name || 'Sem nome')}</strong>
                <div class="crm-list-badges">
                  <span class="pill pill-neutral">${escapeHtml(c.funnel_stage)}</span>
                  <span class="crm-ai-dot ${c.handoff_active ? 'is-paused' : 'is-active'}" title="${aiTitle}" aria-label="${aiTitle}"></span>
                </div>
              </div>
              <div class="crm-list-meta">
                <span>${escapeHtml(c.phone)}</span>
                ${c.last_services ? `<span>· ${escapeHtml(c.last_services)}</span>` : ''}
                ${c.last_total_value ? `<span class="crm-list-price">· ${formatMoney(c.last_total_value)}</span>` : ''}
                ${c.handoff_active ? '<span class="crm-paused-tag">· IA pausada</span>' : ''}
              </div>
            </div>
            <div class="crm-list-actions">
              <button type="button" class="btn btn-outline btn-xs" data-edit-contact="${escapeHtml(c.phone)}">Editar</button>
              <button type="button" class="btn btn-ghost btn-xs" data-open-chat="${escapeHtml(c.phone)}">Chat</button>
            </div>
          </div>`;
        })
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
    tbody.innerHTML = '<tr class="empty-row"><td colspan="9" class="empty-state">Nenhuma linha retornada do Google Sheets.</td></tr>';
  } else {
    tbody.innerHTML = data.rows
      .map(
        (r) => `
        <tr>
          <td data-label="Telefone">${escapeHtml(r.phone)}</td>
          <td data-label="Nome">${escapeHtml(r.name)}</td>
          <td data-label="Etapa">${escapeHtml(r.funnel_stage)}</td>
          <td data-label="Serviço(s)">${escapeHtml(r.services)}</td>
          <td data-label="Valor">${escapeHtml(r.total_value)}</td>
          <td data-label="Agendamento">${escapeHtml(r.appointment_dt)}</td>
          <td data-label="Status">${escapeHtml(r.status)}</td>
          <td data-label="Último Contato">${escapeHtml(r.last_contact)}</td>
          <td data-label="Observações">${escapeHtml(r.notes)}</td>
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
  $('inbox-layout')?.classList.add('is-thread-open');
  const data = await api(`/admin/contacts/${encodeURIComponent(phone)}/messages`);
  const contact = data.contact || { phone, name: phone };

  $('inbox-empty').classList.add('hidden');
  $('inbox-active').classList.remove('hidden');
  if (isMobileViewport()) {
    window.scrollTo({ top: 0, behavior: 'instant' });
  }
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

function normalizeServiceCategory(cat) {
  const c = String(cat || '').trim().toLowerCase();
  if (c === 'cabelo') return 'cabelo';
  if (c === 'unha' || c === 'unhas') return 'unha';
  return 'geral';
}

function updateServicePriceFieldUI() {
  const priceType = $('service-price-type').value;
  const maxWrap = $('service-price-max-wrap');
  const label = $('service-price-label');
  if (priceType === 'range') {
    label.textContent = 'Valor mínimo (R$)';
    maxWrap.classList.remove('hidden');
  } else if (priceType === 'from') {
    label.textContent = 'Valor inicial (R$)';
    maxWrap.classList.add('hidden');
  } else {
    label.textContent = 'Valor (R$)';
    maxWrap.classList.add('hidden');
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

  const hairServices = services.filter((s) => normalizeServiceCategory(s.category) === 'cabelo');
  const nailServices = services.filter((s) => normalizeServiceCategory(s.category) === 'unha');
  const otherServices = services.filter((s) => normalizeServiceCategory(s.category) === 'geral');

  if (state.serviceTab === 'geral' && !otherServices.length) {
    state.serviceTab = 'cabelo';
  }

  const tabsEl = $('service-category-tabs');
  if (tabsEl) {
    const tabs = [
      { key: 'cabelo', label: `Cabelo (${hairServices.length})` },
      { key: 'unha', label: `Unhas (${nailServices.length})` },
    ];
    if (otherServices.length) {
      tabs.push({ key: 'geral', label: `Outros (${otherServices.length})` });
    }
    tabsEl.innerHTML = tabs
      .map(
        (t) => `<button type="button" class="seg-btn ${state.serviceTab === t.key ? 'active' : ''}" data-service-tab="${t.key}">${escapeHtml(t.label)}</button>`
      )
      .join('');
  }

  const activeList =
    state.serviceTab === 'unha' ? nailServices : state.serviceTab === 'geral' ? otherServices : hairServices;

  const photoCount = activeList.filter((s) => s.requires_photo_quote).length;
  const photoBadge = $('service-photo-count');
  if (photoBadge) {
    photoBadge.textContent = `${photoCount} com foto p/ orçamento`;
    photoBadge.classList.toggle('hidden', photoCount === 0);
  }

  const listEl = $('services-catalog-list');
  if (!activeList.length) {
    listEl.innerHTML = '<div class="empty-state">Nenhum serviço nesta categoria. Clique em "+ Novo serviço".</div>';
  } else {
    const grouped = new Map();
    for (const s of activeList) {
      const sub = (s.subcategory || 'Geral').trim();
      if (!grouped.has(sub)) grouped.set(sub, []);
      grouped.get(sub).push(s);
    }

    listEl.innerHTML = [...grouped.entries()]
      .map(
        ([subName, items]) => `
        <div class="editorial-group">
          <div class="editorial-group-title">${escapeHtml(subName)}</div>
          ${items
            .map(
              (s) => `
              <div class="editorial-row">
                <div class="editorial-row-info">
                  <div class="editorial-row-name">
                    <span>${escapeHtml(s.name)}</span>
                    ${s.requires_photo_quote ? '<span class="pill pill-warn">Foto p/ orçamento</span>' : ''}
                  </div>
                  <div class="editorial-row-meta">Duração: ${escapeHtml(s.duration_label)} (${s.duration_minutes} min)</div>
                </div>
                <div class="editorial-row-right">
                  <div class="editorial-price">${escapeHtml(s.price_label)}</div>
                  <div class="editorial-actions">
                    <button type="button" class="btn btn-outline btn-xs" data-edit-service="${escapeHtml(s.id)}">Editar</button>
                    <button type="button" class="btn btn-danger btn-xs" data-delete-service="${escapeHtml(s.id)}">Excluir</button>
                  </div>
                </div>
              </div>`
            )
            .join('')}
        </div>`
      )
      .join('');
  }

  const rows = [
    ['Estúdio', studio.name],
    ['Profissional', studio.owner],
    ['WhatsApp da Dona', studio.owner_whatsapp_number || 'Não configurado'],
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
  $('service-category').value = service ? normalizeServiceCategory(service.category) : state.serviceTab;
  $('service-subcategory').value = service ? service.subcategory || 'Geral' : 'Simples';
  $('service-duration').value = service ? service.duration_minutes : 60;
  $('service-price-type').value = service ? service.price_type || 'fixed' : 'fixed';
  $('service-price').value = service ? service.price_brl : 50;
  $('service-price-max').value = service && service.price_max_brl != null ? service.price_max_brl : '';
  $('service-requires-photo').checked = Boolean(service && service.requires_photo_quote);
  $('service-aliases').value = service && service.aliases ? service.aliases.join(', ') : '';
  updateServicePriceFieldUI();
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
  $('book-date').value = prefill.date || formatDateInput(new Date(Date.now() + 86400000));
  if (prefill.time) $('book-time').value = prefill.time;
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
  $('sidebar-close-btn')?.addEventListener('click', closeMobileSidebar);
  $('sidebar-backdrop').addEventListener('click', closeMobileSidebar);
  $('inbox-back-btn')?.addEventListener('click', closeMobileInboxThread);

  let touchStartX = 0;
  $('sidebar').addEventListener(
    'touchstart',
    (e) => {
      touchStartX = e.touches[0]?.clientX || 0;
    },
    { passive: true }
  );
  $('sidebar').addEventListener(
    'touchend',
    (e) => {
      const endX = e.changedTouches[0]?.clientX || 0;
      if (touchStartX - endX > 60) {
        closeMobileSidebar();
      }
    },
    { passive: true }
  );

  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape') return;
    closeMobileSidebar();
    document.querySelectorAll('.modal:not(.hidden)').forEach((modal) => closeModal(modal.id));
  });

  MOBILE_MQ.addEventListener('change', () => {
    if (!isMobileViewport()) {
      closeMobileSidebar();
    }
    updateViewHeader(state.view);
    if (state.view === 'agenda') {
      updateCalPeriodLabel();
    }
  });

  document.querySelectorAll('.nav-item, .mobile-tab').forEach((btn) => {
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
  $('new-service-btn').addEventListener('click', () => openServiceModal());
  $('edit-studio-btn').addEventListener('click', () => openStudioModal());

  const handleOverviewPeriodChange = async () => {
    const s = $('overview-start-date')?.value || '';
    const e = $('overview-end-date')?.value || '';
    if (!s || !e) return;
    if (e < s) {
      toast('A data final deve ser maior ou igual à data inicial.', true);
      return;
    }
    state.overviewStart = s;
    state.overviewEnd = e;
    try {
      await refreshOverviewForPeriod();
    } catch (err) {
      toast(err.message, true);
    }
  };
  $('overview-start-date')?.addEventListener('change', handleOverviewPeriodChange);
  $('overview-end-date')?.addEventListener('change', handleOverviewPeriodChange);
  $('overview-period-reset')?.addEventListener('click', async () => {
    state.overviewStart = '';
    state.overviewEnd = '';
    try {
      await refreshOverviewForPeriod();
    } catch (err) {
      toast(err.message, true);
    }
  });

  document.querySelectorAll('[data-weekday-mode]').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.weekdayMetric = btn.dataset.weekdayMode;
      renderOverviewAnalytics();
    });
  });

  $('overview-goal-select')?.addEventListener('change', async (e) => {
    const val = Number(e.target.value || 8000);
    if (!Number.isFinite(val) || val <= 0) return;
    if (state.overview?.analytics) {
      state.overview.analytics.monthly_goal_brl = val;
      renderOverviewAnalytics();
    }
    try {
      await api('/admin/overview/goal', {
        method: 'PATCH',
        body: JSON.stringify({ monthly_goal_brl: val }),
      });
      toast(`Meta atualizada para ${formatMoney(val)}.`);
    } catch (err) {
      toast(err.message, true);
    }
  });
  $('overview-install-btn')?.addEventListener('click', openInstallAppModal);
  $('sidebar-install-btn')?.addEventListener('click', openInstallAppModal);
  $('install-banner-dismiss')?.addEventListener('click', () => {
    localStorage.setItem(INSTALL_DISMISS_KEY, '1');
    updateInstallBannerVisibility();
  });

  window.addEventListener('beforeinstallprompt', (e) => {
    e.preventDefault();
    state.deferredInstallPrompt = e;
  });

  window.addEventListener('appinstalled', () => {
    state.deferredInstallPrompt = null;
    updateInstallBannerVisibility();
    closeModal('install-app-modal');
    toast('Magaby Beauty adicionado à tela inicial!');
  });

  $('install-native-btn')?.addEventListener('click', async () => {
    if (!state.deferredInstallPrompt) return;
    state.deferredInstallPrompt.prompt();
    const choice = await state.deferredInstallPrompt.userChoice;
    state.deferredInstallPrompt = null;
    $('install-native-btn').classList.add('hidden');
    if (choice?.outcome === 'accepted') {
      toast('Instalação iniciada!');
    }
  });

  $('install-copy-url-btn')?.addEventListener('click', () => {
    copyTextToClipboard(window.location.origin, 'Link do painel copiado! Abra no Safari para adicionar à Tela de Início.');
  });

  $('gcal-copy-sa-btn')?.addEventListener('click', () => {
    const email = $('gcal-sa-email')?.textContent?.trim();
    if (email) copyTextToClipboard(email, 'E-mail da conta de serviço copiado!');
  });

  $('gcal-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const calendarId = $('gcal-email-input').value.trim();
    if (!calendarId) {
      $('gcal-error').textContent = 'Informe o e-mail ou ID do Google Agenda.';
      $('gcal-error').classList.remove('hidden');
      return;
    }
    try {
      const res = await api('/admin/integrations/google-calendar', {
        method: 'PATCH',
        body: JSON.stringify({ calendar_id: calendarId }),
      });
      if (state.overview?.integrations) {
        state.overview.integrations.google_calendar_id = res.google_calendar_id;
        state.overview.integrations.google_calendar_mode = res.google_calendar_mode;
      }
      renderOverview();
      if (state.view === 'agenda') {
        await loadAgendaView();
      }
      closeModal('google-calendar-modal');
      toast('Google Agenda atualizado com sucesso!');
    } catch (err) {
      $('gcal-error').textContent = err.message;
      $('gcal-error').classList.remove('hidden');
    }
  });

  $('cal-prev-btn').addEventListener('click', () => {
    const a = state.calAnchorDate;
    if (state.calMode === 'day') state.calAnchorDate = addDays(a, -1);
    else if (state.calMode === 'month') state.calAnchorDate = new Date(a.getFullYear(), a.getMonth() - 1, 1);
    else state.calAnchorDate = addDays(a, -7);
    loadAgendaView().catch((e) => toast(e.message, true));
  });

  $('cal-next-btn').addEventListener('click', () => {
    const a = state.calAnchorDate;
    if (state.calMode === 'day') state.calAnchorDate = addDays(a, 1);
    else if (state.calMode === 'month') state.calAnchorDate = new Date(a.getFullYear(), a.getMonth() + 1, 1);
    else state.calAnchorDate = addDays(a, 7);
    loadAgendaView().catch((e) => toast(e.message, true));
  });

  $('cal-today-btn').addEventListener('click', () => {
    state.calAnchorDate = new Date();
    loadAgendaView().catch((e) => toast(e.message, true));
  });

  document.querySelectorAll('[data-cal-mode]').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.calMode = btn.dataset.calMode;
      loadAgendaView().catch((e) => toast(e.message, true));
    });
  });

  $('next-appt-toast').addEventListener('click', () => {
    const id = $('next-appt-toast').dataset.eventId;
    if (id) openEventDetailModal(id);
  });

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
    const closeEl = e.target.closest('[data-close-modal]');
    if (closeEl) {
      closeModal(closeEl.dataset.closeModal);
    }

    const editGcalBtn = e.target.closest('[data-edit-gcal]');
    if (editGcalBtn) {
      return openGoogleCalendarModal();
    }

    const calEventEl = e.target.closest('[data-cal-event-id]');
    if (calEventEl) {
      e.stopPropagation();
      return openEventDetailModal(calEventEl.dataset.calEventId);
    }

    const calJumpDay = e.target.closest('[data-cal-jump-day]');
    if (calJumpDay) {
      const [y, m, d] = calJumpDay.dataset.calJumpDay.split('-').map(Number);
      state.calAnchorDate = new Date(y, m - 1, d);
      state.calMode = 'day';
      return loadAgendaView().catch((err) => toast(err.message, true));
    }

    const calSlot = e.target.closest('[data-cal-slot-date]');
    if (calSlot) {
      return openBookModal({ date: calSlot.dataset.calSlotDate, time: calSlot.dataset.calSlotTime });
    }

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

    const serviceTabBtn = e.target.closest('[data-service-tab]');
    if (serviceTabBtn) {
      state.serviceTab = serviceTabBtn.dataset.serviceTab;
      renderServicesView();
      return;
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

  function clearSimAttachment() {
    state.simAttachment = null;
    $('sim-photo-input').value = '';
    $('sim-attachment-preview').classList.add('hidden');
    $('sim-attachment-img').removeAttribute('src');
  }

  $('sim-attach-btn').addEventListener('click', () => $('sim-photo-input').click());
  $('sim-attachment-clear').addEventListener('click', clearSimAttachment);

  $('sim-photo-input').addEventListener('change', (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    if (!file.type.startsWith('image/')) {
      toast('Selecione um arquivo de imagem.', true);
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      state.simAttachment = {
        dataUrl: String(reader.result || ''),
        mime: file.type || 'image/jpeg',
        name: file.name || 'foto.jpg',
      };
      $('sim-attachment-img').src = state.simAttachment.dataUrl;
      $('sim-attachment-name').textContent = state.simAttachment.name;
      $('sim-attachment-preview').classList.remove('hidden');
    };
    reader.readAsDataURL(file);
  });

  $('sim-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const input = $('sim-input');
    const message = input.value.trim();
    const attachment = state.simAttachment;
    const phone = $('sim-phone').value.trim() || '5511999990000';
    if (!message && !attachment) {
      toast('Digite uma mensagem ou anexe uma foto.', true);
      return;
    }

    const feed = $('sim-feed');
    const imgHtml = attachment ? `<img class="bubble-photo" src="${attachment.dataUrl}" alt="Foto enviada" />` : '';
    const txtHtml = message ? `<div>${escapeHtml(message)}</div>` : '';
    feed.insertAdjacentHTML('beforeend', `<div class="bubble bubble-user">${imgHtml}${txtHtml}</div>`);
    input.value = '';
    clearSimAttachment();
    feed.scrollTop = feed.scrollHeight;

    try {
      const payload = { phone, message, history: state.simHistory };
      if (attachment) {
        payload.image_base64 = attachment.dataUrl;
        payload.image_mime = attachment.mime;
      }
      const res = await api('/admin/simulate', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      const reply = res.reply || (res.handoff_triggered ? '[Transbordo humano acionado]' : 'Sem resposta da IA.');
      const histUser = attachment ? `[Foto enviada]${message ? `: ${message}` : ''}` : message;
      state.simHistory.push({ role: 'user', content: histUser });
      state.simHistory.push({ role: 'model', content: reply });
      const noteHtml = res.owner_forward_preview
        ? `<div class="bubble-sim-note">📸 ${escapeHtml(res.owner_forward_preview)}</div>`
        : '';
      feed.insertAdjacentHTML('beforeend', `<div class="bubble bubble-bot"><div>${escapeHtml(reply)}</div>${noteHtml}</div>`);
      feed.scrollTop = feed.scrollHeight;
    } catch (err) {
      toast(err.message, true);
    }
  });

  $('service-price-type').addEventListener('change', updateServicePriceFieldUI);

  $('service-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const aliases = $('service-aliases')
      .value.split(',')
      .map((s) => s.trim())
      .filter(Boolean);
    const priceType = $('service-price-type').value;
    const priceMaxRaw = $('service-price-max').value;
    const payload = {
      name: $('service-name').value.trim(),
      category: $('service-category').value.trim() || 'geral',
      subcategory: $('service-subcategory').value.trim() || 'Geral',
      duration_minutes: Number($('service-duration').value),
      price_brl: Number($('service-price').value),
      price_type: priceType,
      price_max_brl: priceType === 'range' && priceMaxRaw !== '' ? Number(priceMaxRaw) : null,
      requires_photo_quote: $('service-requires-photo').checked,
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
      state.serviceTab = normalizeServiceCategory(payload.category);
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
  state.calAnchorDate = new Date();
  state.calMode = isMobileViewport() ? 'day' : 'week';
  updateViewHeader(state.view);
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
