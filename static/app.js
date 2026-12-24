'use strict';

/* EXPIM dashboard: GET /api/dashboard, 5 KPI + 5 таблиц, формы поступлений и
   продаж с POST /api/purchases, /api/sales и автообновлением. */

const $ = (id) => document.getElementById(id);
const money = (v) => (Number(v) || 0).toLocaleString('ru-RU', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const qty = (v) => (Number(v) || 0).toLocaleString('ru-RU');
const pct = (v) => (Number(v) || 0).toFixed(2) + ' %';
const esc = (s) => String(s == null ? '' : s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const neg = (v) => ((Number(v) || 0) < 0 ? ' class="neg"' : '');
const today = () => new Date().toISOString().slice(0, 10);
const badge = (m) => { const k = String(m || '').toLowerCase(); return `<span class="badge ${k === 'ozon' ? 'ozon' : k === 'wb' ? 'wb' : 'plain'}">${esc(m || '—')}</span>`; };
const emptyRow = (cols, text) => `<tr><td colspan="${cols}" class="empty">${esc(text)}</td></tr>`;
const fill = (id, cols, html, emptyText) => { $(id).querySelector('tbody').innerHTML = html || emptyRow(cols, emptyText); };
const setKpi = (id, value, sub) => { const b = $(id); b.querySelector('.value').textContent = value; if (sub) b.querySelector('.sub').textContent = sub; };

function renderKpis(kpi, inventory) {
  const stockQty = inventory.reduce((sum, r) => sum + (Number(r.qty_left) || 0), 0);
  setKpi('kpi-revenue', money(kpi.revenue) + ' ₽');
  setKpi('kpi-profit', money(kpi.net_profit) + ' ₽', 'расходы: ' + money(kpi.expenses) + ' ₽');
  setKpi('kpi-margin', pct(kpi.margin_pct));
  setKpi('kpi-cogs', money(kpi.cogs_fifo) + ' ₽');
  setKpi('kpi-stock', qty(stockQty) + ' шт', 'стоимость: ' + money(kpi.stock_value) + ' ₽');
}

function renderProducts(rows) {
  fill('table-products', 6, rows.map((r) => `<tr><td>${esc(r.product_name)}</td><td>${qty(r.qty_sold)}</td>` +
    `<td>${money(r.revenue)}</td><td${neg(r.net_profit)}>${money(r.cogs_fifo)}</td><td${neg(r.net_profit)}>${money(r.net_profit)}</td>` +
    `<td${neg(r.margin_pct)}>${pct(r.margin_pct)}</td></tr>`).join(''), 'Нет продаж за выбранный период');
}

function renderMarketplaces(rows, sales) {
  const stats = {};
  sales.forEach((s) => { const st = (stats[s.marketplace] = stats[s.marketplace] || { orders: 0, qty: 0 }); st.orders++; st.qty += Number(s.qty) || 0; });
  fill('table-marketplaces', 8, rows.map((r) => { const st = stats[r.marketplace] || { orders: 0, qty: 0 };
    return `<tr><td>${badge(r.marketplace)}</td><td>${qty(st.orders)}</td><td>${qty(st.qty)}</td><td>${money(r.revenue)}</td>` +
      `<td title="Комиссия + логистика + реклама">${money(r.expenses)}</td><td>—</td><td>—</td><td${neg(r.net_profit)}>${money(r.net_profit)}</td></tr>`;
  }).join(''), 'Нет продаж за выбранный период');
}

function renderStock(rows) {
  fill('table-stock', 4, rows.map((r) => { const left = Number(r.qty_left) || 0, avg = left ? (Number(r.stock_value) || 0) / left : 0;
    return `<tr><td>${esc(r.product_name)}</td><td>${qty(left)}</td><td>${money(avg)}</td><td>${money(r.stock_value)}</td></tr>`;
  }).join(''), 'Остатков нет');
}

function renderSales(rows) {
  fill('table-sales', 8, rows.map((s) => {
    const batches = (s.fifo_batches || []).map((b) => `<b>${esc(b.date)}</b> — ${qty(b.qty)} шт × ${money(b.unit_cost)} ₽ = ` +
      `${money((Number(b.qty) || 0) * (Number(b.unit_cost) || 0))} ₽`).join('<br>') || 'партии не найдены — списание вне рамок поступлений';
    return `<tr class="fifo-parent" data-id="${s.id}"><td class="caret">${esc(s.sale_date)}</td><td>${badge(s.marketplace)}</td>` +
      `<td>${esc(s.product_name)}</td><td>${qty(s.qty)}</td><td>${money(s.unit_price)}</td><td>${money(s.revenue)}</td>` +
      `<td${neg(-1)}>${money(s.cogs_fifo)}</td><td${neg(s.profit)}>${money(s.profit)}</td></tr>` +
      `<tr class="fifo-row"><td colspan="8"><div class="fifo-box">Партии FIFO для продажи №${s.id}:<br>${batches}</div></td></tr>`;
  }).join(''), 'Продаж за выбранный период нет');
}

function renderPurchases(rows) {
  fill('table-purchases', 5, rows.map((p) => `<tr><td>${esc(p.purchase_date)}</td><td>${esc(p.product_name)}</td>` +
    `<td>${qty(p.qty)}</td><td>${money(p.unit_cost)}</td><td>${money(p.total_cost)}</td></tr>`).join(''), 'Поступлений за выбранный период нет');
}

function render(data) {
  const kpi = data.kpi || {}, inventory = data.inventory || [], sales = data.sales || [], period = data.period || {};
  renderKpis(kpi, inventory);
  renderProducts(data.by_product || []);
  renderMarketplaces(data.by_marketplace || [], sales);
  renderStock(inventory);
  renderSales(sales);
  renderPurchases(data.purchases || []);
  $('product-list').innerHTML = inventory.map((r) => `<option value="${esc(r.product_name)}"></option>`).join('');
  setKpi('kpi-revenue', money(kpi.revenue) + ' ₽', 'период: ' + (period.date_from || 'начала') + '…' + (period.date_to || 'сегодня'));
}

async function loadDashboard() {
  const query = new URLSearchParams();
  if ($('date-from').value.trim()) query.set('date_from', $('date-from').value.trim());
  if ($('date-to').value.trim()) query.set('date_to', $('date-to').value.trim());
  try {
    const response = await fetch('/api/dashboard?' + query.toString(), { headers: { Accept: 'application/json' } });
    if (!response.ok) throw new Error('HTTP ' + response.status);
    render(await response.json());
  } catch (error) {
    fill('table-sales', 8, '', 'Ошибка загрузки данных: ' + error.message);
  }
}

async function postJson(url, payload) {
  const response = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
  if (!response.ok) throw new Error('HTTP ' + response.status);
  return response.json();
}

const formValues = (form) => { const out = {}; new FormData(form).forEach((value, key) => { out[key] = value; }); return out; };
const setPanel = (id, open) => $(id).classList.toggle('open', open);
const closePanels = () => { setPanel('panel-purchase', false); setPanel('panel-sale', false); };
const closeDrawer = () => { $('drawer').classList.remove('open'); $('overlay').classList.remove('open'); };

function submitHandler(formId, panelId, url) {
  $(formId).addEventListener('submit', async (event) => {
    event.preventDefault();
    try {
      await postJson(url, formValues(event.target));
      event.target.reset();
      setPanel(panelId, false);
      await loadDashboard();
    } catch (error) { alert('Не удалось сохранить запись: ' + error.message); }
  });
}

function bindForms() {
  $('btn-open-purchase').addEventListener('click', () => { closePanels(); $('form-purchase').elements.purchase_date.value = today(); setPanel('panel-purchase', true); });
  $('btn-open-sale').addEventListener('click', () => { closePanels(); $('form-sale').elements.sale_date.value = today(); setPanel('panel-sale', true); });
  document.querySelectorAll('[data-close]').forEach((btn) => btn.addEventListener('click', () => setPanel(btn.dataset.close, false)));
  submitHandler('form-purchase', 'panel-purchase', '/api/purchases');
  submitHandler('form-sale', 'panel-sale', '/api/sales');
}

function bindFilters() {
  $('btn-apply').addEventListener('click', loadDashboard);
  $('btn-reset').addEventListener('click', () => { $('date-from').value = ''; $('date-to').value = ''; loadDashboard(); });
  $('btn-apply').addEventListener('dblclick', () => {
    $('drawer-date-from').value = $('date-from').value;
    $('drawer-date-to').value = $('date-to').value;
    $('drawer').classList.add('open');
    $('overlay').classList.add('open');
  });
  $('drawer-close').addEventListener('click', closeDrawer);
  $('overlay').addEventListener('click', closeDrawer);
  $('drawer-apply').addEventListener('click', () => {
    $('date-from').value = $('drawer-date-from').value;
    $('date-to').value = $('drawer-date-to').value;
    closeDrawer();
    loadDashboard();
  });
}

$('table-sales').addEventListener('click', (event) => {
  const row = event.target.closest('tr.fifo-parent');
  if (!row) return;
  const detail = row.nextElementSibling;
  row.classList.toggle('open');
  if (detail && detail.classList.contains('fifo-row')) detail.classList.toggle('open');
});

document.addEventListener('keydown', (event) => { if (event.key === 'Escape') { closePanels(); closeDrawer(); } });

bindForms();
bindFilters();
loadDashboard();
