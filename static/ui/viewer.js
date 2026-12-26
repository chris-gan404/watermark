const $ = selector => document.querySelector(selector);
const stage = $('#stage'), canvas = $('#canvas'), picture = $('#picture');
const before = $('#before'), split = $('#split'), overlay = $('#overlay');
const enabled = $('#runtime-watermark-enabled'), mark = $('#mark');
const wm = {scale: .2, opacity: 1, x: .05, y: .05, anchor: null};
let current, outputTab = false, revision = 0, mode = 'original', actual = false, divider = 50;
let marks = [], ready = false, busy = false, markReady = false;
const clamp = (value, max = 1) => Math.max(0, Math.min(max, value));
const percent = value => (value * 100).toFixed(1).replace(/\.0$/, '');

function resize() {
  if (!ready) return;
  const {naturalWidth: w, naturalHeight: h} = picture;
  const scale = actual ? 1 : Math.min((stage.clientWidth - 32) / w, (stage.clientHeight - 32) / h);
  canvas.style.width = w * scale + 'px';
  canvas.style.height = h * scale + 'px';
  position();
}
new ResizeObserver(resize).observe(stage);

function position(x = wm.x, y = wm.y, snap = false) {
  const visible = ready && current?.input && mode !== 'original' && enabled.checked && markReady;
  overlay.hidden = !visible;
  $('#composition').classList.toggle('editable', visible && !busy && mode === 'effect');
  overlay.style.pointerEvents = busy || mode !== 'effect' ? 'none' : '';
  overlay.tabIndex = busy || mode !== 'effect' ? -1 : 0;
  if (visible) {
    const ratio = overlay.naturalHeight / overlay.naturalWidth * picture.naturalWidth / picture.naturalHeight;
    const width = Math.min(wm.scale, 1 / ratio), height = width * ratio;
    const maxX = 1 - width, maxY = 1 - height;
    if (wm.anchor !== null) {
      x = maxX * (wm.anchor % 3) / 2;
      y = maxY * Math.floor(wm.anchor / 3) / 2;
    }
    const align = (point, max, pixels) => {
      if (snap) {
        for (const target of [0, max / 2, max]) {
          if (Math.abs(target - point) * pixels < 5) return target;
        }
      }
      return clamp(point, max);
    };
    wm.x = align(x, maxX, canvas.clientWidth);
    wm.y = align(y, maxY, canvas.clientHeight);
    Object.assign(overlay.style, {
      left: wm.x * 100 + '%', top: wm.y * 100 + '%',
      width: width * 100 + '%', height: height * 100 + '%', opacity: wm.opacity
    });
  }
  $('#x').value = percent(wm.x);
  $('#y').value = percent(wm.y);
  for (const button of $('#anchors').children) {
    button.setAttribute('aria-pressed', Number(button.dataset.point) === wm.anchor);
  }
}

function refreshControls() {
  const input = current?.input;
  const output = outputTab;
  const canEdit = input && ready && mode === 'effect';
  $('#read-only').hidden = !output;
  $('#modes').hidden = !!output;
  for (const button of $('#modes').children) {
    button.disabled = !input;
    button.setAttribute('aria-pressed', button.dataset.mode === mode);
  }
  for (const button of $('#zoom').children) button.disabled = !ready;
  $('#expand').disabled = !current;
  $('#adjust').disabled = busy || !canEdit || !enabled.checked || !markReady;
  enabled.disabled = busy || output || !marks.length;
  mark.disabled = busy || output || !marks.length;
  $('#reload-mark').disabled = busy;
  $('#hint').textContent = output ? '输出照片仅供查看。切回输入照片可继续调整水印。'
    : !marks.length ? '' : !enabled.checked ? '图片水印可叠加在模板上。关闭时仅应用所选模板。'
    : !input ? '请先选择一张输入照片。'
    : mode !== 'effect' ? '切换到「效果」可调整水印位置。'
    : '拖动水印或点击照片定位。选中水印后，用方向键微调，滚轮调整大小。按住 Alt 拖动可取消吸附。';
  position();
}

function zoom(value) {
  actual = value;
  for (const button of $('#zoom').children) {
    button.setAttribute('aria-pressed', (button.dataset.zoom === 'actual') === actual);
  }
  resize();
  stage.scrollLeft = (stage.scrollWidth - stage.clientWidth) / 2;
  stage.scrollTop = (stage.scrollHeight - stage.clientHeight) / 2;
}

export function enlarge(value = !document.body.classList.contains('large')) {
  document.body.classList.toggle('large', value && !!current);
  $('#expand').setAttribute('aria-pressed', document.body.classList.contains('large'));
}
$('#expand').onclick = () => enlarge();
document.addEventListener('keydown', e => { if (e.key === 'Escape') enlarge(false); });
$('#zoom').onclick = e => {
  const button = e.target.closest('button');
  if (button) zoom(button.dataset.zoom === 'actual');
};

export function showPhoto(file, input, effect = false) {
  outputTab = !input;
  current = file ? {...file, input} : null;
  if (effect && input) mode = 'effect';
  draw();
}

async function draw() {
  const id = ++revision;
  ready = false;
  canvas.hidden = true;
  $('#loading').hidden = !current;
  $('#empty').hidden = !!current;
  $('#empty-settings').hidden = false;
  $('#empty h2').textContent = outputTab ? '暂无导出照片' : '暂无输入照片';
  $('#empty p').textContent = outputTab ? '在输入页勾选照片并导出，结果会显示在这里。' : '将照片放入输入目录，再刷新文件列表。';
  $('#filename').textContent = current?.label || '图片预览';
  $('#dimensions').textContent = '';
  refreshControls();
  if (!current) return;
  const path = encodeURIComponent(current.value);
  const original = '/api/v1/file?path=' + path;
  const effect = current.input && mode !== 'original';
  const compare = effect && mode === 'compare';
  const load = async url => {
    const img = new Image();
    img.src = url;
    await img.decode();
    return img;
  };
  try {
    const [photo, raw] = await Promise.all([
      load(effect ? '/api/v1/preview?path=' + path : original),
      compare ? load(original) : null
    ]);
    if (id !== revision) return;
    picture.src = photo.src;
    if (raw) $('#before img').src = raw.src;
    await picture.decode();
    if (id !== revision) return;
    $('#dimensions').textContent = (effect ? '预览 ' : '') + photo.naturalWidth + ' × ' + photo.naturalHeight;
    before.hidden = split.hidden = !compare;
    canvas.hidden = false;
    ready = true;
    zoom(false);
  } catch {
    if (id !== revision) return;
    $('#empty').hidden = false;
    $('#empty-settings').hidden = true;
    $('#empty h2').textContent = effect ? '无法生成模板效果' : '无法读取照片';
    $('#empty p').textContent = effect ? '请检查模板设置，或切回原图。' : '请检查照片是否可用，再刷新文件列表。';
  } finally {
    if (id === revision) {
      $('#loading').hidden = true;
      refreshControls();
    }
  }
}

$('#modes').onclick = e => {
  const button = e.target.closest('button');
  if (!button || mode === button.dataset.mode) return;
  mode = button.dataset.mode;
  draw();
};
function setDivider(value) {
  divider = Math.min(98, Math.max(2, value));
  canvas.style.setProperty('--split', divider + '%');
  split.setAttribute('aria-valuenow', Math.round(divider));
}
setDivider(50);
split.onpointerdown = e => split.setPointerCapture(e.pointerId);
split.onpointermove = e => {
  if (split.hasPointerCapture(e.pointerId)) {
    setDivider((e.clientX - canvas.getBoundingClientRect().left) * 100 / canvas.clientWidth);
  }
};
split.onkeydown = e => {
  if (['ArrowLeft','ArrowRight'].includes(e.key)) {
    e.preventDefault();
    setDivider(divider + (e.key === 'ArrowLeft' ? -2 : 2));
  }
};

export function lockViewer(value) {
  busy = value;
  refreshControls();
}
export function watermarkPayload() {
  if (!enabled.checked) return null;
  if (!markReady) throw new Error('水印素材不可用，请重新选择或关闭图片水印');
  return {enabled: true, name: mark.value, ...wm};
}

function reset() {
  Object.assign(wm, {x:.05, y:.05, anchor:null});
  position();
}
function selectMark(changed) {
  markReady = false;
  if (changed) reset();
  const sample = $('#sample img');
  sample.hidden = true;
  const asset = marks.find(item => item.name === mark.value);
  if (asset) {
    overlay.onload = () => {
      markReady = true;
      sample.hidden = false;
      refreshControls();
    };
    overlay.onerror = () => {
      markReady = false;
      refreshControls();
      $('#mark-help').hidden = false;
      $('#mark-help').textContent = '无法读取水印，请检查素材。';
    };
    sample.src = overlay.src = asset.url;
  } else {
    enabled.checked = false;
    $('#mark-help').textContent = '把 PNG、JPG 或 WebP 放入 watermark 文件夹，再刷新水印素材。';
  }
  $('#mark-help').hidden = !!asset;
  refreshControls();
}
export function setWatermarks(items) {
  const previous = mark.value;
  marks = items;
  mark.replaceChildren(...marks.map(item => new Option(item.name, item.name)));
  if (!items.length) mark.add(new Option('暂无水印素材', ''));
  if (marks.some(item => item.name === previous)) mark.value = previous;
  selectMark(previous !== mark.value);
}
mark.onchange = () => selectMark(true);
enabled.onchange = () => {
  if (enabled.checked && current?.input && mode !== 'effect') {
    mode = 'effect';
    draw();
  } else refreshControls();
};
$('#reset').onclick = reset;
$('#anchors').onclick = e => {
  if (!e.target.matches('button')) return;
  wm.anchor = Number(e.target.dataset.point);
  position();
};
for (const axis of ['x','y']) {
  const field = $('#' + axis);
  field.onchange = () => {
    wm.anchor = null;
    if (field.value !== '') wm[axis] = field.valueAsNumber / 100;
    position();
  };
}
for (const name of ['scale','opacity']) {
  const range = $('#' + name), number = $('#' + name + '-number');
  range.oninput = () => {
    wm[name] = range.valueAsNumber / 100;
    number.value = range.value;
    range.style.setProperty('--fill', (range.value - range.min) * 100 / (range.max - range.min) + '%');
    position();
  };
  number.onchange = () => {
    if (number.value !== '') range.value = number.value;
    range.oninput();
  };
  range.oninput();
}

let offset;
function move(e, dx, dy) {
  const rect = canvas.getBoundingClientRect();
  wm.anchor = null;
  position((e.clientX - rect.left - dx) / rect.width, (e.clientY - rect.top - dy) / rect.height, !e.altKey);
}
$('#composition').onpointerdown = e => {
  if (e.button !== 0 || overlay.hidden || mode !== 'effect' || busy) return;
  const rect = overlay.getBoundingClientRect();
  offset = e.target === overlay ? [e.clientX - rect.left, e.clientY - rect.top] : [rect.width / 2, rect.height / 2];
  if (e.target !== overlay) move(e, ...offset);
  overlay.setPointerCapture(e.pointerId);
  overlay.focus({preventScroll:true});
};
overlay.onpointermove = e => {
  if (overlay.hasPointerCapture(e.pointerId) && !busy) move(e, ...offset);
};
overlay.onwheel = e => {
  if (busy || mode !== 'effect') return;
  e.preventDefault();
  const scale = $('#scale');
  scale.value = scale.valueAsNumber - Math.sign(e.deltaY);
  scale.oninput();
};
overlay.onkeydown = e => {
  const delta = {ArrowLeft:[-1,0], ArrowRight:[1,0], ArrowUp:[0,-1], ArrowDown:[0,1]}[e.key];
  if (!delta || busy || mode !== 'effect') return;
  e.preventDefault();
  wm.anchor = null;
  const step = e.shiftKey ? .01 : .001;
  position(wm.x + delta[0] * step, wm.y + delta[1] * step);
};
