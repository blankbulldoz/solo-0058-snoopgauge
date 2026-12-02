export function request(path, payload) {
  return requestText(path, payload === undefined ? undefined : JSON.stringify(payload));
}

export async function requestText(path, text) {
  const options = text === undefined ? {} : {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: text,
  };
  const response = await fetch(`/api/${path}`, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error ?? '回放服务未能处理此请求');
  return data;
}

export function download(name, content) {
  const blob = new Blob([JSON.stringify(content, null, 2) + '\n'], {type: 'application/json'});
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
