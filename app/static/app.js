'use strict';

const $ = (selector, root = document) => root.querySelector(selector);
const esc = value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const icons = {
  dashboard: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
  recognize: '<path d="M8 4H4v4m12-4h4v4M4 16v4h4m12-4v4h-4"/><circle cx="12" cy="12" r="4"/>',
  cats: '<path d="M4 12V3l6 4h4l6-4v9c0 6-3 9-8 9s-8-3-8-9Z"/><path d="m9 13 .01 0M15 13h.01M10 17l2 1 2-1"/>',
  map: '<path d="m9 18-6 3V6l6-3 6 3 6-3v15l-6 3-6-3Zm0 0V3m6 18V6"/>',
  care: '<path d="M20 8c0 6-8 12-8 12S4 14 4 8a4 4 0 0 1 8-1 4 4 0 0 1 8 1Z"/><path d="M9 11h6m-3-3v6"/>',
  posts: '<path d="M21 11a8 8 0 0 1-8 8H7l-4 3v-7a8 8 0 0 1 8-12h2a8 8 0 0 1 8 8Z"/><path d="M8 10h8m-8 4h5"/>',
  adoptions: '<path d="m3 11 9-8 9 8M5 10v11h14V10M9 21v-7h6v7"/>',
  upload: '<path d="M12 16V3m-5 5 5-5 5 5M4 15v6h16v-6"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  pin: '<path d="M19 9c0 5-7 12-7 12S5 14 5 9a7 7 0 1 1 14 0Z"/><circle cx="12" cy="9" r="2"/>',
};
const icon = (name, extra = '') => `<svg ${extra} width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[name] || icons.cats}</svg>`;
const routes = [['dashboard','社区总览'],['recognize','拍照识猫'],['cats','猫咪图鉴'],['map','活动地图'],['care','TNR 治理'],['posts','喵友圈'],['adoptions','领养协作']];
const state = {route:'dashboard', cats:[], dashboard:{counts:{},tnr:[],alerts:[],community_stats:[]}, health:{}, sightings:[], posts:[], adoptions:[], recognition:null, catQuery:'', community:'', mapCat:'', category:''};
const sexLabels = {unknown:'性别未知',male:'公猫',female:'母猫'};
const healthLabels = {healthy:'状态良好',observe:'待观察',urgent:'需救助'};
const adoptionLabels = {available:'待领养',unavailable:'暂不开放',adopted:'已领养'};
const sourceLabels = {user:'用户上传',camera:'摄像头记录',device:'设备记录'};
const categoryLabels = {daily:'相遇日常',rescue:'救助线索',science:'科学养护'};
const statusLabels = {pending:'待审核',approved:'已通过',rejected:'未通过'};
const catById = id => state.cats.find(cat => String(cat.id) === String(id));
const empty = message => `<div class="empty">${esc(message)}</div>`;
const date = value => value ? new Date(value).toLocaleString('zh-CN', {month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'}) : '未记录时间';
const badge = (text, variant = '') => `<span class="badge ${variant}">${esc(text)}</span>`;
const safeImage = url => typeof url === 'string' && /^\/(?!\/)[a-zA-Z0-9_./%-]+$/.test(url) ? url : '';
const avatar = cat => `<div class="avatar">${safeImage(cat?.photo_url) ? `<img src="${esc(cat.photo_url)}" alt="${esc(cat.name)}的照片" loading="lazy">` : icon('cats')}</div>`;

async function api(path, options = {}) {
  const headers = {...options.headers};
  if (options.body && !(options.body instanceof FormData)) headers['Content-Type'] = 'application/json';
  let response;
  try { response = await fetch(path, {...options, headers}); }
  catch { throw new Error('无法连接本地服务，请确认服务已启动后刷新页面。'); }
  if (!response.ok) {
    let message = `请求失败（${response.status}）`;
    try {
      const data = await response.json();
      message = typeof data.detail === 'string' ? data.detail : Array.isArray(data.detail) ? data.detail.map(item => `${(item.loc || []).slice(1).join('.')}: ${item.msg}`).join('；') : data.message || message;
    } catch { /* Keep useful HTTP status for non-JSON errors. */ }
    throw new Error(message);
  }
  return response.status === 204 ? null : response.json();
}

function notify(message, error = false) {
  const notice = $('#notice');
  notice.textContent = message;
  notice.classList.toggle('error', error);
  notice.hidden = false;
  if (error) notice.scrollIntoView({behavior:'smooth',block:'nearest'});
}
function clearNotice() { $('#notice').hidden = true; }
function showModal(title, html) {
  $('#modal-title').textContent = title;
  $('#modal-content').innerHTML = html;
  if (!$('#modal').open) $('#modal').showModal();
}
function closeModal() { $('#modal').close(); }
function bindForm(id, handler) {
  const form = document.getElementById(id);
  if (!form) return;
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const button = form.querySelector('[type=submit]');
    const oldText = button.textContent;
    button.disabled = true;
    button.textContent = '正在保存…';
    form.querySelector('.inline-error')?.remove();
    try { await handler(new FormData(form), form); }
    catch (error) {
      const message = document.createElement('p');
      message.className = 'inline-error';
      message.setAttribute('role','alert');
      message.textContent = error.message;
      form.append(message);
    } finally { button.disabled = false; button.textContent = oldText; }
  });
}
const jsonOptions = (method, data) => ({method,body:JSON.stringify(data)});
const catOptions = (selected = '', cats = state.cats) => cats.map(cat => `<option value="${esc(cat.id)}" ${String(cat.id) === String(selected) ? 'selected' : ''}>${esc(cat.name)} · ${esc(cat.community || '未分社区')}</option>`).join('');

async function refresh() {
  const [cats,dashboard,health,sightings,posts,adoptions] = await Promise.all([
    api('/api/cats'),api('/api/dashboard'),api('/api/health'),api('/api/sightings'),api('/api/posts'),api('/api/adoptions'),
  ]);
  Object.assign(state,{cats,dashboard,health,sightings,posts,adoptions});
  const model = $('#model-badge');
  model.textContent = health.model_mode === 'deep' ? (health.model_ready ? 'YOLO11 + DenseNet' : '深度模型未就绪') : '轻量演示模式';
  model.title = health.model_message || '';
  model.className = `badge ${health.model_mode === 'deep' && health.model_ready ? '' : 'neutral'}`;
  render();
}

function render() {
  const found = routes.find(([key]) => key === state.route) || routes[0];
  state.route = found[0];
  $('#navigation').innerHTML = routes.map(([key,title]) => `<a href="#${key}" class="${state.route === key ? 'active' : ''}" ${state.route === key ? 'aria-current="page"' : ''}>${icon(key)}${title}</a>`).join('');
  $('#breadcrumb').textContent = found[1];
  const renderers = {dashboard:renderDashboard,recognize:renderRecognition,cats:renderCats,map:renderMap,care:renderCare,posts:renderPosts,adoptions:renderAdoptions};
  $('#main').innerHTML = renderers[state.route]();
  bindPage();
}

function heading(title, description, action = '') {
  return `<div class="page-heading"><div><h1>${title}</h1><p>${description}</p></div>${action}</div>`;
}
function renderDashboard() {
  const c = state.dashboard.counts || {};
  const stats = [['cats','在册猫咪',c.cats || 0,'每只猫，都有自己的数字档案'],['care','绝育覆盖',`${c.cats ? Math.round((c.neutered || 0) / c.cats * 100) : 0}%`,`${c.neutered || 0} 只猫咪已完成绝育`],['pin','相遇记录',c.sightings || 0,'照片与位置，连接日常足迹'],['adoptions','待审核领养',c.adoptions || 0,'线下核实后，迎接一个新家']];
  const tnr = (state.dashboard.tnr || []).slice(0,4);
  const recent = [...state.sightings].sort((a,b) => new Date(b.observed_at) - new Date(a.observed_at)).slice(0,4);
  const grids = state.dashboard.community_stats || [];
  const gridPanel = `<section class="panel" style="margin-top:22px"><div class="panel-head"><h2>社区网格治理概览</h2><span class="muted">共 ${grids.length} 个社区网格</span></div>${grids.length ? `<div class="table-wrap"><table><thead><tr><th>社区网格</th><th>在册猫咪</th><th>已绝育 / 待绝育</th><th>绝育覆盖率</th><th>待救助</th><th>目击记录</th></tr></thead><tbody>${grids.map(item => `<tr><td><strong>${esc(item.community)}</strong></td><td>${esc(item.total)} 只</td><td>${esc(item.neutered)} / ${esc(item.unneutered)}</td><td><div class="rate-cell"><span class="rate-bar"><i style="width:${Math.min(100,Math.max(0,Number(item.neuter_rate)||0))}%"></i></span><span>${esc(item.neuter_rate)}%</span></div></td><td>${item.urgent ? badge(`${item.urgent} 只待救助`,'danger') : badge('正常','neutral')}</td><td>${esc(item.sightings)} 次</td></tr>`).join('')}</tbody></table></div>` : empty('暂无社区网格统计数据。')}</section>`;
  return heading('每一次相遇，都值得被记住。','用一张照片连接猫咪档案，让社区关爱有迹可循。') +
    `<section class="hero"><div><span class="eyebrow">从识别，到持续关爱</span><h2>认出身边的它，<br>一起守护我们的社区。</h2><p>上传照片、核对猫咪身份、记录相遇地点。把零散的线索，变成可以协作的救助与照护行动。</p><a class="button" href="#recognize">${icon('recognize')}开始识猫</a></div><div class="hero-art">${icon('cats')}</div></section>` +
    `<div class="stat-grid">${stats.map(([glyph,label,value,detail]) => `<article class="stat-card"><div class="stat-label">${label}${icon(glyph)}</div><div class="stat-number">${esc(value)}</div><small>${esc(detail)}</small></article>`).join('')}</div>` +
    `<div class="columns"><section class="panel"><div class="panel-head"><h2>优先关注的猫咪</h2><a href="#care" class="muted">查看治理清单</a></div>${tnr.length ? tnr.map((cat,index) => `<div class="list-row"><div class="rank">${index+1}</div>${avatar(catById(cat.id))}<div class="grow"><h3>${esc(cat.name)}</h3><p>${esc(cat.community || '未分社区')} · ${esc((cat.reasons || []).join('、'))}</p></div>${badge(`优先分 ${cat.score}`,'warning')}</div>`).join('') : empty('当前没有待安排绝育的猫咪。')}</section><section class="panel"><div class="panel-head"><h2>最近的相遇</h2><a href="#map" class="muted">查看活动地图</a></div>${recent.length ? recent.map(item => `<div class="list-row">${avatar(catById(item.cat_id))}<div class="grow"><h3>${esc(catById(item.cat_id)?.name || item.cat_name || '未命名猫咪')}</h3><p>${esc(item.location || '未命名地点')}</p></div><small class="muted">${esc(date(item.observed_at))}</small></div>`).join('') : empty('还没有目击记录，试试拍照识猫。')}</section></div>` +
    gridPanel +
    `<div class="hint">${state.health.model_mode === 'deep' ? '当前运行于 YOLO11 + DenseNet121 深度识别模式，支持自动目标检测与个体特征检索。' : '当前运行于轻量离线检索模式（整图外观特征），不执行猫目标检测；可按 README 启用 YOLO11 + DenseNet121 深度模式。'}识别相似度仅供候选排序参考，保存目击前请人工核对身份。</div>`;
}

function catCard(cat) {
  const photo = safeImage(cat.photo_url);
  return `<article class="cat-card"><div class="cat-cover">${photo ? `<img src="${esc(photo)}" alt="${esc(cat.name)}的档案照片" loading="lazy">` : icon('cats','class="cat-symbol"')}<span class="badge cover-badge">${esc(adoptionLabels[cat.adoption_status] || '暂不开放')}</span></div><div class="cat-body"><div class="cat-title"><h3>${esc(cat.name)}</h3><small>#${esc(cat.id)}</small></div><div class="cat-meta">${esc(cat.community || '未分社区')} · ${esc(sexLabels[cat.sex] || '性别未知')} · ${esc(cat.color || '毛色待补充')}</div><div class="badge-row">${badge(cat.neutered ? '已绝育' : '待绝育',cat.neutered ? '' : 'warning')}${badge(cat.vaccinated ? '已接种' : '疫苗待补充','neutral')}${badge(healthLabels[cat.health] || '待观察',cat.health === 'urgent' ? 'danger' : cat.health === 'observe' ? 'warning' : '')}</div><p class="cat-desc">${esc(cat.description || '还没有介绍，来补充它的小故事吧。')}</p><div class="cat-actions"><button class="button secondary small" data-action="cat-detail" data-id="${esc(cat.id)}">查看档案</button><button class="button quiet small" data-action="cat-edit" data-id="${esc(cat.id)}">编辑信息</button></div></div></article>`;
}
function renderCats() {
  const communities = [...new Set(state.cats.map(cat => cat.community).filter(Boolean))];
  const query = state.catQuery.toLowerCase();
  const cats = state.cats.filter(cat => (!query || [cat.name,cat.color,cat.description,String(cat.id)].some(value => String(value || '').toLowerCase().includes(query))) && (!state.community || cat.community === state.community));
  return heading('猫咪图鉴','每一份数字档案，都是持续关爱的起点。',`<button class="button" data-action="cat-new">${icon('plus')}新建档案</button>`) +
    `<form id="cat-filter" class="toolbar" role="search"><input name="q" aria-label="搜索猫咪" placeholder="搜索名字、毛色或档案编号" value="${esc(state.catQuery)}"><select name="community" aria-label="筛选社区"><option value="">全部社区</option>${communities.map(name => `<option ${name === state.community ? 'selected' : ''}>${esc(name)}</option>`).join('')}</select><button class="button secondary" type="submit">筛选</button><span class="count">共 ${cats.length} 份猫咪档案</span></form>` +
    (cats.length ? `<div class="cat-grid">${cats.map(catCard).join('')}</div>` : empty('没有符合条件的猫咪，可修改筛选条件或新建档案。'));
}

function renderRecognition() {
  const r = state.recognition;
  const results = r?.results || [];
  const image = r && safeImage(r.image_url) ? `<div class="recognition-image"><img src="${esc(r.image_url)}" alt="本次上传的待识别照片"><svg viewBox="0 0 ${Number(r.width) || 100} ${Number(r.height) || 100}" aria-label="检测框">${results.map((result,index) => {const b = (result.bbox || []).map(Number); return b.length === 4 && b.every(Number.isFinite) ? `<rect x="${b[0]}" y="${b[1]}" width="${Math.max(0,b[2]-b[0])}" height="${Math.max(0,b[3]-b[1])}"/><text x="${b[0]+7}" y="${b[1]+25}">${index+1}</text>` : '';}).join('')}</svg></div>` : '';
  const resultMarkup = r ? `<div class="hint">${esc(r.message || '识别完成，请人工核对候选身份。')}</div>${image}${results.length ? results.map((result,index) => `<article class="result-card"><div class="result-head"><h3>目标 ${index+1}</h3>${badge(result.decision === 'matched' ? '找到相似档案' : result.decision === 'uncertain' ? '候选接近，请核对' : '暂未确定身份',result.decision === 'matched' ? '' : 'warning')}</div>${(result.candidates || []).length ? result.candidates.map(item => `<div class="candidate"><span>${esc(item.name || catById(item.cat_id)?.name || item.cat_id)}</span><span class="similarity">相似度 ${(Number(item.score)*100).toFixed(1)}%</span></div>`).join('') : '<p class="muted">暂时没有可比较的照片，请先给猫咪档案登记识别照片。</p>'}<button class="button secondary" data-action="confirm-sighting" data-index="${index}">核对身份并记录相遇</button></article>`).join('') : empty('这张图片中未检测到猫。请换一张更清楚、猫咪占比更大的照片。')}` : '';
  return heading('拍照识猫','上传一张相遇的照片，查找它的数字档案。') +
    `<div class="columns"><section class="panel"><form id="recognize-form"><div class="upload-box">${icon('upload')}<h3>选择一张猫咪照片</h3><p>支持 JPG、PNG、WebP。请尽量保留清晰的毛色、脸部和身体特征。</p><input name="file" type="file" accept="image/jpeg,image/png,image/webp" aria-label="选择待识别照片" required></div><div class="form-actions"><button class="button" type="submit">${icon('recognize')}开始识别</button></div></form><div id="recognition-results">${resultMarkup}</div></section><aside><section class="panel"><h2>从识别，到一条有用的线索</h2><ol class="step-list"><li><strong>上传照片</strong>深度模式会检测猫并提取 DenseNet 特征，轻量模式使用整图外观特征。</li><li><strong>人工核对身份</strong>结合名字、毛色和档案照片核对候选。没有对应猫咪时，先新建档案。</li><li><strong>记录时间与位置</strong>确认后保存目击记录，在活动地图中查看它的足迹。</li></ol><a class="button quiet" href="#cats">前往猫咪图鉴</a></section><div class="hint warning">${state.health.model_mode === 'deep' ? esc(state.health.model_message || '预训练模型没有针对本社区猫咪专门训练，相似毛色可能混淆。') : '当前为轻量演示模式，不判断图片是否为猫。请上传单只猫的裁剪照片；深度模式的安装步骤见 README。'}<br>相似度只是检索分数，不是识别准确率或身份概率。</div></aside></div>`;
}

function renderMap() {
  const all = state.sightings.filter(item => Number.isFinite(Number(item.latitude)) && Number.isFinite(Number(item.longitude)));
  const points = all.filter(item => !state.mapCat || String(item.cat_id) === String(state.mapCat));
  const colors = ['#1c806c','#b57a2e','#7563a8','#3b81ad','#bf6476','#697f3d'];
  const colorOf = id => colors[Math.max(0,state.cats.findIndex(cat => String(cat.id) === String(id))) % colors.length];
  let map = empty('还没有坐标记录。识别后记录相遇，或手动添加一条目击记录。');
  if (points.length) {
    let minLon = Math.min(...points.map(p => Number(p.longitude))), maxLon = Math.max(...points.map(p => Number(p.longitude)));
    let minLat = Math.min(...points.map(p => Number(p.latitude))), maxLat = Math.max(...points.map(p => Number(p.latitude)));
    const padLon = Math.max((maxLon-minLon)*.12,.0005), padLat = Math.max((maxLat-minLat)*.12,.0005);
    minLon-=padLon;maxLon+=padLon;minLat-=padLat;maxLat+=padLat;
    const xy = point => [75+(Number(point.longitude)-minLon)/(maxLon-minLon)*745,365-(Number(point.latitude)-minLat)/(maxLat-minLat)*315];
    const grid = Array.from({length:6},(_,i) => `<line x1="${75+i*149}" y1="50" x2="${75+i*149}" y2="365" stroke="#dde9e1"/><line x1="75" y1="${50+i*63}" x2="820" y2="${50+i*63}" stroke="#dde9e1"/><text x="${75+i*149}" y="390" text-anchor="middle" font-size="12" fill="#6b8175">${(minLon+(maxLon-minLon)*i/5).toFixed(4)}</text><text x="65" y="${369-i*63}" text-anchor="end" font-size="12" fill="#6b8175">${(minLat+(maxLat-minLat)*i/5).toFixed(4)}</text>`).join('');
    const lines = [...new Set(points.map(p => p.cat_id))].map(id => `<polyline points="${points.filter(p => p.cat_id === id).sort((a,b) => new Date(a.observed_at)-new Date(b.observed_at)).map(p => xy(p).join(',')).join(' ')}" fill="none" stroke="${colorOf(id)}" stroke-width="2" stroke-dasharray="5 4" opacity=".65"/>`).join('');
    const markers = points.map(point => {const [x,y] = xy(point); return `<circle class="map-marker" cx="${x}" cy="${y}" r="7" fill="${colorOf(point.cat_id)}" tabindex="0" role="button" data-action="map-point" data-id="${esc(point.id)}" aria-label="${esc(catById(point.cat_id)?.name || '猫咪')}，${esc(point.location)}，${esc(date(point.observed_at))}"><title>${esc(catById(point.cat_id)?.name || '猫咪')} · ${esc(point.location)}</title></circle>`;}).join('');
    map = `<div class="map-wrap"><svg viewBox="0 0 880 425" role="group" aria-label="猫咪目击经纬度分布与时间顺序连线"><text x="75" y="26" fill="#718477" font-size="12">纬度 / LATITUDE</text>${grid}${lines}${markers}<text x="820" y="416" text-anchor="end" fill="#718477" font-size="12">经度 / LONGITUDE</text></svg></div><div class="map-legend">${[...new Set(points.map(p => p.cat_id))].map(id => `<span><span class="legend-dot" style="background:${colorOf(id)}"></span>${esc(catById(id)?.name || id)}</span>`).join('')}</div><div id="map-details" class="map-details">点击一个位置点，查看相遇详情。</div>`;
  }
  return heading('活动地图','把不同时间的相遇连接起来，了解猫咪的活动范围。',`<button class="button" data-action="sighting-new">${icon('plus')}记录相遇</button>`) +
    `<section class="panel"><div class="toolbar"><label for="map-cat" style="margin:0">查看猫咪</label><select id="map-cat"><option value="">全部猫咪</option>${catOptions(state.mapCat)}</select><span class="count">${points.length} 条目击记录</span></div>${map}<p class="map-note">本图是离线经纬度示意图，无道路底图；连线仅表示记录的时间顺序，不代表实际行走路线。示例地点与数据均为虚构。</p></section>` +
    `<section class="panel"><h2>相遇记录</h2>${points.length ? `<div class="table-wrap"><table><thead><tr><th>猫咪</th><th>相遇地点</th><th>时间</th><th>来源</th></tr></thead><tbody>${[...points].sort((a,b) => new Date(b.observed_at)-new Date(a.observed_at)).slice(0,40).map(item => `<tr><td>${esc(catById(item.cat_id)?.name || item.cat_id)}</td><td>${esc(item.location)}<small>${Number(item.latitude).toFixed(5)}, ${Number(item.longitude).toFixed(5)}</small></td><td>${esc(date(item.observed_at))}</td><td>${esc(sourceLabels[item.source] || item.source)}</td></tr>`).join('')}</tbody></table></div>` : empty('暂无记录。')}</section>`;
}

function renderCare() {
  const tnr = state.dashboard.tnr || [];
  const alerts = state.dashboard.alerts || [];
  return heading('TNR 治理','把观察转化为行动，让绝育、接种和救助有序进行。',`<button class="button" data-action="care-new">${icon('plus')}登记照护记录</button>`) +
    `<div class="hint">TNR 指捕捉、绝育、放归。下方优先级由可解释规则生成，综合绝育状态、性别和记录信息，供志愿者安排线下行动；医疗处置需由专业人员评估。</div>` +
    `<section class="panel"><div class="panel-head"><h2>待绝育优先清单</h2><span class="muted">${tnr.length} 只猫咪待评估</span></div>${tnr.length ? `<div class="table-wrap"><table><thead><tr><th>猫咪 / 社区</th><th>优先分</th><th>排序依据</th><th>操作</th></tr></thead><tbody>${tnr.map(cat => `<tr><td><strong>${esc(cat.name)}</strong><small>${esc(cat.community)}</small></td><td><span class="score">${esc(cat.score)}</span></td><td>${esc((cat.reasons || []).join('；'))}</td><td><button class="button secondary small" data-action="care-new" data-id="${esc(cat.id)}">登记照护</button></td></tr>`).join('')}</tbody></table></div>` : empty('当前在册猫咪已完成绝育，或没有需要安排的记录。')}</section>` +
    `<div class="columns"><section class="panel"><h2>需要关注的线索</h2>${alerts.length ? alerts.map(alert => `<div class="list-row">${icon('care')}<div class="grow"><h3>${esc(typeof alert === 'string' ? alert : alert.title || alert.name || alert.cat_name || '待关注')}</h3><p>${esc(typeof alert === 'string' ? '' : alert.message || alert.reason || alert.description || '')}</p></div></div>`).join('') : empty('暂无异常提醒。仍建议持续观察与定期巡查。')}</section><section class="panel"><h2>照护记录如何更新档案</h2><ol class="step-list"><li><strong>完成绝育</strong>登记后更新绝育状态，并从待绝育清单中移出。</li><li><strong>完成接种</strong>保留接种备注，同步更新疫苗状态。</li><li><strong>记录救助</strong>写明发现的情况和已采取的措施，便于后续接手。</li></ol><p class="muted" style="font-size:.8rem;margin-bottom:0">报告可从页面右上角导出，包含当前统计和治理建议。</p></section></div>`;
}

function renderPosts() {
  const posts = state.posts.filter(post => !state.category || post.category === state.category);
  return heading('喵友圈','分享相遇的日常，也让需要帮助的线索被看见。',`<button class="button" data-action="post-new">${icon('plus')}发布动态</button>`) +
    `<div class="columns"><div><div class="toolbar"><select id="post-category" aria-label="筛选动态分类"><option value="">全部动态</option>${Object.entries(categoryLabels).map(([key,label]) => `<option value="${key}" ${state.category === key ? 'selected' : ''}>${label}</option>`).join('')}</select><span class="count">${posts.length} 条社区动态</span></div>${posts.length ? posts.map(post => `<article class="post-card"><div class="post-header"><span class="author-avatar">${esc((post.author || '志愿者').slice(0,1))}</span><div><h3>${esc(post.author || '志愿者')}</h3><small>${esc(date(post.created_at))}</small></div>${badge(categoryLabels[post.category] || post.category,post.category === 'rescue' ? 'warning' : 'neutral')}</div><p class="post-content">${esc(post.content)}</p>${post.cat_id ? `<span class="post-cat">相关猫咪 · ${esc(catById(post.cat_id)?.name || post.cat_id)}</span>` : ''}</article>`).join('') : empty('还没有这类动态，发布第一条相遇记录吧。')}</div><aside class="panel"><h2>让善意有效发生</h2><ol class="step-list"><li><strong>记录真实线索</strong>描述时间、地点和观察到的情况，便于志愿者跟进。</li><li><strong>科学照护</strong>保持环境整洁，合理投喂。遇到受伤猫咪，联系当地专业救助人员。</li><li><strong>共同保护隐私</strong>不公开个人住址、电话号码和敏感救助位置。</li></ol><div class="hint">社区内容保存在本地 SQLite 数据库中，便于社区志愿者协作记录与信息流转。</div></aside></div>`;
}

function renderAdoptions() {
  const available = state.cats.filter(cat => cat.adoption_status === 'available');
  return heading('领养协作','先认真了解，再给它一个稳定的家。',`<button class="button" data-action="adoption-new">${icon('plus')}提交领养申请</button>`) +
    `<div class="hint">领养申请会进入本地待审核清单。请由志愿者线下沟通并核实条件后再通过申请；通过后会更新猫咪的领养状态。</div>` +
    `<section class="panel"><div class="panel-head"><h2>等待一个家的猫咪</h2><span class="muted">${available.length} 只可申请</span></div>${available.length ? available.map(cat => `<div class="list-row">${avatar(cat)}<div class="grow"><h3>${esc(cat.name)}</h3><p>${esc(cat.community)} · ${esc(cat.description || cat.color)}</p></div><button class="button secondary small" data-action="adoption-new" data-id="${esc(cat.id)}">申请领养</button></div>`).join('') : empty('当前暂无开放领养的猫咪。可在猫咪档案中更新领养状态。')}</section>` +
    `<h2 class="section-label">申请与审核 · ${state.adoptions.length} 条记录</h2>${state.adoptions.length ? `<div class="adoption-grid">${state.adoptions.map(item => `<article class="adoption-card"><div class="card-head"><h3>${esc(item.applicant)} 申请领养 ${esc(catById(item.cat_id)?.name || item.cat_id)}</h3>${badge(statusLabels[item.status] || item.status,item.status === 'pending' ? 'warning' : item.status === 'rejected' ? 'neutral' : '')}</div><p>联系方式：${esc(item.contact)}</p><p>居住条件：${esc(item.home)}</p><p>养猫经验：${esc(item.experience || '未填写')}</p><small class="muted">${esc(date(item.created_at))}</small>${item.status === 'pending' ? `<div class="form-actions"><button class="button secondary small" data-action="adoption-review" data-id="${esc(item.id)}" data-status="approved">线下核实后通过</button><button class="button quiet small" data-action="adoption-review" data-id="${esc(item.id)}" data-status="rejected">暂不通过</button></div>` : ''}</article>`).join('')}</div>` : empty('还没有领养申请。提交后会显示在这里。')}`;
}

function openCatForm(cat = {}) {
  const editing = cat.id !== undefined;
  showModal(editing ? `编辑 ${cat.name} 的档案` : '新建猫咪档案', `<form id="cat-form"><div class="form-grid"><div class="field"><label for="cat-name">猫咪名字</label><input id="cat-name" name="name" required maxlength="50" value="${esc(cat.name)}" placeholder="例如：小橘"></div><div class="field"><label for="cat-community">所属社区</label><input id="cat-community" name="community" required maxlength="80" value="${esc(cat.community)}" placeholder="例如：春和社区"></div><div class="field"><label for="cat-sex">性别</label><select id="cat-sex" name="sex">${Object.entries(sexLabels).map(([key,label]) => `<option value="${key}" ${cat.sex === key ? 'selected' : ''}>${label}</option>`).join('')}</select></div><div class="field"><label for="cat-color">毛色</label><input id="cat-color" name="color" maxlength="60" value="${esc(cat.color)}" placeholder="例如：橘白"></div><div class="field"><label for="cat-health">健康观察</label><select id="cat-health" name="health">${Object.entries(healthLabels).map(([key,label]) => `<option value="${key}" ${cat.health === key ? 'selected' : ''}>${label}</option>`).join('')}</select></div><div class="field"><label for="cat-adoption">领养状态</label><select id="cat-adoption" name="adoption_status">${Object.entries(adoptionLabels).map(([key,label]) => `<option value="${key}" ${(cat.adoption_status || 'unavailable') === key ? 'selected' : ''}>${label}</option>`).join('')}</select></div><div class="field full"><label for="cat-description">猫咪介绍 <span class="optional">（选填）</span></label><textarea id="cat-description" name="description" maxlength="2000" placeholder="外貌特征、性格和注意事项">${esc(cat.description)}</textarea></div><div class="field"><label class="checkbox-row"><input name="neutered" type="checkbox" ${cat.neutered ? 'checked' : ''}>已完成绝育</label></div><div class="field"><label class="checkbox-row"><input name="vaccinated" type="checkbox" ${cat.vaccinated ? 'checked' : ''}>已接种疫苗</label></div></div><p class="muted" style="font-size:.8rem">保存后，点击“查看档案”上传识别登记照片。每只猫可登记多张不同角度照片。</p><div class="form-actions"><button type="button" class="button quiet" data-action="close-modal">取消</button><button type="submit" class="button">保存档案</button></div></form>`);
  bindForm('cat-form',async data => {
    const values = Object.fromEntries(data);
    values.neutered = data.has('neutered'); values.vaccinated = data.has('vaccinated');
    await api(editing ? `/api/cats/${encodeURIComponent(cat.id)}` : '/api/cats',jsonOptions(editing ? 'PATCH' : 'POST',values));
    closeModal(); await refresh(); notify(editing ? '猫咪档案已更新。' : '档案已创建。请查看档案并登记猫咪照片，以便参与识别。');
  });
}

async function openCatDetail(id) {
  const cat = await api(`/api/cats/${encodeURIComponent(id)}`);
  const sightings = [...(cat.sightings || [])].sort((a,b) => new Date(b.observed_at)-new Date(a.observed_at));
  const care = cat.care || [];
  const photos = cat.photos || [];
  const currentVersion = state.health.feature_version || '';
  const activePhotos = currentVersion ? photos.filter(p => p.feature_version === currentVersion) : photos;
  const otherPhotosCount = photos.length - activePhotos.length;
  const photoStrip = photos.length ? `<div class="photo-strip">${photos.map(item => {
    const src = safeImage(item.image_url);
    const active = !currentVersion || item.feature_version === currentVersion;
    return src ? `<figure class="photo-thumb ${active ? '' : 'inactive'}"><img src="${esc(src)}" alt="${esc(cat.name)}的参考照片" loading="lazy"><figcaption>${active ? '当前模式生效' : '其他模式历史图'}</figcaption></figure>` : '';
  }).join('')}</div>` : '';
  const photoSummary = `当前模式已登记 ${activePhotos.length} 张有效参考照${otherPhotosCount ? `（另有 ${otherPhotosCount} 张为其他识别模式登记的历史照片，不会参与当前检索）` : ''}。请上传这只猫清晰的单猫照片，多个角度有助于提升检索效果。`;
  showModal(`${cat.name} 的数字档案`, `<div class="detail-hero">${avatar(cat)}<div><h3>${esc(cat.name)} ${badge(`#${cat.id}`,'neutral')}</h3><p>${esc(cat.community)} · ${esc(sexLabels[cat.sex])} · ${esc(cat.color)}</p><div class="badge-row">${badge(cat.neutered ? '已绝育' : '待绝育',cat.neutered ? '' : 'warning')}${badge(healthLabels[cat.health],cat.health === 'urgent' ? 'danger' : 'neutral')}</div></div></div><p class="detail-description">${esc(cat.description || '暂无介绍。')}</p><form id="photo-form" class="upload-box"><h3>登记识别照片</h3><p>${esc(photoSummary)}</p>${photoStrip}<input type="file" name="file" accept="image/jpeg,image/png,image/webp" aria-label="猫咪登记照片" required><div class="form-actions"><button class="button secondary" type="submit">上传并登记</button></div></form><h3 style="margin-top:24px">照护与相遇记录</h3>${care.length ? `<div class="timeline">${care.map(item => `<div class="timeline-item"><strong>${esc({tnr:'绝育记录',vaccine:'接种记录',rescue:'救助记录'}[item.kind] || item.kind)}</strong><p>${esc(date(item.created_at))}</p><p>${esc(item.notes)}</p></div>`).join('')}</div><h3 style="margin-top:24px">目击记录</h3>` : ''}${sightings.length ? `<div class="timeline">${sightings.slice(0,12).map(item => `<div class="timeline-item"><strong>${esc(item.location)}</strong><p>${esc(date(item.observed_at))} · ${esc(sourceLabels[item.source] || item.source)}</p><p>${esc(item.notes || '')}</p></div>`).join('')}</div>` : empty('暂无目击记录。')}<div class="form-actions"><button type="button" class="button secondary" data-action="sighting-new" data-id="${esc(cat.id)}">记录相遇</button><button type="button" class="button quiet" data-action="close-modal">关闭</button></div>`);
  bindForm('photo-form',async data => {
    await api(`/api/cats/${encodeURIComponent(id)}/photos`,{method:'POST',body:data});
    closeModal(); await refresh(); notify('识别照片已登记，可到“拍照识猫”上传照片进行检索。');
  });
}

function openSightingForm(catId = '', resultIndex = null) {
  if (!state.cats.length) { notify('请先在猫咪图鉴中新建档案。',true); return; }
  const localTime = new Date(Date.now()-new Date().getTimezoneOffset()*60000).toISOString().slice(0,16);
  const suggested = resultIndex !== null ? state.recognition?.results[resultIndex]?.suggested_cat_id : catId;
  const imageUrl = resultIndex !== null ? state.recognition?.image_url : undefined;
  showModal(resultIndex !== null ? '核对身份并记录相遇' : '记录一次相遇', `<form id="sighting-form">${resultIndex !== null ? '<div class="hint warning">请核对档案后再确认。选择结果代表你已经人工确认该照片中的猫咪身份。</div>' : ''}<div class="form-grid"><div class="field full"><label for="sighting-cat">猫咪身份</label><select id="sighting-cat" name="cat_id" required><option value="">请选择并核对猫咪</option>${catOptions(suggested || '')}</select></div><div class="field"><label for="sighting-time">相遇时间</label><input id="sighting-time" name="observed_at" type="datetime-local" value="${localTime}" required></div><div class="field"><label for="sighting-source">记录来源</label><select id="sighting-source" name="source">${Object.entries(sourceLabels).map(([key,label]) => `<option value="${key}">${label}</option>`).join('')}</select></div><div class="field full"><label for="sighting-location">地点名称</label><input id="sighting-location" name="location" required maxlength="120" placeholder="例如：春和社区东侧花园"></div><div class="field"><label for="sighting-lat">纬度</label><input id="sighting-lat" name="latitude" type="number" step="any" min="-90" max="90" required placeholder="例如：31.2280"></div><div class="field"><label for="sighting-lon">经度</label><input id="sighting-lon" name="longitude" type="number" step="any" min="-180" max="180" required placeholder="例如：121.4050"></div><div class="field full"><label for="sighting-notes">观察备注 <span class="optional">（选填）</span></label><textarea id="sighting-notes" name="notes" maxlength="2000" placeholder="记录状态、同行猫咪或其他值得关注的细节"></textarea></div></div><div class="form-actions"><button class="button quiet" type="button" data-action="close-modal">取消</button><button class="button" type="submit">确认并保存相遇</button></div></form>`);
  bindForm('sighting-form',async data => {
    const values = Object.fromEntries(data);
    values.cat_id = Number(values.cat_id); values.latitude = Number(values.latitude); values.longitude = Number(values.longitude);
    values.observed_at = new Date(values.observed_at).toISOString();
    if (imageUrl) values.image_url = imageUrl;
    await api('/api/sightings',jsonOptions('POST',values));
    closeModal(); await refresh(); notify('相遇记录已保存，可在活动地图中查看。');
  });
}

function openCareForm(id = '') {
  if (!state.cats.length) { notify('请先创建猫咪档案。',true); return; }
  showModal('登记照护记录',`<form id="care-form"><div class="field"><label for="care-cat">猫咪</label><select id="care-cat" name="cat_id" required><option value="">选择猫咪</option>${catOptions(id)}</select></div><div class="field"><label for="care-kind">照护类型</label><select id="care-kind" name="kind"><option value="tnr">已完成绝育</option><option value="vaccine">已完成疫苗接种</option><option value="rescue">救助跟进</option></select></div><div class="field"><label for="care-notes">照护记录</label><textarea id="care-notes" name="notes" required maxlength="2000" placeholder="记录已完成的照护措施、日期和后续注意事项"></textarea></div><div class="hint">请只登记实际完成的操作。绝育和接种登记会同步更新猫咪档案。</div><div class="form-actions"><button class="button quiet" type="button" data-action="close-modal">取消</button><button class="button" type="submit">保存照护记录</button></div></form>`);
  bindForm('care-form',async data => {
    await api(`/api/cats/${encodeURIComponent(data.get('cat_id'))}/care`,jsonOptions('POST',{kind:data.get('kind'),notes:data.get('notes')}));
    closeModal(); await refresh(); notify('照护记录已保存，相关猫咪档案与治理清单已更新。');
  });
}

function openPostForm() {
  showModal('发布一条社区动态',`<form id="post-form"><div class="form-grid"><div class="field"><label for="post-author">发布者昵称</label><input id="post-author" name="author" required maxlength="50" placeholder="例如：社区志愿者"></div><div class="field"><label for="post-kind">动态类型</label><select id="post-kind" name="category">${Object.entries(categoryLabels).map(([key,label]) => `<option value="${key}">${label}</option>`).join('')}</select></div><div class="field full"><label for="post-cat">相关猫咪 <span class="optional">（选填）</span></label><select id="post-cat" name="cat_id"><option value="">不关联猫咪</option>${catOptions()}</select></div><div class="field full"><label for="post-content">分享内容</label><textarea id="post-content" name="content" required maxlength="3000" rows="6" placeholder="分享相遇的故事、救助线索或科学照护知识"></textarea></div></div><div class="form-actions"><button class="button quiet" type="button" data-action="close-modal">取消</button><button class="button" type="submit">发布动态</button></div></form>`);
  bindForm('post-form',async data => {
    const values = Object.fromEntries(data); values.cat_id = values.cat_id ? Number(values.cat_id) : null;
    await api('/api/posts',jsonOptions('POST',values)); closeModal(); await refresh(); notify('动态已发布到本地喵友圈。');
  });
}

function openAdoptionForm(id = '') {
  const cats = state.cats.filter(cat => cat.adoption_status === 'available');
  if (!cats.length) { notify('当前没有开放领养的猫咪。请先在档案中设置领养状态。',true); return; }
  showModal('提交领养申请',`<form id="adoption-form"><div class="field"><label for="adopt-cat">希望领养的猫咪</label><select id="adopt-cat" name="cat_id" required><option value="">请选择猫咪</option>${catOptions(id,cats)}</select></div><div class="form-grid"><div class="field"><label for="adopt-name">申请人</label><input id="adopt-name" name="applicant" required maxlength="60" placeholder="称呼或姓名"></div><div class="field"><label for="adopt-contact">联系方式</label><input id="adopt-contact" name="contact" required maxlength="120" placeholder="电话或邮箱"></div><div class="field full"><label for="adopt-home">居住条件</label><textarea id="adopt-home" name="home" required maxlength="2000" placeholder="住房稳定性、家庭成员意见、封窗条件等"></textarea></div><div class="field full"><label for="adopt-experience">养猫经验 <span class="optional">（选填）</span></label><textarea id="adopt-experience" name="experience" maxlength="2000" placeholder="养护经验、已有宠物、可投入的时间等"></textarea></div></div><label class="checkbox-row"><input type="checkbox" name="commitment" required>我愿意负责照护、不随意弃养，并配合志愿者回访。</label><div class="form-actions"><button class="button quiet" type="button" data-action="close-modal">取消</button><button class="button" type="submit">提交申请</button></div></form>`);
  bindForm('adoption-form',async data => {
    const values = Object.fromEntries(data);values.cat_id = Number(values.cat_id);values.commitment = data.has('commitment');
    await api('/api/adoptions',jsonOptions('POST',values)); closeModal(); await refresh(); notify('领养申请已提交，等待志愿者线下核实与审核。');
  });
}

function reviewAdoption(id,status) {
  const item = state.adoptions.find(item => String(item.id) === String(id));
  if (!item) return;
  showModal(status === 'approved' ? '确认通过领养申请' : '确认暂不通过申请',`<form id="review-form"><p>${esc(item.applicant)} 申请领养 ${esc(catById(item.cat_id)?.name || item.cat_id)}。</p><div class="hint">${status === 'approved' ? '请确认已完成线下沟通与条件核实。通过后将更新猫咪为“已领养”。' : '该申请将标记为未通过。请在线下向申请人说明原因。'}</div><div class="form-actions"><button type="button" class="button quiet" data-action="close-modal">返回</button><button type="submit" class="button">${status === 'approved' ? '确认已核实，通过申请' : '确认暂不通过'}</button></div></form>`);
  bindForm('review-form',async () => {
    await api(`/api/adoptions/${encodeURIComponent(id)}`,jsonOptions('PATCH',{status}));closeModal();await refresh();notify('领养申请状态已更新。');
  });
}

function bindPage() {
  $('#cat-filter')?.addEventListener('submit',event => {event.preventDefault();const data = new FormData(event.currentTarget);state.catQuery = data.get('q');state.community = data.get('community');render();});
  $('#map-cat')?.addEventListener('change',event => {state.mapCat = event.target.value;render();});
  $('#post-category')?.addEventListener('change',event => {state.category = event.target.value;render();});
  const form = $('#recognize-form');
  if (form) form.addEventListener('submit',async event => {
    event.preventDefault();clearNotice();const button = form.querySelector('[type=submit]');
    button.disabled = true;button.textContent = '正在检测与检索…';
    try {
      state.recognition = await api('/api/recognize',{method:'POST',body:new FormData(form)});
      render();$('#recognition-results')?.scrollIntoView({behavior:'smooth',block:'nearest'});
    } catch(error) {notify(error.message,true);button.disabled = false;button.textContent = '开始识别';}
  });
}

async function handleAction(target) {
  const action = target.dataset.action, id = target.dataset.id;
  switch(action) {
    case 'cat-new':openCatForm();break;
    case 'cat-edit':openCatForm(catById(id));break;
    case 'cat-detail':await openCatDetail(id);break;
    case 'close-modal':closeModal();break;
    case 'confirm-sighting':openSightingForm('',Number(target.dataset.index));break;
    case 'sighting-new':openSightingForm(id || '');break;
    case 'care-new':openCareForm(id || '');break;
    case 'post-new':openPostForm();break;
    case 'adoption-new':openAdoptionForm(id || '');break;
    case 'adoption-review':reviewAdoption(id,target.dataset.status);break;
    case 'map-point': {
      const point = state.sightings.find(point => String(point.id) === String(id));
      if (point) $('#map-details').textContent = `${catById(point.cat_id)?.name || point.cat_id} · ${point.location} · ${date(point.observed_at)} · ${sourceLabels[point.source] || point.source}${point.notes ? ' · '+point.notes : ''}`;
      break;
    }
  }
}
document.addEventListener('click',async event => {
  const target = event.target.closest('[data-action]');
  if (!target) return;
  try {await handleAction(target);} catch(error) {notify(error.message,true);}
});
document.addEventListener('keydown',event => {
  if ((event.key === 'Enter' || event.key === ' ') && event.target.matches('.map-marker')) {event.preventDefault();handleAction(event.target);}
});
$('#modal-close').addEventListener('click',closeModal);
$('#modal').addEventListener('click',event => {if (event.target === $('#modal')) {const rect = $('#modal').getBoundingClientRect();if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) closeModal();}});
window.addEventListener('hashchange',() => {state.route = location.hash.slice(1) || 'dashboard';clearNotice();render();window.scrollTo({top:0});});
state.route = location.hash.slice(1) || 'dashboard';
refresh().catch(error => {$('#main').innerHTML = empty('工作台暂时无法加载。请检查本地服务后刷新页面。');notify(error.message,true);});
