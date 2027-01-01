export interface PackItem {
  packageName: string;
  title: string;
  branch: string;
  binaryId: string;
  version: string;
}

export interface ModPack {
  id: string;
  title: string;
  description: string;
  items: PackItem[];
}

// The fragment never contains a download URL, auth token, account or local pack id.
export const MAX_ITEMS = 30;
const MAX_TOKEN = 12000;
const text = (v: unknown, max: number): v is string =>
  typeof v === 'string' && v.length <= max && !/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u202a-\u202e\u2066-\u2069]/.test(v);

export function validPack(p: ModPack): boolean {
  if (!p || !text(p.title, 48) || !p.title.trim() || !text(p.description, 240) ||
      !Array.isArray(p.items) || p.items.length > MAX_ITEMS) return false;
  const paths = new Set<string>();
  for (const i of p.items) {
    if (!i || !text(i.packageName, 50) || !/^categories\/[1-4]\/packages\/[1-9]\d{0,18}$/.test(i.packageName)
        || paths.has(i.packageName) || !text(i.binaryId, 19) || !/^[1-9]\d*$/.test(i.binaryId)
        || !text(i.title, 128) || !i.title.trim() || !text(i.branch, 80)
        || !text(i.version, 65) || !/^v\d+-\d+-\d+$/.test(i.version)) return false;
    paths.add(i.packageName);
  }
  return true;
}

export function encodePack(p: ModPack): string | null {
  if (!validPack(p) || !p.items.length) return null;
  const compact = p.items.map(i => [i.packageName.split('/')[1], i.packageName.split('/')[3],
    i.binaryId, i.title, i.branch, i.version]);
  const bytes = new TextEncoder().encode(JSON.stringify([1, p.title, p.description, compact]));
  if (bytes.length > MAX_TOKEN * .75) return null;
  return btoa(String.fromCharCode(...bytes)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

export function decodePack(token: string): ModPack | null {
  if (!token || token.length > MAX_TOKEN || !/^[\w-]+$/.test(token)) return null;
  try {
    const bytes = Uint8Array.from(atob(token.replace(/-/g, '+').replace(/_/g, '/')), c => c.charCodeAt(0));
    const data = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(bytes));
    if (!Array.isArray(data) || data.length !== 4 || data[0] !== 1 || !Array.isArray(data[3])
        || !data[3].length || data[3].length > MAX_ITEMS) return null;
    const items: PackItem[] = [];
    for (const row of data[3]) {
      if (!Array.isArray(row) || row.length !== 6 || !row.every(field => typeof field === 'string')) return null;
      const [category, id, binaryId, title, branch, version] = row;
      items.push({ packageName: 'categories/' + category + '/packages/' + id, binaryId, title, branch, version });
    }
    const result = {id: '', title: data[1], description: data[2], items};
    return validPack(result) ? result : null;
  } catch {
    return null;
  }
}
