/**
 * 智能记账 - 前端主逻辑
 * 仪表盘 / 记录CRUD / 批量图片识别 / 统计分析
 */

const API = '/api';
let currentMonth = new Date().toISOString().slice(0, 7);
let currentUserId = null;
let currentBookId = null;
let currentTimeRange = 'month';
let categories = {};
let uploadedFiles = [];
let recognitionResults = [];
let trendChart = null;
let categoryChart = null;

// ==================== 初始化 ====================
document.addEventListener('DOMContentLoaded', () => {
    document.getElementById('currentMonth').textContent = currentMonth;
    loadBooks().then(() => loadUsers()).catch(e => console.warn('初始化:', e));
    loadCategories().catch(e => console.warn('分类:', e));
    loadAnalytics().catch(e => console.warn('分析:', e));
    setupUpload();
    setupDragDrop();
    setupRecordListDelegation();
    detectLanAccess().catch(() => {});
});

// ==================== 页面切换 ====================
function switchPage(page) {
    document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
    document.querySelectorAll('.nav-item').forEach(n => n.classList.remove('active'));
    document.getElementById(`page-${page}`).classList.add('active');
    document.querySelector(`[data-page="${page}"]`).classList.add('active');

    if (page === 'analytics') loadAnalytics();
    if (page === 'records') loadRecords();
}

function switchTimeRange(range, el) {
    currentTimeRange = range;
    // 同步月份变量
    if (range === 'all') currentMonth = '';
    else currentMonth = new Date().toISOString().slice(0,7);
    document.querySelectorAll('.time-btn').forEach(b => b.classList.remove('active'));
    if (el) el.classList.add('active');
    updateMonthDisplay();
    loadAnalytics();
    loadRecords();
}

// ==================== 月份切换 ====================
function changeMonth(delta) {
    if (!currentMonth) { currentMonth = new Date().toISOString().slice(0,7); }
    const [y, m] = currentMonth.split('-').map(Number);
    const d = new Date(y, m - 1 + delta, 1);
    currentMonth = `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}`;
    currentTimeRange = 'month';
    updateMonthDisplay();
    updateTimeRangeButtons();
    loadAnalytics();
    loadRecords();
}

function showAllMonths() {
    currentMonth = '';
    currentTimeRange = 'all';
    updateMonthDisplay();
    updateTimeRangeButtons();
    loadAnalytics();
    loadRecords();
}

function resetToCurrentMonth() {
    currentMonth = new Date().toISOString().slice(0, 7);
    currentTimeRange = 'month';
    updateMonthDisplay();
    updateTimeRangeButtons();
    loadAnalytics();
    loadRecords();
}

function updateMonthDisplay() {
    const el = document.getElementById('currentMonth');
    if (el) el.textContent = currentMonth || '全部月份';
}

function updateTimeRangeButtons() {
    document.querySelectorAll('.time-btn').forEach(b => {
        b.classList.toggle('active', b.dataset.range === currentTimeRange);
    });
}

// ==================== Toast 通知 ====================
function formatDate(d) {
    if (!d) return '';
    const s = String(d);
    // 含时间：2026-08-11 09:39 → 08-11 09:39
    if (s.includes(' ')) {
        const [day, time] = s.split(' ');
        return day.slice(5) + ' ' + time.slice(0,5);
    }
    return s.slice(5);
}

function toast(msg, type = 'info') {
    const el = document.createElement('div');
    el.className = `toast ${type}`;
    el.textContent = msg;
    document.body.appendChild(el);
    setTimeout(() => { el.style.opacity = '0'; setTimeout(() => el.remove(), 300); }, 2500);
}

// ==================== 分类 ====================
async function loadCategories() {
    const res = await fetch(`${API}/categories`);
    categories = await res.json();
    renderCategoryFilter();
    renderCategoryGrid();
}

function renderCategoryFilter() {
    const sel = document.getElementById('filterCategory');
    sel.innerHTML = '<option value="">全部分类</option>';
    const all = [...(categories.expense||[]), ...(categories.income||[])];
    all.forEach(c => {
        const prefix = c.type === 'expense' ? '支出-' : '收入-';
        sel.innerHTML += `<option value="${c.name}">${prefix}${c.name}</option>`;
    });
}

function renderCategoryGrid() {
    const type = document.getElementById('recordType').value;
    const grid = document.getElementById('categoryGrid');
    const cats = categories[type] || [];
    grid.innerHTML = cats.map(c => `
        <div class="cat-item" data-cat="${c.name}" data-cat-id="${c.id}" onclick="selectCategory('${c.name}', this)"
             style="border-color: ${c.color}40">
            <button class="cat-del-btn" onclick="event.stopPropagation(); deleteCategory(${c.id}, '${c.name}')" title="删除分类">×</button>
            <div class="cat-icon">${c.icon}</div>
            <div>${c.name}</div>
        </div>
    `).join('') + `
        <div class="cat-item add-cat" onclick="openAddCategoryModal()">
            <div class="cat-icon">+</div>
            <div>添加</div>
        </div>`;
}

function selectCategory(name, el) {
    document.querySelectorAll('.cat-item').forEach(i => i.classList.remove('selected'));
    el.classList.add('selected');
    document.getElementById('recordCategory').value = name;
}

async function deleteCategory(catId, name) {
    if (!confirm(`确定要删除分类「${name}」吗？\n（已使用该分类的记录会保留原名）`)) return;
    try {
        const res = await fetch(`${API}/categories/${catId}`, { method: 'DELETE' });
        if (res.ok) {
            toast('分类已删除', 'success');
            await loadCategories();
            // 重新渲染当前打开的模态框分类
            const modal = document.getElementById('recordModal');
            if (modal.classList.contains('active')) renderCategoryGrid();
        } else {
            toast('删除失败', 'error');
        }
    } catch (e) {
        toast('删除失败: ' + e.message, 'error');
    }
}

function openAddCategoryModal() {
    const type = document.getElementById('recordType').value;
    const name = prompt('新分类名称:');
    if (!name) return;
    const icons = ['📋','🍔','🚗','🏠','🎮','🛒','🏥','📚','📱','💼','✈️','🎁','💰','💳','🎬','🍵'];
    const icon = icons[Math.floor(Math.random()*icons.length)];
    const colors = ['#ef4444','#f97316','#eab308','#22c55e','#3b82f6','#8b5cf6','#ec4899','#06b6d4'];
    const color = colors[Math.floor(Math.random()*colors.length)];
    fetch(`${API}/categories`, {
        method:'POST', headers:{'Content-Type':'application/json'},
        body: JSON.stringify({type, name, icon, color})
    }).then(r => r.json()).then(() => {
        loadCategories().then(() => renderCategoryGrid());
        toast('分类已添加', 'success');
    });
}

function toggleType(type) {
    document.getElementById('recordType').value = type;
    document.querySelectorAll('.type-btn').forEach(b => b.classList.remove('active'));
    document.querySelector(`.type-btn.${type}`).classList.add('active');
    renderCategoryGrid();
}

// ==================== 记录CRUD ====================
async function loadRecords() {
    const type = document.getElementById('filterType').value;
    const cat = document.getElementById('filterCategory').value;
    const search = document.getElementById('filterSearch').value;
    const sortBy = document.getElementById('sortBy')?.value || 'date_desc';
    
    let url = `${API}/records?month=${currentMonth}${_userParam()}`;
    if (type) url += `&type=${type}`;
    if (cat) url += `&category=${encodeURIComponent(cat)}`;
    if (search) url += `&search=${encodeURIComponent(search)}`;

    const res = await fetch(url);
    let records = await res.json();

    // 客户端排序
    records.sort((a, b) => {
        switch (sortBy) {
            case 'date_asc': return a.date.localeCompare(b.date);
            case 'date_desc': return b.date.localeCompare(a.date);
            case 'amount_asc': return a.amount - b.amount;
            case 'amount_desc': return b.amount - a.amount;
            case 'category': return a.category.localeCompare(b.category);
            default: return b.date.localeCompare(a.date);
        }
    });

    renderRecordList(records, 'allRecords');
    // 恢复全选状态
    document.getElementById('selectAllRecords').checked = false;
    updateBatchDeleteUI();
}

function renderRecordList(records, containerId) {
    const container = document.getElementById(containerId);
    if (records.length === 0) {
        container.innerHTML = `
            <div class="empty-state">
                <div class="empty-icon">📭</div>
                <p>暂无记录，开始添加你的第一笔收支吧</p>
            </div>`;
        // 重置全选和批量删除按钮
        const selectAll = document.getElementById('selectAllRecords');
        if (selectAll) selectAll.checked = false;
        updateBatchDeleteUI();
        return;
    }
    container.innerHTML = records.map(r => {
        const cat = findCategory(r.type, r.category);
        const userName = r.user_name || '';
        const userIcon = r.user_avatar || '';
        return `
        <div class="record-item" data-record-id="${r.id}">
            <input type="checkbox" class="record-select-cb" data-id="${r.id}">
            <div class="record-icon" style="background:${cat?.color||'#6366f1'}20">${cat?.icon||'📋'}</div>
            <div class="record-info">
                <div class="desc">${escHtml(r.description||'无描述')}${userName ? `<span class="record-user">${userIcon} ${escHtml(userName)}</span>` : ''}</div>
                <div class="meta">
                    <span>${r.category}</span>
                    <span>${formatDate(r.date)}</span>
                    <span class="record-source">${r.source}</span>
                </div>
            </div>
            <div class="record-amount ${r.type}">
                ${r.type==='expense'?'-':'+'}¥${r.amount.toFixed(2)}
            </div>
            <div class="record-actions">
                <button class="btn btn-sm btn-ghost btn-move-record" data-id="${r.id}" onclick="event.stopPropagation();" onfocus="showBookMovePopup(this, ${r.id}, ${r.book_id||0})">📚</button>
                <button class="btn btn-sm btn-ghost btn-edit-record" data-id="${r.id}">✏️</button>
                <button class="btn btn-sm btn-ghost btn-del-record" data-id="${r.id}" style="color:var(--danger)">🗑️</button>
            </div>
        </div>`;
    }).join('');

    updateBatchDeleteUI();
}

function findCategory(type, name) {
    const cats = categories[type] || [];
    return cats.find(c => c.name === name) || { name, icon: '📋', color: '#6366f1' };
}

function openRecordModal(record) {
    const modal = document.getElementById('recordModal');
    if (record) {
        document.getElementById('modalTitle').textContent = '编辑记录';
        document.getElementById('recordId').value = record.id;
        document.getElementById('recordAmount').value = record.amount;
        document.getElementById('recordDate').value = (record.date || '').replace(' ', 'T');
        document.getElementById('recordDesc').value = record.description || '';
        toggleType(record.type);
        setTimeout(() => {
            const catEl = document.querySelector(`.cat-item[data-cat="${record.category}"]`);
            if (catEl) selectCategory(record.category, catEl);
        }, 50);
    } else {
        document.getElementById('modalTitle').textContent = '添加记录';
        document.getElementById('recordId').value = '';
        document.getElementById('recordAmount').value = '';
        document.getElementById('recordDate').value = new Date().toISOString().slice(0,16);
        document.getElementById('recordDesc').value = '';
        document.getElementById('recordCategory').value = '其他';
        toggleType('expense');
    }
    modal.classList.add('active');
}

function closeRecordModal() {
    document.getElementById('recordModal').classList.remove('active');
}

// ==================== 记录列表事件委托 ====================
function setupRecordListDelegation() {
    document.body.addEventListener('click', function(e) {
        // 找到点击的记录行
        const item = e.target.closest('.record-item');
        if (!item) return;

        const recordId = item.dataset.recordId;
        if (!recordId) return;

        // 删除按钮
        if (e.target.closest('.btn-del-record')) {
            e.preventDefault();
            e.stopPropagation();
            deleteRecord(parseInt(recordId));
            return;
        }

        // 任何其他区域点击 → 编辑
        editRecord(parseInt(recordId));
    });
}

async function editRecord(id) {
    console.log('editRecord called with id:', id, typeof id);
    const res = await fetch(`${API}/records?month=${currentMonth}${_userParam()}`);
    const records = await res.json();
    console.log('records count:', records.length, 'first id:', records[0]?.id, typeof records[0]?.id);
    const record = records.find(r => String(r.id) === String(id));
    console.log('found record:', record?.id, record?.description);
    if (record) {
        openRecordModal(record);
    } else {
        toast('找不到该记录', 'error');
    }
}

async function saveRecord() {
    const id = document.getElementById('recordId').value;
    const data = {
        type: document.getElementById('recordType').value,
        amount: parseFloat(document.getElementById('recordAmount').value) || 0,
        category: document.getElementById('recordCategory').value,
        description: document.getElementById('recordDesc').value,
        date: (document.getElementById('recordDate').value || '').replace('T', ' '),
        user_id: currentUserId || null,
        book_id: currentBookId || null,
    };

    console.log('saveRecord:', {id, ...data});

    if (!data.amount || data.amount <= 0) {
        toast('请输入有效金额', 'error');
        return;
    }

    const url = id ? `${API}/records/${id}` : `${API}/records`;
    const method = id ? 'PUT' : 'POST';
    
    const res = await fetch(url, {
        method,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
    });
    
    if (res.ok) {
        toast(id ? '记录已更新' : '记录已添加', 'success');
        closeRecordModal();
        loadAnalytics();
        loadRecords();
    } else {
        const errText = await res.text();
        console.error('保存失败:', errText);
        toast('保存失败: ' + errText, 'error');
    }
}

async function deleteRecord(id) {
    if (!confirm('确定要删除这条记录吗？')) return;
    const res = await fetch(`${API}/records/${id}`, { method: 'DELETE' });
    if (res.ok) {
        toast('已删除', 'success');
        loadAnalytics();
        loadRecords();
    } else {
        toast('删除失败', 'error');
    }
}

// ==================== 仪表盘 ====================
async function loadAnalytics() {
    try {
    const effectiveRange = !currentMonth ? 'all' : 'month';
    const rangeParam = '&range=' + effectiveRange;
    const res = await fetch(`${API}/stats?month=${currentMonth}${_userParam()}${rangeParam}`);
    if (!res.ok) { toast('数据加载失败: '+res.status, 'error'); return; }
    const stats = await res.json();
    
    // 汇总卡片
    const summary = stats.summary || [];
    const incomeRow = summary.find(s => s.type === 'income');
    const expenseRow = summary.find(s => s.type === 'expense');
    const totalIncome = incomeRow?.total || 0;
    const totalExpense = expenseRow?.total || 0;
    const balance = totalIncome - totalExpense;
    const label = !currentMonth ? '全部' : currentMonth;
    const count = (incomeRow?.count||0) + (expenseRow?.count||0);

    document.getElementById('summaryCards').innerHTML = `
        <div class="summary-card">
            <div class="card-icon">💰</div>
            <div class="card-label">本月收入</div>
            <div class="card-value income">¥${totalIncome.toFixed(2)}</div>
        </div>
        <div class="summary-card">
            <div class="card-icon">💸</div>
            <div class="card-label">本月支出</div>
            <div class="card-value expense">¥${totalExpense.toFixed(2)}</div>
        </div>
        <div class="summary-card">
            <div class="card-icon">📊</div>
            <div class="card-label">本月结余</div>
            <div class="card-value balance">¥${balance.toFixed(2)}</div>
        </div>
        <div class="summary-card">
            <div class="card-icon">📝</div>
            <div class="card-label">记录笔数</div>
            <div class="card-value" style="color:#f1f5f9">${count}</div>
        </div>
    `;

    // 趋势图
    const trends = stats.trends || [];
    if (trendChart) trendChart.destroy();
    const trendCtx = document.getElementById('trendChart').getContext('2d');
    trendChart = new Chart(trendCtx, {
        type: 'line',
        data: {
            labels: trends.map(t => t.month.slice(5)),
            datasets: [
                {
                    label: '收入', data: trends.map(t => t.income),
                    borderColor: '#22c55e', backgroundColor: 'rgba(34,197,94,0.1)',
                    fill: true, tension: 0.4, pointRadius: 4, pointBackgroundColor: '#22c55e'
                },
                {
                    label: '支出', data: trends.map(t => t.expense),
                    borderColor: '#ef4444', backgroundColor: 'rgba(239,68,68,0.1)',
                    fill: true, tension: 0.4, pointRadius: 4, pointBackgroundColor: '#ef4444'
                }
            ]
        },
        options: {
            responsive: true, maintainAspectRatio: false,
            plugins: { legend: { labels: { color: '#94a3b8', padding: 20 } } },
            scales: {
                x: { ticks: { color: '#64748b' }, grid: { color: '#334155' } },
                y: { ticks: { color: '#64748b', callback: v => '¥'+v }, grid: { color: '#334155' } }
            }
        }
    });

    // 分类饼图
    const catStats = (stats.category_stats||[]).filter(c => c.type === 'expense');
    const colors = ['#ef4444','#f97316','#eab308','#22c55e','#3b82f6','#ec4899','#8b5cf6','#06b6d4','#f43f5e','#6366f1'];
    if (categoryChart) categoryChart.destroy();
    const catCtx = document.getElementById('categoryChart').getContext('2d');
    categoryChart = new Chart(catCtx, {
        type: 'doughnut',
        data: {
            labels: catStats.map(c => c.category),
            datasets: [{
                data: catStats.map(c => c.total),
                backgroundColor: catStats.map((_,i) => colors[i%colors.length]+'CC'),
                borderColor: '#1e293b', borderWidth: 2
            }]
        },
        options: {
            responsive: true, maintainAspectRatio: false,
            plugins: {
                legend: { position: 'right', labels: { color: '#94a3b8', padding: 12, font: { size: 12 } } }
            }
        }
    });

    // 分类排行条
    const expenseCats = (stats.category_stats||[]).filter(c => c.type === 'expense');
    const incomeCats = (stats.category_stats||[]).filter(c => c.type === 'income');
    const maxExpense = Math.max(...expenseCats.map(c => c.total), 1);
    const maxIncome = Math.max(...incomeCats.map(c => c.total), 1);
    const catColors = {
        '餐饮':'#ef4444','交通':'#f97316','购物':'#eab308','住房':'#22c55e',
        '娱乐':'#3b82f6','医疗':'#ec4899','教育':'#8b5cf6','通讯':'#06b6d4',
        '服饰':'#f43f5e','其他':'#6366f1','工资':'#22c55e','兼职':'#3b82f6',
        '理财':'#8b5cf6','红包':'#ef4444'
    };
    document.getElementById('statsGrid').innerHTML = `
        <div class="stats-box">
            <h3>📉 支出分类排行</h3>
            ${expenseCats.length ? expenseCats.map(c => {
                const pct = (c.total/maxExpense*100).toFixed(1);
                return '<div class="stat-bar"><span class="bar-label">'+c.category+'</span><div class="bar-track"><div class="bar-fill" style="width:'+pct+'%;background:'+(catColors[c.category]||'#6366f1')+'">'+c.count+'笔</div></div><span class="bar-amount">¥'+c.total.toFixed(2)+'</span></div>';
            }).join('') : '<div class="empty-state"><p>暂无数据</p></div>'}
        </div>
        <div class="stats-box">
            <h3>📈 收入分类排行</h3>
            ${incomeCats.length ? incomeCats.map(c => {
                const pct = (c.total/maxIncome*100).toFixed(1);
                return '<div class="stat-bar"><span class="bar-label">'+c.category+'</span><div class="bar-track"><div class="bar-fill" style="width:'+pct+'%;background:'+(catColors[c.category]||'#6366f1')+'">'+c.count+'笔</div></div><span class="bar-amount">¥'+c.total.toFixed(2)+'</span></div>';
            }).join('') : '<div class="empty-state"><p>暂无数据</p></div>'}
        </div>`;
    // 月度对比柱状图
    const oldChart = Chart.getChart('compareChart');
    if (oldChart) oldChart.destroy();
    const compareCtx = document.getElementById('compareChart').getContext('2d');
    new Chart(compareCtx, {
        type: 'bar',
        data: {
            labels: (stats.trends||[]).map(t => t.month.slice(5)),
            datasets: [
                { label: '收入', data: (stats.trends||[]).map(t => t.income), backgroundColor: '#22c55e80', borderColor: '#22c55e', borderWidth: 1 },
                { label: '支出', data: (stats.trends||[]).map(t => t.expense), backgroundColor: '#ef444480', borderColor: '#ef4444', borderWidth: 1 }
            ]
        },
        options: {
            responsive: true, maintainAspectRatio: false,
            plugins: { legend: { labels: { color: '#94a3b8' } } },
            scales: {
                x: { ticks: { color: '#64748b' }, grid: { color: '#334155' } },
                y: { ticks: { color: '#64748b', callback: v => '¥'+v }, grid: { color: '#334155' } }
            }
        }
    });
    } catch(e) { toast('分析加载错误: ' + e.message, 'error'); console.error(e); }
}

// ==================== 统计分析 ====================
async function _loadStatsLegacy() {
    const res = await fetch(`${API}/stats?month=${currentMonth}${_userParam()}`);
    const stats = await res.json();
    const catStats = stats.category_stats || [];
    
    const expenseCats = catStats.filter(c => c.type === 'expense');
    const incomeCats = catStats.filter(c => c.type === 'income');
    const maxExpense = Math.max(...expenseCats.map(c => c.total), 1);
    const maxIncome = Math.max(...incomeCats.map(c => c.total), 1);
    
    const catColors = {
        '餐饮':'#ef4444','交通':'#f97316','购物':'#eab308','住房':'#22c55e',
        '娱乐':'#3b82f6','医疗':'#ec4899','教育':'#8b5cf6','通讯':'#06b6d4',
        '服饰':'#f43f5e','其他':'#6366f1','工资':'#22c55e','兼职':'#3b82f6',
        '理财':'#8b5cf6','红包':'#ef4444'
    };

    document.getElementById('statsGrid').innerHTML = `
        <div class="stats-box">
            <h3>📉 支出分类排行</h3>
            ${expenseCats.length ? expenseCats.map(c => {
                const pct = (c.total/maxExpense*100).toFixed(1);
                return `<div class="stat-bar">
                    <span class="bar-label">${c.category}</span>
                    <div class="bar-track">
                        <div class="bar-fill" style="width:${pct}%;background:${catColors[c.category]||'#6366f1'}">
                            ${c.count}笔
                        </div>
                    </div>
                    <span class="bar-amount">¥${c.total.toFixed(2)}</span>
                </div>`;
            }).join('') : '<div class="empty-state"><p>暂无支出数据</p></div>'}
        </div>
        <div class="stats-box">
            <h3>📈 收入分类排行</h3>
            ${incomeCats.length ? incomeCats.map(c => {
                const pct = (c.total/maxIncome*100).toFixed(1);
                return `<div class="stat-bar">
                    <span class="bar-label">${c.category}</span>
                    <div class="bar-track">
                        <div class="bar-fill" style="width:${pct}%;background:${catColors[c.category]||'#6366f1'}">
                            ${c.count}笔
                        </div>
                    </div>
                    <span class="bar-amount">¥${c.total.toFixed(2)}</span>
                </div>`;
            }).join('') : '<div class="empty-state"><p>暂无收入数据</p></div>'}
        </div>
        <div class="stats-box full">
            <h3>📊 月度对比</h3>
            <canvas id="compareChart"></canvas>
        </div>
    `;

    // 月度对比图 - 先销毁旧图表
    const trends = stats.trends || [];
    const oldChart = Chart.getChart('compareChart');
    if (oldChart) oldChart.destroy();
    
    const ctx = document.getElementById('compareChart').getContext('2d');
    new Chart(ctx, {
        type: 'bar',
        data: {
            labels: trends.map(t => t.month.slice(5)),
            datasets: [
                {
                    label: '收入', data: trends.map(t => t.income),
                    backgroundColor: '#22c55e80', borderColor: '#22c55e', borderWidth: 1
                },
                {
                    label: '支出', data: trends.map(t => t.expense),
                    backgroundColor: '#ef444480', borderColor: '#ef4444', borderWidth: 1
                }
            ]
        },
        options: {
            responsive: true, maintainAspectRatio: false,
            plugins: { legend: { labels: { color: '#94a3b8' } } },
            scales: {
                x: { ticks: { color: '#64748b' }, grid: { color: '#334155' } },
                y: { ticks: { color: '#64748b', callback: v => '¥'+v }, grid: { color: '#334155' } }
            }
        }
    });
}

// ==================== 图片上传与识别 ====================
function setupUpload() {
    const input = document.getElementById('fileInput');
    input.addEventListener('change', () => handleFiles(input.files));
}

function setupDragDrop() {
    const zone = document.getElementById('dropZone');
    const area = document.getElementById('uploadArea');
    
    ['dragenter','dragover','dragleave','drop'].forEach(evt => {
        zone.addEventListener(evt, e => { e.preventDefault(); e.stopPropagation(); });
        area.addEventListener(evt, e => { e.preventDefault(); e.stopPropagation(); });
    });
    
    ['dragenter','dragover'].forEach(evt => {
        area.addEventListener(evt, () => area.classList.add('dragover'));
    });
    ['dragleave','drop'].forEach(evt => {
        area.addEventListener(evt, () => area.classList.remove('dragover'));
    });
    
    area.addEventListener('drop', e => {
        handleFiles(e.dataTransfer.files);
    });
}

function handleFiles(files) {
    if (!files || files.length === 0) return;
    
    const validTypes = ['image/png','image/jpeg','image/gif','image/bmp','image/webp'];
    const newFiles = Array.from(files).filter(f => {
        if (!validTypes.includes(f.type) && !f.name.match(/\.(png|jpg|jpeg|gif|bmp|webp)$/i)) {
            toast(`不支持的文件类型: ${f.name}`, 'error');
            return false;
        }
        return true;
    });

    if (uploadedFiles.length + newFiles.length > 20) {
        toast('单次最多上传20张图片', 'error');
        return;
    }

    uploadedFiles.push(...newFiles);
    renderPreviews();
}

function renderPreviews() {
    const grid = document.getElementById('previewGrid');
    grid.innerHTML = uploadedFiles.map((f, i) => {
        const url = URL.createObjectURL(f);
        return `<div class="preview-item">
            <img src="${url}" alt="${f.name}">
            <button class="remove-btn" onclick="removeFile(${i}, event)">✕</button>
        </div>`;
    }).join('');

    const actions = document.getElementById('uploadActions');
    const count = document.getElementById('uploadCount');
    if (uploadedFiles.length > 0) {
        actions.style.display = 'flex';
        count.textContent = uploadedFiles.length;
    } else {
        actions.style.display = 'none';
    }
}

function removeFile(index, event) {
    event.stopPropagation();
    URL.revokeObjectURL(document.querySelectorAll('.preview-item img')[index]?.src);
    uploadedFiles.splice(index, 1);
    renderPreviews();
}

function clearPreviews() {
    document.querySelectorAll('.preview-item img').forEach(img => URL.revokeObjectURL(img.src));
    uploadedFiles = [];
    renderPreviews();
    document.getElementById('recognitionResults').innerHTML = '';
    document.getElementById('recognitionProgress').style.display = 'none';
}

async function startRecognition() {
    if (uploadedFiles.length === 0) {
        toast('请先选择图片', 'error');
        return;
    }

    const progress = document.getElementById('recognitionProgress');
    const progressFill = document.getElementById('progressFill');
    const progressText = document.getElementById('progressText');
    progress.style.display = 'block';
    progressFill.style.width = '0%';
    progressText.textContent = '正在上传图片...';
    
    const formData = new FormData();
    uploadedFiles.forEach(f => formData.append('images', f));

    try {
        progressFill.style.width = '30%';
        progressText.textContent = '正在识别图片文字、颜色和图标...';
        
        const res = await fetch(`${API}/recognize`, { method: 'POST', body: formData });
        const data = await res.json();
        
        progressFill.style.width = '100%';
        const conflictCount = data.saved_records.filter(r => r.conflict_with).length;
        const newCount = data.recognized_count - conflictCount;
        progressText.textContent = `识别完成！${data.recognized_count} 条记录，${newCount} 条新记录，${conflictCount} 条疑似重复`;
        
        recognitionResults = data;
        renderRecognitionConfirm(data);
        
        setTimeout(() => { progress.style.display = 'none'; }, 3000);
    } catch (err) {
        progressText.textContent = '识别失败: ' + err.message;
        toast('识别失败，请重试', 'error');
    }
}

function renderRecognitionConfirm(data) {
    const container = document.getElementById('recognitionResults');
    const records = data.saved_records || [];

    if (records.length === 0) {
        container.innerHTML = `<div class="empty-state"><div class="empty-icon">📭</div><p>未识别到交易记录</p></div>`;
        return;
    }

    // 分类
    const newRecords = records.filter(r => !r.conflict_with && !r.internal_conflict);
    const dbConflicts = records.filter(r => r.conflict_with && !r.internal_conflict);
    const internalConflicts = records.filter(r => r.internal_conflict);

    // 批内重复按组聚拢
    const groups = {};
    internalConflicts.forEach(r => {
        const g = r.conflict_group;
        if (!groups[g]) groups[g] = [];
        groups[g].push(r);
    });

    const selectedCount = records.filter(r => r.selected).length;

    let html = `
    <div class="confirm-panel">
        <div class="confirm-header">
            <h3>📋 确认识别结果 — 共 ${records.length} 条</h3>
            <div class="confirm-stats">
                <span class="stat-new">🆕 ${newRecords.length} 条新记录</span>
                ${dbConflicts.length > 0 ? `<span class="stat-conflict">🗄️ ${dbConflicts.length} 条与已有重复</span>` : ''}
                ${internalConflicts.length > 0 ? `<span class="stat-internal">🔁 ${internalConflicts.length} 条批内重复(${Object.keys(groups).length}组)</span>` : ''}
            </div>
        </div>
        <div class="confirm-actions-top">
            <label class="check-all-label"><input type="checkbox" id="checkAllNew" onchange="toggleAllNew(this)" checked> 全选新记录</label>
            ${dbConflicts.length > 0 ? `<label class="check-all-label"><input type="checkbox" id="checkAllDbConflict" onchange="toggleAllDbConflict(this)"> 全选已有重复</label>` : ''}
            ${internalConflicts.length > 0 ? `<label class="check-all-label"><input type="checkbox" id="checkAllInternal" onchange="toggleAllInternal(this)"> 全选批内重复</label>` : ''}
        </div>
        <div class="confirm-list">`;

    let rowIdx = 0;
    // 保存重排后的有序列表，供 saveConfirmedRecords 索引
    const orderedRecords = [...newRecords, ...dbConflicts];
    Object.values(groups).forEach(groupItems => { orderedRecords.push(...groupItems); });
    window._orderedRecognitionRecords = orderedRecords;
    // 1) 新记录
    newRecords.forEach(r => { html += _buildConfirmRow(r, rowIdx++, 'new'); });
    // 2) DB冲突
    if (dbConflicts.length) {
        html += `<div class="group-divider"><span>🗄️ 与已有记录重复 — 默认不选</span></div>`;
        dbConflicts.forEach(r => { html += _buildConfirmRow(r, rowIdx++, 'db-conflict'); });
    }
    // 3) 批内重复(按组聚拢)
    if (Object.keys(groups).length) {
        html += `<div class="group-divider"><span>🔁 批内重复 — 每组已自动选1条</span></div>`;
        Object.values(groups).forEach(groupItems => {
            html += `<div class="conflict-group-block">`;
            html += `<div class="group-label">🔁 组${groupItems[0].conflict_group} · ${groupItems[0].conflict_group_total}条选1条 (已自动选: <span style="color:#a78bfa">${groupItems.find(g=>g.selected)?.description||'第一条'}</span>)</div>`;
            groupItems.forEach(r => { html += _buildConfirmRow(r, rowIdx++, 'internal'); });
            html += `</div>`;
        });
    }

    html += `
        </div>
        <div class="confirm-footer">
            <div class="confirm-footer-row">
                <span class="selected-count" id="confirmCount">已选 <strong>${selectedCount}</strong> / ${records.length} 条</span>
                <span class="book-bulk-wrap">
                    全部存入: <select id="bulkBook" onchange="applyBulkBook()"><option value="">加载中...</option></select>
                </span>
            </div>
            <div class="confirm-btns">
                <button class="btn btn-ghost" onclick="skipAllRecords()">全部跳过</button>
                <button class="btn btn-primary" onclick="saveConfirmedRecords()" id="btnSaveRecords">
                    💾 导入选中 (<span id="btnSaveCount">${selectedCount}</span>)
                </button>
            </div>
        </div>
    </div>`;

    container.innerHTML = html;
    _populateRowBookSelectors(currentBookId);
    container.scrollIntoView({ behavior: 'smooth' });
}

// 构建单条确认行
function _buildConfirmRow(r, idx, type) {
    const isDb = type === 'db-conflict';
    const isInternal = type === 'internal';
    let rowClass = 'confirm-row';
    if (isDb) rowClass += ' conflict';
    if (isInternal) rowClass += ' internal-conflict';
    if (type === 'new') rowClass += ' new';

    let cbClass = 'record-checkbox';
    if (isDb) cbClass += ' cb-conflict';
    if (isInternal) cbClass += ' cb-internal';
    if (type === 'new') cbClass += ' cb-new';

    const groupAttr = r.conflict_group ? ` data-group="${r.conflict_group}" data-group-total="${r.conflict_group_total}"` : '';

    return `
        <div class="${rowClass}">
            <input type="checkbox" class="${cbClass}"
                   data-idx="${idx}" ${r.selected ? 'checked' : ''} onchange="updateConfirmCount(); handleGroupSelect(this)" ${groupAttr}>
            <div class="confirm-icon">${r.type === 'income' ? '💰' : '💸'}</div>
            <div class="confirm-info">
                <div class="confirm-desc">${escHtml(r.description)} ${r.person ? '<span class="t-person">@'+escHtml(r.person)+'</span>' : ''}</div>
                <div class="confirm-meta">
                    <span class="confirm-cat">${r.category}</span>
                    <span>📅 ${r.date}</span>
                    ${r.conflict_group ? `<span class="group-tag">同组 ${r.conflict_group_total}选1</span>` : ''}
                </div>
            </div>
            <div class="confirm-amount ${r.type}">${r.type==='income'?'+':'-'}¥${r.amount.toFixed(2)}</div>
            <select class="row-book-select hide-until-populate" data-idx="${idx}">
                <option value="">加载中...</option>
            </select>
            ${isDb ? `<div class="conflict-badge db-conflict" title="与已有记录冲突">🗄️ 已有<div class="conflict-detail">已有: ¥${r.conflict_with.amount.toFixed(2)} [${r.conflict_with.category}] ${escHtml(r.conflict_with.description)}</div></div>` : ''}
            ${isInternal ? `<div class="conflict-badge internal-conflict" title="同批次相似记录">🔁 组${r.conflict_group}<div class="conflict-detail">同金额同日期，${r.conflict_group_total}条选1条</div></div>` : ''}
        </div>`;
}

function toggleAllNew(checkbox) {
    document.querySelectorAll('.cb-new').forEach(cb => { cb.checked = checkbox.checked; });
    updateConfirmCount();
}

function toggleAllDbConflict(checkbox) {
    document.querySelectorAll('.cb-conflict').forEach(cb => { cb.checked = checkbox.checked; });
    updateConfirmCount();
}

function toggleAllInternal(checkbox) {
    document.querySelectorAll('.cb-internal').forEach(cb => { cb.checked = checkbox.checked; });
    updateConfirmCount();
}

function updateConfirmCount() {
    const all = document.querySelectorAll('.record-checkbox');
    const checked = document.querySelectorAll('.record-checkbox:checked');
    document.getElementById('confirmCount').innerHTML = `已选 <strong>${checked.length}</strong> / ${all.length} 条`;
    document.getElementById('btnSaveCount').textContent = checked.length;
}

// 批内重复组内单选：同组只能选一个
function handleGroupSelect(checkbox) {
    const group = checkbox.dataset.group;
    if (!group) return;

    if (checkbox.checked) {
        // 取消同组其他项的勾选
        document.querySelectorAll(`.record-checkbox[data-group="${group}"]`).forEach(cb => {
            if (cb !== checkbox) cb.checked = false;
        });
    }
    updateConfirmCount();
}

async function saveConfirmedRecords() {
    const checkboxes = document.querySelectorAll('.record-checkbox');
    const records = window._orderedRecognitionRecords || recognitionResults.saved_records || [];
    const filename = recognitionResults.results?.[0]?.filename || '';

    const bookMap = _collectRowBookIds();
    const selected = [];
    checkboxes.forEach(cb => {
        const idx = parseInt(cb.dataset.idx);
        const r = records[idx];
        selected.push({
            ...r,
            selected: cb.checked,
            book_id: bookMap[idx] || null
        });
    });

    const toSave = selected.filter(r => r.selected).length;
    if (toSave === 0) {
        toast('请至少选择一条记录', 'info');
        return;
    }

    try {
        const res = await fetch(`${API}/recognize/save`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ records: selected, filename })
        });
        const result = await res.json();
        toast(result.message, 'success');

        // 清空识别结果和预览
        document.getElementById('recognitionResults').innerHTML = '';
        clearPreviews();
        loadAnalytics();
        loadRecords();
    } catch (err) {
        toast('保存失败: ' + err.message, 'error');
    }
}

function skipAllRecords() {
    document.getElementById('recognitionResults').innerHTML = '';
    clearPreviews();
    toast('已跳过全部识别结果', 'info');
}

// 填充每行的账本选择器 + 全局选择器
async function _populateRowBookSelectors(selectedId) {
    try {
        const res = await fetch(`${API}/books`);
        const books = await res.json();
        let opts = '<option value="">不指定</option>';
        (books||[]).forEach(b => {
            opts += `<option value="${b.id}" ${b.id === selectedId ? 'selected' : ''}>${b.icon} ${escHtml(b.name)}</option>`;
        });
        document.querySelectorAll('.row-book-select').forEach(sel => {
            sel.innerHTML = opts;
            sel.classList.remove('hide-until-populate');
        });
        // 也填充全局选择器
        const bulk = document.getElementById('bulkBook');
        if (bulk) {
            bulk.innerHTML = '<option value="">选择账本...</option>' + opts.replace('<option value="">不指定</option>', '');
        }
    } catch(e) { console.warn('row book selectors:', e); }
}

// 全局选择器 → 套用到所有行
function applyBulkBook() {
    const bulk = document.getElementById('bulkBook');
    if (!bulk || !bulk.value) return;
    document.querySelectorAll('.row-book-select').forEach(sel => {
        sel.value = bulk.value;
    });
    bulk.value = '';  // 重置，方便再次选择
}

// 从每行选择器收集 book_id
function _collectRowBookIds() {
    const map = {};
    document.querySelectorAll('.row-book-select').forEach(sel => {
        const idx = sel.dataset.idx;
        if (sel.value) map[idx] = parseInt(sel.value);
    });
    return map;
}

// ==================== 工具函数 ====================
function escHtml(str) {
    if (!str) return '';
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
}

// 点击模态框背景关闭
document.getElementById('recordModal').addEventListener('click', function(e) {
    if (e.target === this) closeRecordModal();
});
document.getElementById('batchConfirmModal').addEventListener('click', function(e) {
    if (e.target === this) closeBatchConfirm();
});

function closeBatchConfirm() {
    document.getElementById('batchConfirmModal').classList.remove('active');
}

function confirmBatchSave() {
    closeBatchConfirm();
    toast('批量保存成功', 'success');
    loadAnalytics();
    loadRecords();
}

// 键盘快捷键
document.addEventListener('keydown', e => {
    if (e.key === 'Escape') {
        closeRecordModal();
        closeBatchConfirm();
    }
    if (e.ctrlKey && e.key === 'n') {
        e.preventDefault();
        openRecordModal();
    }
});

// ==================== 局域网访问 ====================
async function detectLanAccess() {
    try {
        const res = await fetch(`${API}/lan-info`);
        const info = await res.json();
        const urlEl = document.getElementById('lanUrl');
        const statusEl = document.getElementById('lanStatus');
        
        const isLocal = window.location.hostname === 'localhost' || 
                        window.location.hostname === '127.0.0.1';

        if (isLocal) {
            urlEl.innerHTML = `<span class="lan-url-text">${info.url}</span>
                <button class="btn-copy-url" onclick="copyLanUrl('${info.url}')" title="复制链接">📋</button>`;
            statusEl.innerHTML = '🟢 手机同WiFi可访问';
        } else {
            urlEl.innerHTML = `<span class="lan-url-text">已连接</span>`;
            statusEl.innerHTML = '📱 手机端访问中';
        }
    } catch(e) {
        document.getElementById('lanUrl').textContent = '检测失败';
    }
}

function copyLanUrl(url) {
    navigator.clipboard.writeText(url).then(() => {
        toast('链接已复制！发送给手机或用手机浏览器打开', 'info');
    }).catch(() => {
        // fallback for older browsers
        const input = document.createElement('input');
        input.value = url;
        document.body.appendChild(input);
        input.select();
        document.execCommand('copy');
        document.body.removeChild(input);
        toast('链接已复制！', 'info');
    });
}

// ==================== 文档导入 ====================
let importData = null;

// 移动记录到其他账本
async function showBookMovePopup(btn, recordId, currentBookId) {
    // 移除已有弹窗
    document.querySelectorAll('.book-move-popup').forEach(p => p.remove());
    try {
        const res = await fetch(`${API}/books`);
        const books = await res.json();
        const popup = document.createElement('div');
        popup.className = 'book-move-popup';
        popup.innerHTML = (books||[]).map(b =>
            `<div class="book-move-item ${b.id===currentBookId?'current':''}" data-book="${b.id}">${b.icon} ${escHtml(b.name)}</div>`
        ).join('') + '<div class="book-move-item remove" data-book="">❌ 移除归属</div>';
        
        // 点击选项执行移动
        popup.addEventListener('click', async (e) => {
            const item = e.target.closest('.book-move-item');
            if (!item) return;
            const bookId = item.dataset.book;
            try {
                await fetch(`${API}/records/${recordId}/move`, {
                    method:'PUT', headers:{'Content-Type':'application/json'},
                    body:JSON.stringify({book_id: bookId||null})
                });
                popup.remove();
                loadRecords();
                loadAnalytics();
                toast('已移动', 'success');
            } catch(e) { toast('移动失败', 'error'); }
        });

        // 点击外部关闭
        const closeHandler = (e) => { if (!popup.contains(e.target) && e.target !== btn) { popup.remove(); document.removeEventListener('click', closeHandler); } };
        setTimeout(() => document.addEventListener('click', closeHandler), 10);

        btn.parentElement.appendChild(popup);
    } catch(e) {}
}

async function handleImportFile(input) {
    const file = input.files[0];
    if (!file) return;
    const formData = new FormData();
    formData.append('file', file);
    toast('正在解析文件...', 'info');
    try {
        const res = await fetch(`${API}/import`, { method: 'POST', body: formData });
        const data = await res.json();
        if (data.error) { toast(data.error, 'error'); return; }
        importData = data;
        renderImportConfirm(data);
    } catch (err) { toast('导入失败: ' + err.message, 'error'); }
    input.value = '';
}

function renderImportConfirm(data) {
    const container = document.getElementById('recognitionResults');
    const records = data.records || [];
    const errors = data.errors || [];
    if (records.length === 0 && errors.length === 0) {
        container.innerHTML = '<div class="empty-state"><div class="empty-icon">📭</div><p>文件中未找到有效数据</p></div>';
        return;
    }
    const conflictCount = records.filter(r => r.conflict_with).length;
    const newCount = records.length - conflictCount;
    let html = '<div class="confirm-panel"><div class="confirm-header"><h3>📥 导入预览 — 共 '+records.length+' 条</h3><div class="confirm-stats"><span class="stat-new">🆕 '+newCount+' 条新记录</span>'+ (conflictCount>0?'<span class="stat-conflict">🗄️ '+conflictCount+' 条与已有重复</span>':'') +'</div></div>';
    if (errors.length) html += '<div class="import-errors"><details><summary>⚠️ '+errors.length+' 条解析错误</summary>'+ errors.map(e=>'<div>'+escHtml(e)+'</div>').join('') +'</details></div>';
    html += '<div class="confirm-actions-top"><label class="check-all-label"><input type="checkbox" id="checkAllImport" onchange="toggleAllImport(this)" checked> 全选新记录</label></div><div class="confirm-list">';
    records.forEach((r, i) => {
        const isConflict = !!r.conflict_with;
        html += '<div class="confirm-row '+(isConflict?'conflict':'new')+'"><input type="checkbox" class="record-checkbox '+(isConflict?'cb-conflict':'cb-new')+'" data-idx="'+i+'" '+(r.selected?'checked':'')+' onchange="updateImportCount()"><div class="confirm-icon">'+(r.type==='income'?'💰':'💸')+'</div><div class="confirm-info"><div class="confirm-desc">'+escHtml(r.description||'无描述')+'</div><div class="confirm-meta"><span class="confirm-cat">'+(r.category||'其他')+'</span><span>📅 '+r.date+'</span></div></div><div class="confirm-amount '+r.type+'">'+(r.type==='income'?'+':'-')+'¥'+r.amount.toFixed(2)+'</div><select class="row-book-select hide-until-populate" data-idx="'+i+'"><option value="">加载中...</option></select>'+ (isConflict?'<div class="conflict-badge db-conflict" title="与已有记录冲突">🗄️ 已有<div class="conflict-detail">已有: ¥'+r.conflict_with.amount.toFixed(2)+' ['+r.conflict_with.category+'] '+escHtml(r.conflict_with.description)+'</div></div>':'') +'</div>';
    });
    html += '</div><div class="confirm-footer"><div class="confirm-footer-row"><span class="selected-count" id="importCount">已选 <strong>'+newCount+'</strong> / '+records.length+' 条</span><span class="book-bulk-wrap">全部存入: <select id="bulkBook" onchange="applyBulkBook()"><option value="">加载中...</option></select></span></div><div class="confirm-btns"><button class="btn btn-ghost" onclick="document.getElementById(\'recognitionResults\').innerHTML=\'\'">取消</button><button class="btn btn-primary" onclick="saveImportRecords()">💾 导入选中 (<span id="importBtnCount">'+newCount+'</span>)</button></div></div></div>';
    container.innerHTML = html;
    _populateRowBookSelectors(currentBookId);
    container.scrollIntoView({ behavior: 'smooth' });
}

function toggleAllImport(checkbox) {
    document.querySelectorAll('.cb-new').forEach(cb => { cb.checked = checkbox.checked; });
    updateImportCount();
}

function updateImportCount() {
    const all = document.querySelectorAll('.record-checkbox');
    const checked = document.querySelectorAll('.record-checkbox:checked');
    const cnt = document.getElementById('importCount');
    const btn = document.getElementById('importBtnCount');
    if (cnt) cnt.innerHTML = '已选 <strong>'+checked.length+'</strong> / '+all.length+' 条';
    if (btn) btn.textContent = checked.length;
}

async function saveImportRecords() {
    if (!importData) return;
    const bookMap = _collectRowBookIds();
    const checkboxes = document.querySelectorAll('.record-checkbox');
    const records = importData.records || [];
    const selected = [];
    checkboxes.forEach(cb => {
        const idx = parseInt(cb.dataset.idx);
        const r = records[idx];
        selected.push({ ...r, selected: cb.checked, book_id: bookMap[idx] || null });
    });
    if (selected.filter(r=>r.selected).length===0) { toast('请至少选择一条记录', 'info'); return; }
    try {
        const res = await fetch(`${API}/import/save`, { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({records:selected}) });
        const result = await res.json();
        toast(result.message, 'success');
        document.getElementById('recognitionResults').innerHTML = '';
        importData = null;
        loadAnalytics();
        loadRecords();
    } catch (err) { toast('保存失败: '+err.message, 'error'); }
}

// ==================== 数据备份 ====================
async function fixRecordTimes() {
    try {
        const res = await fetch(`${API}/records/fix-times`, { method:'POST' });
        const d = await res.json();
        toast(d.message, 'success');
        loadRecords();
        loadAnalytics();
    } catch(e) { toast('修复失败: ' + e.message, 'error'); }
}

async function manualBackup() {
    try {
        const res = await fetch(`${API}/backup`, { method:'POST' });
        const d = await res.json();
        toast(d.message, 'success');
    } catch(e) { toast('备份失败', 'error'); }
}

async function exportData() {
    try {
        const res = await fetch(`${API}/export`);
        const data = await res.json();
        const blob = new Blob([JSON.stringify(data, null, 2)], {type:'application/json'});
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `记账备份_${new Date().toISOString().slice(0,10)}.json`;
        a.click();
        URL.revokeObjectURL(url);
        toast('导出成功', 'success');
    } catch(e) { toast('导出失败', 'error'); }
}

async function importBackupData(input) {
    const file = input.files[0];
    if (!file) return;
    if (!confirm('导入将覆盖现有数据，确定继续？\n（导入前会自动备份）')) {
        input.value = '';
        return;
    }
    try {
        const text = await file.text();
        const data = JSON.parse(text);
        const res = await fetch(`${API}/import/full`, {
            method:'POST', headers:{'Content-Type':'application/json'},
            body: JSON.stringify(data)
        });
        const result = await res.json();
        if (result.error) { toast(result.error, 'error'); return; }
        toast(result.message, 'success');
        // 重新加载所有数据
        loadBooks();
        loadUsers();
        loadAnalytics();
        loadRecords();
    } catch(e) { toast('导入失败: ' + e.message, 'error'); }
    input.value = '';
}

// ==================== 用户管理 ====================
async function loadUsers() {
    try {
        const res = await fetch(`${API}/users`);
        const users = await res.json();
        renderUserSwitcher(users);
    } catch(e) { console.warn('loadUsers error:', e); }
}

function renderUserSwitcher(users) {
    const container = document.getElementById('userSwitcher');
    if (!container) return;
    let html = '<div class="user-list">';
    html += `<div class="user-item ${currentUserId === null ? 'active' : ''}" onclick="switchUser(null)">
        <span class="user-avatar">🌐</span><span class="user-name">全部</span></div>`;
    (users||[]).forEach(u => {
        html += `<div class="user-item ${currentUserId === u.id ? 'active' : ''}" onclick="switchUser(${u.id})">
            <span class="user-avatar">${u.avatar}</span><span class="user-name">${escHtml(u.name)}</span>
            <span class="item-actions">
                <button class="item-edit-btn" onclick="event.stopPropagation(); editUser(${u.id},'${escHtml(u.name)}')" title="编辑">✏️</button>
                <button class="item-del-btn" onclick="event.stopPropagation(); deleteUser(${u.id},'${escHtml(u.name)}')" title="删除">×</button>
            </span></div>`;
    });
    html += `<div class="user-item add-user" onclick="openUserModal()">
        <span class="user-avatar">+</span><span class="user-name">添加</span></div></div>`;
    container.innerHTML = html;
}

async function editUser(userId, oldName) {
    const name = prompt('编辑用户名:', oldName);
    if (!name) return;
    try {
        const res = await fetch(`${API}/users/${userId}`, {
            method:'PUT', headers:{'Content-Type':'application/json'},
            body:JSON.stringify({name})
        });
        if (res.ok) { loadUsers(); toast('用户已更新', 'success'); }
    } catch(e) { toast('更新失败', 'error'); }
}

async function deleteUser(userId, name) {
    if (!confirm(`确定删除用户「${name}」?\n记录不会被删除，但会失去归属。`)) return;
    try {
        const res = await fetch(`${API}/users/${userId}`, { method:'DELETE' });
        if (res.ok) {
            if (currentUserId === userId) currentUserId = null;
            loadUsers(); loadAnalytics(); loadRecords(); loadAnalytics();
            toast('用户已删除', 'success');
        }
    } catch(e) { toast('删除失败', 'error'); }
}

async function switchUser(userId) {
    currentUserId = userId;
    loadUsers();
    loadAnalytics();
    loadRecords();
    loadAnalytics();
}

function openUserModal() {
    const name = prompt('新用户名:');
    if (!name) return;
    const avatars = ['🙋','👧','👦','👨','👩','🧑','👴','👵','🐱','🐶','🌟','💎'];
    const avatar = avatars[Math.floor(Math.random()*avatars.length)];
    fetch(`${API}/users`, {
        method: 'POST',
        headers: {'Content-Type':'application/json'},
        body: JSON.stringify({name, avatar, color:'#6366f1'})
    }).then(r => r.json()).then(() => { loadUsers(); toast('用户已添加', 'success'); });
}

function _userParam() {
    let p = currentUserId ? '&user_id=' + currentUserId : '';
    if (currentBookId) p += '&book_id=' + currentBookId;
    return p;
}

// ==================== 账本管理 ====================
async function loadBooks() {
    try {
        const res = await fetch(`${API}/books`);
        const books = await res.json();
        renderBookSwitcher(books);
    } catch(e) { console.warn('loadBooks:', e); }
}

function renderBookSwitcher(books) {
    const container = document.getElementById('bookSwitcher');
    if (!container) return;
    let html = '<div class="user-list">';
    html += `<div class="user-item ${currentBookId === null ? 'active' : ''}" onclick="switchBook(null)">
        <span class="user-avatar">📚</span><span class="user-name">全部</span></div>`;
    (books||[]).forEach(b => {
        html += `<div class="user-item ${currentBookId === b.id ? 'active' : ''}" onclick="switchBook(${b.id})">
            <span class="user-avatar">${b.icon}</span><span class="user-name">${escHtml(b.name)}</span>
            <span class="item-actions">
                <button class="item-edit-btn" onclick="event.stopPropagation(); editBook(${b.id},'${escHtml(b.name)}')" title="编辑">✏️</button>
                <button class="item-del-btn" onclick="event.stopPropagation(); deleteBook(${b.id},'${escHtml(b.name)}')" title="删除">×</button>
            </span></div>`;
    });
    html += `<div class="user-item add-user" onclick="openBookModal()">
        <span class="user-avatar">+</span><span class="user-name">新建账本</span></div></div>`;
    container.innerHTML = html;
}

async function switchBook(bookId) {
    currentBookId = bookId;
    loadBooks();
    loadAnalytics();
    loadRecords();
    loadAnalytics();
}

function openBookModal() {
    const name = prompt('新账本名称:');
    if (!name) return;
    const icons = ['📒','✈️','🏠','🎓','💼','🎮','🍔','🏥','🚗','💳','🎁','📱'];
    const icon = icons[Math.floor(Math.random()*icons.length)];
    fetch(`${API}/books`, {
        method:'POST', headers:{'Content-Type':'application/json'},
        body:JSON.stringify({name, icon, color:'#6366f1'})
    }).then(r => r.json()).then(() => { loadBooks(); toast('账本已创建', 'success'); });
}

async function editBook(bookId, oldName) {
    const name = prompt('编辑账本名称:', oldName);
    if (!name) return;
    const icon = prompt('图标（Emoji，留空保持不变）:');
    if (icon === null) return; // 取消
    const colors = ['#6366f1','#22c55e','#f97316','#ef4444','#8b5cf6','#ec4899','#06b6d4'];
    const colorList = colors.join('/');
    const color = prompt(`颜色（${colorList}，留空保持不变）:`);
    if (color === null) return;
    
    const body = { name };
    if (icon) body.icon = icon;
    if (color) body.color = color;
    
    try {
        const res = await fetch(`${API}/books/${bookId}`, {
            method:'PUT', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)
        });
        if (res.ok) { loadBooks(); toast('账本已更新', 'success'); }
    } catch(e) { toast('更新失败', 'error'); }
}

async function deleteBook(bookId, name) {
    if (!confirm(`确定删除账本「${name}」?\n记录不会被删除，但会失去账本归属。`)) return;
    try {
        const res = await fetch(`${API}/books/${bookId}`, { method:'DELETE' });
        if (res.ok) {
            if (currentBookId === bookId) currentBookId = null;
            loadBooks(); loadAnalytics(); loadRecords(); loadAnalytics();
            toast('账本已删除', 'success');
        }
    } catch(e) { toast('删除失败', 'error'); }
}

// ==================== 批量删除 ====================
function toggleSelectAll() {
    const selectAll = document.getElementById('selectAllRecords');
    document.querySelectorAll('.record-select-cb').forEach(cb => {
        cb.checked = selectAll.checked;
    });
    updateBatchDeleteUI();
}

function updateBatchDeleteUI() {
    const checked = document.querySelectorAll('.record-select-cb:checked');
    const btn = document.getElementById('btnBatchDelete');
    const count = document.getElementById('batchDelCount');
    const selectAll = document.getElementById('selectAllRecords');
    
    if (btn) {
        btn.style.display = checked.length > 0 ? 'inline-flex' : 'none';
    }
    if (count) {
        count.textContent = checked.length;
    }
    // 更新全选状态
    if (selectAll) {
        const total = document.querySelectorAll('.record-select-cb');
        selectAll.checked = total.length > 0 && checked.length === total.length;
        selectAll.indeterminate = checked.length > 0 && checked.length < total.length;
    }
}

// Shift+点击范围选取
let lastCheckedIndex = -1;
document.body.addEventListener('click', function(e) {
    const cb = e.target.closest('.record-select-cb');
    if (!cb) return;

    const allCbs = Array.from(document.querySelectorAll('.record-select-cb'));
    const currentIdx = allCbs.indexOf(cb);

    if (e.shiftKey && lastCheckedIndex >= 0) {
        const start = Math.min(lastCheckedIndex, currentIdx);
        const end = Math.max(lastCheckedIndex, currentIdx);
        for (let i = start; i <= end; i++) {
            allCbs[i].checked = true;
        }
    }

    lastCheckedIndex = currentIdx;
    updateBatchDeleteUI();
});

async function batchDeleteRecords() {
    const checked = document.querySelectorAll('.record-select-cb:checked');
    if (checked.length === 0) return;
    
    if (!confirm(`确定要删除选中的 ${checked.length} 条记录吗？此操作不可恢复。`)) return;
    
    const ids = Array.from(checked).map(cb => parseInt(cb.dataset.id));
    
    try {
        const res = await fetch(`${API}/records/batch`, {
            method: 'DELETE',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ ids })
        });
        const result = await res.json();
        toast(result.message, 'success');
        loadAnalytics();
        loadRecords();
    } catch (err) {
        toast('批量删除失败', 'error');
    }
}
