import {download, requestText} from './api.js';
import {get, notice} from './dom.js';

export function configureEditor(apply, current) {
  const dialog = get('editor');
  const field = get('document');
  const status = get('editor-status');
  const submit = get('apply');
  const load = get('load');
  let pending = false;
  function lock(value) {
    pending = value;
    submit.disabled = value;
    load.disabled = value;
    field.readOnly = value;
  }
  get('edit').addEventListener('click', () => {
    field.value = current() ? JSON.stringify(current(), null, 2) : '';
    notice(status);
    dialog.showModal();
  });
  get('close-editor').addEventListener('click', () => { if (!pending) dialog.close(); });
  dialog.addEventListener('cancel', event => { if (pending) event.preventDefault(); });
  get('export-input').addEventListener('click', () => {
    try { download('snoopgauge-recording.json', JSON.parse(field.value)); }
    catch { notice(status, '当前编辑内容不是有效 JSON'); }
  });
  load.addEventListener('change', async () => {
    const file = load.files[0];
    if (!file) return;
    lock(true);
    try {
      if (file.size > 2 * 1024 * 1024) throw new Error('输入最多为 2 MiB');
      const raw = await file.text();
      const object = JSON.parse(raw);
      const receipt = object && typeof object === 'object' && Object.hasOwn(object, 'fingerprint');
      const value = receipt ? (await requestText('verify', raw)).input : null;
      field.value = receipt ? JSON.stringify(value, null, 2) : raw;
      notice(status, receipt ? '凭据验证通过，可运行复算' : '录制已读入，可运行回放');
    } catch (error) {
      notice(status, error instanceof SyntaxError ? '载入的内容不是有效 JSON' : error.message);
    } finally { lock(false); load.value = ''; }
  });
  get('editor-form').addEventListener('submit', async event => {
    event.preventDefault();
    if (pending) return;
    lock(true);
    try {
      await apply(field.value);
      dialog.close();
    } catch (error) {
      notice(status, error instanceof SyntaxError ? '当前编辑内容不是有效 JSON' : error.message);
    } finally { lock(false); }
  });
}
