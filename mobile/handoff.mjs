// A length-prefixed UTF-8 manifest followed by the referenced original files, once each.
import {paths, project, reopen} from './model.mjs';

const magic = 'REELPK01', maxHeader = 4 * 1024 ** 2, maxBytes = 2 * 1024 ** 3;
function check(condition) {
  if (!condition) throw Error('Проверьте файл .reelpack. Максимальный размер — 2 ГиБ.');
}

export function pack(edit, assets) {
  const data = project(edit);
  const files = paths(edit).map(name => {
    const file = assets.get(name)?.file;
    if (!file || file.name !== name || !file.size) throw Error('Добавьте исходный файл ' + name);
    return file;
  });
  const encoder = new TextEncoder();
  const header = encoder.encode(JSON.stringify({
    project:data, files:files.map(({name, size}) => ({name, size}))
  }));
  check(header.length <= maxHeader && files.reduce((n, file) => n + file.size, header.length + 12) <= maxBytes);
  const size = new DataView(new ArrayBuffer(4));
  size.setUint32(0, header.length);
  return new Blob([encoder.encode(magic), size, header, ...files], {type:'application/octet-stream'});
}

export async function unpack(blob) {
  check(blob.size > 12 && blob.size <= maxBytes && await blob.slice(0,8).text() === magic);
  const size = new DataView(await blob.slice(8,12).arrayBuffer()).getUint32(0);
  let offset = 12 + size;
  check(size <= maxHeader && offset < blob.size);
  const header = JSON.parse(await blob.slice(12,offset).text());
  const edit = reopen(header.project);
  const pending = new Set(paths(edit));
  check(Array.isArray(header.files) && header.files.length === pending.size);
  const files = header.files.map(({name, size}) => {
    check(pending.delete(name) && Number.isSafeInteger(size) && size > 0 && offset + size <= blob.size);
    const suffix = name.split('.').pop().toLowerCase();
    const type = {mp4:'video/mp4', mov:'video/quicktime', m4v:'video/mp4', webm:'video/webm',
      mp3:'audio/mpeg', m4a:'audio/mp4', wav:'audio/wav', aac:'audio/aac'}[suffix] || '';
    const file = new File([blob.slice(offset,offset + size)], name, {type});
    offset += size;
    return file;
  });
  check(offset === blob.size);
  return {edit, files};
}

export function setupHandoff({getEdit, assets, canReplace, replaceEdit, add, stop, notice}) {
  const $ = id => document.getElementById(id);
  $('saveBundle').onclick = () => {
    stop();
    $('menu').close();
    try {
      const url = URL.createObjectURL(pack(getEdit(), assets));
      const link = document.createElement('a');
      link.href = url;
      link.download = 'reel-' + Date.now() + '.reelpack';
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 60000);
      notice('Файл содержит исходники. Откройте его на другом устройстве или распакуйте на Mac.');
    } catch (error) { notice(error.message); }
  };
  const input = $('bundleFile');
  $('openBundle').onclick = () => { stop(); $('menu').close(); input.click(); };
  input.onchange = async () => {
    const file = input.files[0];
    input.value = '';
    if (!file) return;
    document.body.inert = true;
    try {
      const result = await unpack(file);
      if (canReplace()) {
        replaceEdit(result.edit);
        await add(result.files);
      }
    } catch (error) { notice(error.message); }
    finally { document.body.inert = false; }
  };
}
