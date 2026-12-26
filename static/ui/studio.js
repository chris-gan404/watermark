import {showPhoto, enlarge, lockViewer, setWatermarks, watermarkPayload} from './viewer.js';
import {setupSettings} from './settings.js';

const $ = selector => document.querySelector(selector);
const files = $('#files'), search = $('#search'), check = $('#select-current input');
const tabs = {
  input:{nodes:[], all:[], closed:new Set(), query:'', photo:null},
  output:{nodes:[], all:[], closed:new Set(), query:'', photo:null}
};
let tab = tabs.input, matches = [], config, compact = false, busy = false, exporting = false;
const selected = new Set(), results = new Map();
const input = () => tab === tabs.input;
const rows = new Map();
let toastTimer;
function toast(message, error = true) {
  clearTimeout(toastTimer);
  const label = $('#toast');
  label.textContent = message;
  label.classList.toggle('error', error);
  label.hidden = false;
  toastTimer = setTimeout(() => label.hidden = true, 4000);
}
async function request(path, data, signal) {
  const response = await fetch('/api/v1/' + path, {
    cache:'no-store', signal,
    ...(data ? {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)} : {})
  });
  if (!response.ok) {
    const result = await response.json().catch(() => ({}));
    throw new Error(result.error || '请求失败 (' + response.status + ')');
  }
  return response;
}
async function json(path, data, signal) {
  return (await request(path, data, signal)).json();
}

const system = matchMedia('(prefers-color-scheme: dark)');
function theme(name) {
  document.documentElement.classList.toggle('dark', name === 'moon' || name === 'system' && system.matches);
  for (const button of $('#themes').children) button.setAttribute('aria-pressed', button.dataset.theme === name);
}
const savedTheme = () => localStorage.getItem('semi-theme') || 'system';
theme(savedTheme());
system.onchange = () => theme(savedTheme());
for (const button of $('#themes').children) {
  button.onclick = () => {
    localStorage.setItem('semi-theme',button.dataset.theme);
    theme(button.dataset.theme);
  };
}

function icon(name, title = '') {
  const svg = document.createElementNS('http://www.w3.org/2000/svg','svg');
  const use = document.createElementNS(svg.namespaceURI,'use');
  use.setAttribute('href','/static/ui/icons.svg#' + name);
  svg.setAttribute('class',name);
  if (title) {
    const label = document.createElementNS(svg.namespaceURI,'title');
    label.textContent = title;
    svg.append(label);
  }
  svg.append(use);
  return svg;
}
function lock(value) {
  busy = value;
  for (const id of ['templates','settings','empty-settings','quality','refresh']) {
    $('#' + id).disabled = value || (!config && id !== 'refresh');
  }
  lockViewer(exporting);
  sync();
}
function sync() {
  $('#count').textContent = selected.size;
  $('#total-count').textContent = $('#input-count').textContent = tabs.input.all.length;
  $('#output-count').textContent = tabs.output.all.length;
  $('#export').disabled = busy || !config?.templates.includes(config.template_name) || !selected.size;
  $('#select-current').hidden = !input() || !tab.photo;
  check.disabled = busy;
  check.checked = selected.has(tab.photo?.value);
  $('#prev').disabled = $('#next').disabled = matches.length < 2;
  for (const button of $('#selection').children) button.disabled = busy || !matches.length;
  for (const [path, {row, box, children}] of rows) {
    row.classList.toggle('current', tab.photo?.value === path);
    if (!box) continue;
    const count = children.reduce((n, item) => n + selected.has(item.value), 0);
    box.disabled = busy || !children.length;
    box.checked = !!count && count === children.length;
    box.indeterminate = !!count && count < children.length;
  }
}
function select(items, action) {
  if (busy) return;
  for (const {value} of items) {
    if (action === 'all' || action === 'invert' && !selected.has(value)) selected.add(value);
    else selected.delete(value);
  }
  sync();
}
check.onchange = () => select([tab.photo],check.checked ? 'all' : 'none');
for (const button of $('#selection').children) button.onclick = () => select(matches, button.dataset.action);

function preview(node, effect = false) {
  tab.photo = node;
  showPhoto(node, input(), effect);
  $('#filename').title = node?.value || '';
  sync();
}
function step(direction) {
  const index = matches.indexOf(tab.photo);
  const next = index < 0 ? matches[direction > 0 ? 0 : matches.length - 1]
    : matches[(index + direction + matches.length) % matches.length];
  if (!next) return;
  if (!rows.has(next.value)) {
    for (const path of tab.closed) {
      if (next.value.startsWith(path + '/') || next.value.startsWith(path + '\\')) tab.closed.delete(path);
    }
    renderFiles();
  }
  preview(next);
  rows.get(next.value)?.row.scrollIntoView({block:'nearest'});
}
$('#prev').onclick = () => step(-1);
$('#next').onclick = () => step(1);

function flatten(nodes) {
  return nodes.flatMap(node => node.is_file ? [node] : flatten(node.children));
}
function filter(nodes, term) {
  if (!term) return nodes;
  return nodes.flatMap(node => {
    if (node.label.toLowerCase().includes(term)) return [node];
    if (node.is_file) return [];
    const children = filter(node.children,term);
    return children.length ? [{...node,children}] : [];
  });
}
function addRow(fragment, node, depth) {
  const row = document.createElement('div'), open = document.createElement('button');
  const children = node.is_file ? [node] : flatten(node.children);
  row.className = 'row';
  row.style.marginLeft = Math.min(depth * 13,52) + 'px';
  const box = input() ? document.createElement('input') : null;
  rows.set(node.value,{row, box, children});
  if (box) {
    box.type = 'checkbox';
    box.setAttribute('aria-label','选择 ' + node.label);
    box.onchange = () => select(children,box.checked ? 'all' : 'none');
    row.append(box);
  }
  row.append(open);
  fragment.append(row);
  open.title = node.value;
  const label = document.createElement('span');
  label.textContent = node.label;
  if (node.is_file) {
    if (compact) open.append(icon('photo'));
    else {
      const thumb = new Image();
      thumb.loading = 'lazy';
      thumb.alt = '';
      thumb.onerror = () => thumb.replaceWith(icon('photo'));
      thumb.src = '/api/v1/preview?kind=thumbnail&path=' + encodeURIComponent(node.value);
      open.append(thumb);
    }
    open.append(label);
    open.onclick = () => { if (node !== tab.photo) preview(node); };
    open.ondblclick = () => enlarge(true);
    const result = input() && results.get(node.value);
    if (result?.status === 'failure') row.append(icon('close',result.error || result.message));
    if (result?.status === 'success') row.append(icon('check',result.message));
    if (result?.status === 'skipped') open.title += '（已跳过）';
  } else {
    const closed = !tab.query && tab.closed.has(node.value);
    row.classList.toggle('closed',!!closed);
    if (children.length) open.append(icon('down'));
    open.append(icon('folder'),label);
    if (children.length && !tab.query) {
      open.setAttribute('aria-expanded', !closed);
      open.onclick = () => {
        if (closed) tab.closed.delete(node.value);
        else tab.closed.add(node.value);
        renderFiles();
        rows.get(node.value).row.querySelector('button').focus({preventScroll:true});
      };
    }
    if (!closed) node.children.forEach(child => addRow(fragment,child,depth + 1));
  }
}
function renderFiles() {
  const fragment = document.createDocumentFragment();
  const filtered = filter(tab.nodes,tab.query.trim().toLowerCase());
  matches = flatten(filtered);
  rows.clear();
  filtered.forEach(node => addRow(fragment,node,0));
  if (!filtered.length) {
    const empty = document.createElement('p');
    empty.textContent = tab.query ? '没有匹配的文件' : input() ? '输入目录暂无照片' : '暂无导出照片';
    fragment.append(empty);
  }
  files.replaceChildren(fragment);
  $('#folder').textContent = $('#folder').title = config?.[input() ? 'input_folder' : 'output_folder'] || '';
  sync();
}
search.oninput = () => {
  tab.query = search.value;
  renderFiles();
  files.scrollTop = 0;
};
$('#view').onclick = () => {
  compact = !compact;
  $('#library').classList.toggle('compact',compact);
  renderFiles();
};
for (const button of $('#tabs').children) {
  button.onclick = () => {
    if (tab === tabs[button.dataset.tab]) return;
    tab.scroll = files.scrollTop;
    tab = tabs[button.dataset.tab];
    search.value = tab.query;
    for (const item of $('#tabs').children) item.setAttribute('aria-pressed', item === button);
    $('#selection').hidden = !input();
    renderFiles();
    files.scrollTop = tab.scroll || 0;
    preview(tab.photo || tab.all[0]);
  };
}

async function scan() {
  lock(true);
  $('#refresh').classList.add('spin');
  try {
    const data = await json('file/tree',null,AbortSignal.timeout(30000));
    for (const [name, group] of Object.entries(tabs)) {
      group.nodes = data[name + '_files'][0]?.children || [];
      group.all = flatten(group.nodes);
      group.photo = group.all.find(item => item.value === group.photo?.value) || group.all[0];
    }
    const paths = new Set(tabs.input.all.map(item => item.value));
    for (const path of selected) if (!paths.has(path)) selected.delete(path);
    renderFiles();
    preview(tab.photo);
  } catch (err) {
    toast('读取文件列表失败，请刷新重试。' + err.message);
  } finally {
    $('#refresh').classList.remove('spin');
    lock(false);
  }
}

// Merge only the paths reported by the batch. Keep the tree expansion and selection.
function publish(outputs) {
  const indexes = new Map();
  for (const branch of outputs) {
    let nodes = tabs.output.nodes;
    for (const part of branch) {
      if (!indexes.has(nodes)) indexes.set(nodes,new Map(nodes.map(n => [n.value,n])));
      const index = indexes.get(nodes);
      if (!index.has(part.value)) {
        const node = part === branch.at(-1) ? {...part,is_file:true} : {...part,children:[]};
        nodes.push(node);
        index.set(part.value,node);
      }
      nodes = index.get(part.value).children;
    }
  }
  tabs.output.all = flatten(tabs.output.nodes);
  renderFiles();
  if (!input()) preview(tab.photo || tab.all[0]);
}
async function* events(body) {
  const reader = body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = '';
  try {
    while (true) {
      const {done,value} = await reader.read();
      if (done) return;
      const blocks = (buffer + value).split(/\r?\n\r?\n/);
      buffer = blocks.pop();
      for (const block of blocks) {
        const type = /^event: (.+)$/m.exec(block)?.[1];
        const data = /^data: (.+)$/m.exec(block)?.[1];
        if (data) yield {type, data:JSON.parse(data)};
      }
    }
  } finally {
    reader.cancel().catch(() => {});
  }
}
$('#export').onclick = async () => {
  if (!selected.size || busy) return;
  const outputs = [], summary = $('#batch span'), bar = $('#batch progress');
  let complete = false;
  try {
    const watermark = watermarkPayload();
    exporting = true;
    lock(true);
    $('#batch').hidden = bar.hidden = false;
    summary.className = '';
    summary.textContent = '准备导出…';
    bar.value = 0;
    $('#export span').textContent = '正在导出…';
    const response = await request('start_process',{selectedItems:[...selected],watermark});
    for await (const {type,data} of events(response.body)) {
      if (data.source) results.set(data.source,{status:data.status,error:data.error,message:data.message});
      if (data.output?.length) outputs.push(data.output);
      summary.textContent = data.message;
      bar.value = data.percent || 0;
      if (type === 'complete') {
        complete = true;
        summary.textContent = '成功 ' + data.success + ' · 跳过 ' + data.skipped + ' · 失败 ' + data.failure;
        summary.className = data.failure ? 'error' : 'success';
        break;
      }
    }
    if (!complete) throw new Error('连接中断，请检查输出目录');
  } catch (err) {
    toast(err.message);
    $('#batch').hidden = true;
  } finally {
    bar.hidden = true;
    $('#export span').textContent = complete ? '开始下一轮' : '开始导出';
    exporting = false;
    lock(false);
    publish(outputs);
  }
};

async function reloadMarks() {
  $('#reload-mark').disabled = true;
  try { setWatermarks((await json('watermarks')).watermarks); }
  catch (err) { toast('无法读取水印素材。' + err.message); }
  finally { $('#reload-mark').disabled = exporting; }
}
$('#reload-mark').onclick = reloadMarks;
$('#open-output').onclick = async () => {
  try { await request('open-output',{}); }
  catch (err) { toast(err.message); }
};

async function updateConfig(next) {
  const foldersChanged = !config || ['input_folder','output_folder'].some(key => next[key] !== config[key]);
  const templateChanged = config && (next.template_name !== config.template_name || next.template !== config.template);
  config = next;
  $('#template-name').textContent = next.templates.includes(next.template_name) ? next.template_name : '请选择模板';
  $('#quality b').textContent = next.quality + '%';
  $('#open-output').title = next.output_folder;
  if (foldersChanged) {
    results.clear();
    selected.clear();
    for (const group of Object.values(tabs)) {
      group.all = group.nodes = [];
      group.photo = null;
      group.query = '';
      group.closed.clear();
    }
    search.value = '';
    renderFiles();
    preview(null);
    await scan();
  } else if (templateChanged && input()) preview(tab.photo,true);
  lock(false);
}
setupSettings({json, toast, icon, lock, updateConfig, getConfig:() => config});
async function init() {
  lock(true);
  reloadMarks();
  try { await updateConfig(await json('config')); }
  catch (err) { lock(false); toast('加载配置失败。' + err.message); }
}
$('#refresh').onclick = () => config ? scan() : init();
init();
