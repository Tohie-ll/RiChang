(() => {
  'use strict';

  const POLL_MS = 8000;
  const TIER_KEY = 'richang.tier';
  const COLLAPSE_KEY = 'richang.dock.collapsed';
  const $ = (id) => document.getElementById(id);

  const state = {
    tier: localStorage.getItem(TIER_KEY) === 'pro' ? 'pro' : 'flash',
    collapsed: localStorage.getItem(COLLAPSE_KEY) === '1',
    keyFormOpen: false,
    loading: false,
    summary: null,
    balance: null,
    config: null,
  };

  // ---------- 格式化 ----------
  const fmtInt = (n) => Number(n || 0).toLocaleString('en-US');

  function fmtTokenCompact(n) {
    n = Number(n || 0);
    if (n < 10000) return fmtInt(n);
    if (n >= 1e8) return (n / 1e8).toFixed(2) + ' 亿';
    const wan = n / 1e4;
    return (wan >= 100 ? wan.toFixed(1) : wan.toFixed(2)) + ' 万';
  }

  function fmtCny(v, digits) {
    v = Number(v || 0);
    if (digits != null) return '¥' + v.toFixed(digits);
    if (v === 0) return '¥0.00';
    if (v >= 100) return '¥' + v.toFixed(2);
    if (v >= 1) return '¥' + v.toFixed(3);
    return '¥' + v.toFixed(4);
  }

  function share(part, total) {
    return total > 0 ? (part / total) * 100 : 0;
  }

  function fmtPct(x) {
    if (x <= 0) return '0%';
    return x >= 10 ? x.toFixed(1) + '%' : x.toFixed(2) + '%';
  }

  function fmtClock(iso) {
    const d = iso ? new Date(iso) : new Date();
    if (isNaN(d.getTime())) return '—';
    return d.toLocaleTimeString('zh-CN', { hour12: false });
  }

  function esc(s) {
    return String(s).replace(/[&<>"']/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
  }

  function currencySymbol(code) {
    return code === 'USD' ? '$' : code === 'CNY' ? '¥' : code + ' ';
  }

  // ---------- 网络 ----------
  async function getJSON(url) {
    const res = await fetch(url, { cache: 'no-store' });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  async function refresh(force) {
    if (state.loading) return;
    state.loading = true;
    const tier = state.tier;
    const refreshBtn = $('refresh-btn');
    if (force && refreshBtn) refreshBtn.disabled = true;
    try {
      const [summary, balance, config] = await Promise.all([
        getJSON(`/api/summary?tier=${encodeURIComponent(tier)}`),
        getJSON(`/api/balance${force ? '?force=1' : ''}`),
        getJSON('/api/config'),
      ]);
      if (tier !== state.tier) return;
      state.summary = summary;
      state.balance = balance;
      state.config = config;
      $('banner').hidden = true;
      renderSummary(summary);
      renderBalance(balance, config);
      renderMini();
    } catch (err) {
      const msg = err && err.message ? err.message : '无法连接本地服务';
      const banner = $('banner');
      banner.textContent = `无法获取数据：${msg}。请确认已运行 python server.py。`;
      banner.hidden = false;
      setBadge('error', '连接中断');
      $('dock-dot').dataset.state = 'error';
    } finally {
      state.loading = false;
      if (refreshBtn) refreshBtn.disabled = false;
    }
  }

  // ---------- 渲染：今日用量 ----------
  function tokenParts(s) {
    return [
      { name: '输入 · 缓存命中', short: '命中', color: 'var(--s1)', value: s.tokens.cache_hit, cost: s.cost.hit },
      { name: '输入 · 缓存未命中', short: '未命中', color: 'var(--s2)', value: s.tokens.cache_miss, cost: s.cost.miss },
      { name: '输出', short: '输出', color: 'var(--s3)', value: s.tokens.output, cost: s.cost.output },
    ];
  }

  function renderPeriod(p) {
    if (!p) return;
    const peak = !!p.is_peak;
    const stateName = peak ? 'warn' : 'ok';
    const nextLabel = peak ? '转空闲' : '转高峰';

    const chip = $('period-chip');
    chip.dataset.state = stateName;
    const chipText = p.next_change_label ? `${p.label} · ${p.next_change_label} ${nextLabel}` : p.label;
    $('period-chip-text').textContent = chipText;
    chip.title = `北京时间 ${p.beijing_time} · 周一至周五 9:00-12:00、14:00-18:00 为高峰时段，其余为空闲时段（空闲价为高峰价一半）`;

    const pill = $('cost-period-pill');
    pill.dataset.state = stateName;
    $('cost-period-text').textContent = p.label;

    const dockPeriod = $('dock-period');
    dockPeriod.dataset.state = stateName;
    $('dock-period-text').textContent = p.label;
  }

  function renderSummary(s) {
    const t = s.tokens;
    const c = s.cost;

    renderPeriod(s.period);
    $('date-chip').textContent = `${s.date} · 今日`;
    $('hero-total').textContent = fmtInt(t.total);
    $('hero-sub').textContent = `${s.requests} 次请求 · 输入 ${fmtTokenCompact(t.input)} · 输出 ${fmtTokenCompact(t.output)}`;
    setStat('stat-hit', t.cache_hit);
    setStat('stat-miss', t.cache_miss);
    setStat('stat-output', t.output);

    $('cost-total').textContent = fmtCny(c.total);
    $('cost-tier-pill').textContent = s.tier_label;
    $('cost-note').textContent = `按 ${s.tier_label}（${s.tier_version}）计费口径：缓存命中输入、未命中输入、输出分别计价，并按每次请求的北京时间区分高峰 / 空闲价。`;

    const parts = tokenParts(s).map((p) => ({ ...p, value: p.cost }));
    renderSegbar($('cost-segbar'), parts, c.total, true);
    renderLegend(parts, c.total);

    renderSegbar($('dock-segbar'), tokenParts(s), t.total, false);
    $('dock-date').textContent = s.date;
    $('dock-tokens').textContent = fmtTokenCompact(t.total);
    $('dock-tokens-sub').textContent = `输入 ${fmtTokenCompact(t.input)} · 输出 ${fmtTokenCompact(t.output)}`;
    $('dock-tier').textContent = s.tier_label;
    $('dock-cost').textContent = fmtCny(c.total);
    $('dock-cost-sub').textContent = `${s.requests} 次请求`;

    renderTables(s);
    renderPricingNote(s.pricing);
  }

  function setStat(elId, value) {
    $(elId).textContent = fmtTokenCompact(value);
    $(elId + '-sub').textContent = `${fmtInt(value)} tokens`;
  }

  function renderSegbar(el, parts, total, withTip) {
    el.innerHTML = '';
    const nonzero = parts.filter((p) => p.value > 0);
    if (!nonzero.length || total <= 0) {
      const empty = document.createElement('div');
      empty.className = 'segbar-empty';
      el.appendChild(empty);
      return;
    }
    for (const p of nonzero) {
      const seg = document.createElement('div');
      seg.className = 'segbar-seg';
      seg.style.setProperty('--c', p.color);
      seg.style.flexGrow = String(p.value);
      if (withTip) {
        seg.dataset.tip = `${p.name}\n${fmtCny(p.value)} · ${fmtPct(share(p.value, total))}`;
        seg.setAttribute('aria-label', seg.dataset.tip.replace('\n', '：'));
        seg.tabIndex = 0;
      }
      el.appendChild(seg);
    }
  }

  function renderLegend(parts, total) {
    const list = $('cost-legend');
    list.innerHTML = '';
    for (const p of parts) {
      const li = document.createElement('li');
      li.className = 'legend-row';
      li.dataset.tip = `${p.name}\n${fmtInt(p.value)} tokens · ${fmtCny(p.cost)}`;
      li.tabIndex = 0;

      const sw = document.createElement('span');
      sw.className = 'legend-swatch';
      sw.style.setProperty('--c', p.color);

      const name = document.createElement('span');
      name.className = 'legend-name';
      name.textContent = p.name;

      const val = document.createElement('span');
      val.className = 'legend-val';
      val.textContent = fmtCny(p.cost);

      const pct = document.createElement('span');
      pct.className = 'legend-pct';
      pct.textContent = fmtPct(share(p.cost, total));

      li.append(sw, name, val, pct);
      list.appendChild(li);
    }
  }

  function renderTables(s) {
    const modelBody = $('model-rows');
    if (!s.by_model.length) {
      modelBody.innerHTML = '<tr class="empty-row"><td colspan="6">今日暂无模型调用记录</td></tr>';
    } else {
      modelBody.innerHTML = s.by_model
        .map(
          (m) => `<tr>
            <td class="model-name">${esc(m.model)}</td>
            <td class="num">${fmtInt(m.requests)}</td>
            <td class="num">${fmtInt(m.tokens.cache_hit)}</td>
            <td class="num">${fmtInt(m.tokens.cache_miss)}</td>
            <td class="num">${fmtInt(m.tokens.output)}</td>
            <td class="num">${fmtCny(m.cost.total)}</td>
          </tr>`
        )
        .join('');
    }

    const projectBody = $('project-rows');
    if (!s.by_project.length) {
      projectBody.innerHTML = '<tr class="empty-row"><td colspan="4">今日暂无项目用量</td></tr>';
    } else {
      projectBody.innerHTML = s.by_project
        .map(
          (p) => `<tr>
            <td class="name">${esc(p.project)}</td>
            <td class="num">${fmtInt(p.requests)}</td>
            <td class="num">${fmtInt(p.tokens.total)}</td>
            <td class="num">${fmtCny(p.cost.total)}</td>
          </tr>`
        )
        .join('');
    }
  }

  function renderPricingNote(pricing) {
    $('pricing-date').textContent = pricing.fetched_at;
    const tiersText = Object.values(pricing.tiers)
      .map((t) => `${t.label}：缓存命中 ¥${t.offpeak.hit} / 未命中 ¥${t.offpeak.miss} / 输出 ¥${t.offpeak.output}（空闲价）`)
      .join('；');
    $('pricing-rules').textContent = `${tiersText}，每百万 tokens，高峰价为空闲价的 2 倍。${pricing.peak_rule}；中国法定节假日按空闲价计费未单独处理。`;
  }

  // ---------- 渲染：DeepSeek 余额 ----------
  function setBadge(stateName, text) {
    const badge = $('balance-badge');
    badge.dataset.state = stateName;
    $('balance-badge-text').textContent = text;
  }

  function pickMainBalance(infos) {
    return infos.find((i) => i.currency === 'CNY') || infos[0] || null;
  }

  function renderBalance(balance, config) {
    const pageForm = $('page-key-form');
    const actions = $('balance-actions');
    const dockForm = $('dock-key-form');
    const dockDot = $('dock-dot');
    const hint = config && config.key_hint ? config.key_hint : '';
    const keySource = config && config.source === 'env' ? '环境变量 DEEPSEEK_API_KEY' : hint ? `Key ${hint}` : '';

    if (!balance.configured) {
      setBadge('warn', '未配置 Key');
      dockDot.dataset.state = 'warn';
      $('balance-total').textContent = '—';
      $('balance-sub').textContent = '尚未连接 DeepSeek 余额接口，粘贴 API Key 后即可实时显示剩余余额。';
      $('balance-meta').textContent = '';
      $('page-key-label').textContent = '粘贴 DeepSeek API Key 以连接余额接口';
      pageForm.hidden = false;
      actions.hidden = true;
      dockForm.hidden = false;
      $('dock-balance').textContent = '—';
      $('dock-balance-sub').textContent = '未配置 API Key';
      return;
    }

    if (!balance.ok) {
      setBadge('error', '连接失败');
      dockDot.dataset.state = 'error';
      $('balance-total').textContent = '—';
      $('balance-sub').textContent = balance.error || '查询 DeepSeek 余额失败';
      $('balance-meta').textContent = keySource ? `当前凭据：${keySource}` : '';
      $('page-key-label').textContent = '更新 DeepSeek API Key 后重试';
      pageForm.hidden = !state.keyFormOpen;
      actions.hidden = false;
      setChangeKeyLabel(actions);
      dockForm.hidden = false;
      $('dock-balance').textContent = '—';
      $('dock-balance-sub').textContent = '连接失败';
      return;
    }

    const infos = balance.balance_infos || [];
    const main = pickMainBalance(infos);
    if (!main) {
      setBadge('error', '无余额数据');
      dockDot.dataset.state = 'error';
      $('balance-total').textContent = '—';
      $('balance-sub').textContent = 'DeepSeek 返回的 balance_infos 为空。';
      $('balance-meta').textContent = keySource ? `当前凭据：${keySource}` : '';
      pageForm.hidden = true;
      actions.hidden = false;
      setChangeKeyLabel(actions);
      dockForm.hidden = true;
      $('dock-balance').textContent = '—';
      $('dock-balance-sub').textContent = '无余额数据';
      return;
    }

    const sym = currencySymbol(main.currency);
    const total = Number(main.total_balance);
    const granted = Number(main.granted_balance);
    const topped = Number(main.topped_up_balance);
    const available = !!balance.is_available;

    setBadge(available ? 'ok' : 'error', available ? '已连接' : '余额不足');
    dockDot.dataset.state = available ? 'ok' : 'error';

    $('balance-total').textContent = sym + total.toFixed(2);
    $('balance-sub').textContent = available
      ? `赠送余额 ${sym}${granted.toFixed(2)} · 充值余额 ${sym}${topped.toFixed(2)}`
      : '账户当前没有可用余额，API 调用将失败。';

    const extras = infos
      .filter((i) => i !== main)
      .map((i) => `${i.currency} ${Number(i.total_balance).toFixed(2)}`)
      .join(' · ');
    $('balance-meta').textContent = `更新于 ${fmtClock(balance.fetched_at)}${extras ? ' · 其他币种 ' + extras : ''}${keySource ? ' · ' + keySource : ''}`;

    pageForm.hidden = !state.keyFormOpen;
    actions.hidden = false;
    setChangeKeyLabel(actions);
    dockForm.hidden = true;
    $('dock-balance').textContent = sym + total.toFixed(2);
    $('dock-balance-sub').textContent = `赠 ${sym}${granted.toFixed(2)} · 充 ${sym}${topped.toFixed(2)}`;
  }

  function setChangeKeyLabel(actions) {
    const btn = $('change-key-btn');
    btn.textContent = state.keyFormOpen ? '收起' : '更换 API Key';
    btn.dataset.open = state.keyFormOpen ? '1' : '0';
  }

  function renderMini() {
    const s = state.summary;
    const b = state.balance;
    const bits = [];
    if (s) bits.push(`今日 ${fmtTokenCompact(s.tokens.total)} tok · ${fmtCny(s.cost.total)}`);
    if (b && b.ok) {
      const main = pickMainBalance(b.balance_infos || []);
      if (main) bits.push(`余额 ${currencySymbol(main.currency)}${Number(main.total_balance).toFixed(2)}`);
    } else if (b && b.configured) {
      bits.push('余额查询失败');
    } else if (b) {
      bits.push('未配置 Key');
    }
    $('dock-mini').textContent = bits.join(' · ');
  }

  // ---------- API Key 表单 ----------
  function setMsg(el, text, isError) {
    el.textContent = text;
    el.classList.toggle('is-error', !!isError);
  }

  async function saveKey(key, msgEl, form) {
    key = (key || '').trim();
    if (!key) {
      setMsg(msgEl, '请输入 API Key', true);
      return;
    }
    setMsg(msgEl, '正在保存并连接…', false);
    try {
      const res = await fetch('/api/config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ api_key: key }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
      form.reset();
      state.keyFormOpen = false;
      setMsg(msgEl, `已保存 ${data.key_hint || ''}，正在查询余额…`, false);
      await refresh(true);
      if (state.balance && state.balance.ok) setMsg(msgEl, '', false);
      else if (state.balance && state.balance.error) setMsg(msgEl, `已保存，但${state.balance.error}`, true);
    } catch (err) {
      setMsg(msgEl, err.message || '保存失败', true);
    }
  }

  async function clearKey() {
    try {
      const res = await fetch('/api/config', { method: 'DELETE' });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      state.keyFormOpen = false;
      await refresh(true);
    } catch (err) {
      const banner = $('banner');
      banner.textContent = `清除 API Key 失败：${err.message || err}`;
      banner.hidden = false;
    }
  }

  // ---------- 交互绑定 ----------
  function applyTier() {
    document.querySelectorAll('.seg-btn').forEach((btn) => {
      const active = btn.dataset.tier === state.tier;
      btn.classList.toggle('is-active', active);
      btn.setAttribute('aria-pressed', active ? 'true' : 'false');
    });
  }

  function applyCollapsed() {
    const dock = $('dock');
    dock.dataset.collapsed = state.collapsed ? 'true' : 'false';
    $('dock-toggle').setAttribute('aria-expanded', state.collapsed ? 'false' : 'true');
  }

  function bindEvents() {
    document.querySelectorAll('.seg-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        if (state.tier === btn.dataset.tier) return;
        state.tier = btn.dataset.tier;
        localStorage.setItem(TIER_KEY, state.tier);
        applyTier();
        refresh(false);
      });
    });

    $('refresh-btn').addEventListener('click', () => refresh(true));

    $('dock-toggle').addEventListener('click', () => {
      state.collapsed = !state.collapsed;
      localStorage.setItem(COLLAPSE_KEY, state.collapsed ? '1' : '0');
      applyCollapsed();
    });

    $('page-key-form').addEventListener('submit', (e) => {
      e.preventDefault();
      saveKey($('page-key-input').value, $('page-key-msg'), e.currentTarget);
    });
    $('dock-key-form').addEventListener('submit', (e) => {
      e.preventDefault();
      saveKey($('dock-key-input').value, $('dock-key-msg'), e.currentTarget);
    });

    $('change-key-btn').addEventListener('click', () => {
      state.keyFormOpen = !state.keyFormOpen;
      if (state.balance) renderBalance(state.balance, state.config);
      if (state.keyFormOpen) $('page-key-input').focus();
    });
    $('clear-key-btn').addEventListener('click', clearKey);

    document.addEventListener('visibilitychange', () => {
      if (!document.hidden) refresh(false);
    });

    bindTooltip();
  }

  // ---------- 悬浮提示 ----------
  function bindTooltip() {
    const tip = $('tooltip');
    let active = null;

    const place = (x, y) => {
      const pad = 10;
      const r = tip.getBoundingClientRect();
      let left = x + 14;
      let top = y - r.height - 12;
      if (left + r.width + pad > window.innerWidth) left = window.innerWidth - r.width - pad;
      if (top < pad) top = y + 18;
      tip.style.left = Math.max(pad, left) + 'px';
      tip.style.top = Math.max(pad, top) + 'px';
    };
    const show = (target, x, y) => {
      active = target;
      tip.textContent = target.dataset.tip || '';
      tip.hidden = false;
      place(x, y);
    };
    const hide = () => {
      active = null;
      tip.hidden = true;
    };

    document.addEventListener('mouseover', (e) => {
      const target = e.target.closest && e.target.closest('[data-tip]');
      if (target) show(target, e.clientX, e.clientY);
    });
    document.addEventListener('mousemove', (e) => {
      if (active) place(e.clientX, e.clientY);
    });
    document.addEventListener('mouseout', (e) => {
      if (!active) return;
      const to = e.relatedTarget;
      if (!to || !active.contains(to)) hide();
    });
    document.addEventListener('focusin', (e) => {
      const target = e.target.closest && e.target.closest('[data-tip]');
      if (!target) return;
      const r = target.getBoundingClientRect();
      show(target, r.left + r.width / 2, r.top);
    });
    document.addEventListener('focusout', hide);
    window.addEventListener('scroll', hide, true);
  }

  // ---------- 启动 ----------
  applyTier();
  applyCollapsed();
  bindEvents();
  refresh(false);
  setInterval(() => {
    if (!document.hidden) refresh(false);
  }, POLL_MS);
})();
