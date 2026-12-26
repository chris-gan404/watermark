const $ = selector => document.querySelector(selector);
const samples = new Map([
  ['标准水印','standard1'],['标准水印2','standard2'],['标准时间加地点','standard1'],['logo居中','center_logo'],
  ['背景模糊','blur'],['尼康专用背景模糊','nikon_blur'],['右下角参数','normal1'],['文件夹名+右下角参数','normal2']
]);

export function setupSettings({json, toast, icon, lock, updateConfig, getConfig}) {
  const picker = $('#picker'), gallery = $('#gallery'), preferences = $('#preferences');
  const form = $('#config'), fields = form.elements, draft = $('#draft'), editor = $('#json-editor');
  const quality = $('#quality-range'), naming = $('#naming'), error = $('#config-error');
  let saving = false, original, name, create;
  const guard = value => {
    saving = value;
    for (const dialog of document.querySelectorAll('dialog')) {
      dialog.querySelectorAll('button, input, select, textarea').forEach(el => el.disabled = value);
    }
  };
  for (const dialog of document.querySelectorAll('dialog')) {
    dialog.oncancel = e => { if (saving) e.preventDefault(); };
    dialog.querySelectorAll('[data-close]').forEach(button => button.onclick = () => dialog.close());
  }
  async function save(changes, template) {
    guard(true);
    lock(true);
    try {
      await json('config',changes);
      const next = {...getConfig(),...changes,template};
      preferences.close();
      picker.close();
      await updateConfig(next);
      toast('配置已保存',false);
    } catch (err) {
      if (picker.open) {
        picker.close();
        toast(err.message);
      } else error.textContent = err.message;
    } finally {
      guard(false);
      lock(false);
    }
  }
  $('#templates').onclick = () => {
    gallery.replaceChildren();
    const config = getConfig();
    const names = [...new Set([...samples.keys(),...config.templates])];
    for (const item of names.filter(value => config.templates.includes(value))) {
      const option = document.createElement('button');
      option.setAttribute('aria-pressed',item === config.template_name);
      if (samples.has(item)) {
        const image = new Image();
        image.alt = '版式示例';
        image.src = '/static/' + samples.get(item) + '.jpeg';
        option.append(image);
      } else option.append(icon('layers'));
      option.append(document.createTextNode(item));
      option.onclick = async () => {
        if (item === config.template_name) return picker.close();
        guard(true);
        try {
          const {content} = await json('template/' + encodeURIComponent(item));
          // Selecting a template only changes the name, never its JSON.
          await save({template_name:item},content);
        } catch (err) {
          picker.close();
          toast(err.message);
          guard(false);
        }
      };
      gallery.append(option);
    }
    picker.showModal();
  };

  function loadEditor(value, content) {
    draft.value = name = value;
    editor.value = original = content;
    error.textContent = '';
  }
  function open(advanced = false) {
    const config = getConfig();
    fields.input_folder.value = config.input_folder;
    fields.output_folder.value = config.output_folder;
    fields.override_existed.checked = config.override_existed;
    quality.value = config.quality;
    quality.oninput();
    draft.replaceChildren(...config.templates.map(item => new Option(item,item)));
    const exists = config.templates.includes(config.template_name);
    $('#advanced').open = advanced || !exists;
    loadEditor(exists ? config.template_name : '',config.template);
    preferences.showModal();
    if (advanced) editor.focus();
  }
  $('#settings').onclick = $('#empty-settings').onclick = () => open();
  $('#quality').onclick = () => { open(); fields.quality.focus(); };
  $('#edit-template').onclick = () => { picker.close(); open(true); };
  quality.oninput = () => {
    fields.quality.value = quality.value;
    quality.style.setProperty('--fill',(quality.value - 60) * 2.5 + '%');
  };
  fields.quality.oninput = () => {
    quality.value = fields.quality.value;
    if (fields.quality.validity.valid) quality.oninput();
  };
  draft.onchange = async () => {
    if (editor.value !== original && !confirm('切换模板会丢弃未保存的编辑，继续吗？')) {
      draft.value = name;
      return;
    }
    guard(true);
    try {
      const {content} = await json('template/' + encodeURIComponent(draft.value));
      loadEditor(draft.value,content);
    } catch (err) {
      draft.value = name;
      error.textContent = err.message;
    } finally { guard(false); }
  };
  $('#format').onclick = () => {
    try {
      editor.value = JSON.stringify(JSON.parse(editor.value),null,2);
      error.textContent = '';
    } catch (err) { error.textContent = err.message; }
  };
  editor.onkeydown = e => {
    if (e.key === 'Tab' && !e.shiftKey) {
      e.preventDefault();
      editor.setRangeText('  ',editor.selectionStart,editor.selectionEnd,'end');
    }
  };
  for (const id of ['new','save-as']) {
    $('#' + id).onclick = () => {
      create = id === 'new';
      if (create && editor.value !== original && !confirm('新建模板会丢弃未保存的编辑，继续吗？')) return;
      $('#naming h2').textContent = create ? '新建空白模板' : '另存为模板';
      $('#naming small').textContent = $('#naming input').value = '';
      naming.showModal();
    };
  }
  $('#naming form').onsubmit = async e => {
    e.preventDefault();
    const value = $('#naming input').value.trim(), content = create ? '[]' : editor.value;
    guard(true);
    try {
      await json('template',{template_name:value,content});
      getConfig().templates.push(value);
      draft.add(new Option(value,value));
      loadEditor(value,content);
      naming.close();
      error.textContent = '已创建模板，保存配置后启用。';
    } catch (err) { $('#naming small').textContent = err.message; }
    finally { guard(false); }
  };
  form.onsubmit = e => {
    e.preventDefault();
    if (!name) {
      error.textContent = '请选择或新建模板';
      $('#advanced').open = true;
      return;
    }
    const changes = {
      input_folder:fields.input_folder.value.trim(),output_folder:fields.output_folder.value.trim(),
      override_existed:fields.override_existed.checked,quality:fields.quality.value,
      template_name:name
    };
    if (editor.value !== original) changes.template = editor.value;
    save(changes, editor.value);
  };
}
